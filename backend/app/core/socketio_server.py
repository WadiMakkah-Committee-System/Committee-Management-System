"""
الهدف:
قناة الاجتماع/المحضر اللحظية — Socket.IO بدل WebSocket الخام (app/core/
meeting_realtime.py سابقًا). قرار لاما 2026-09-10: تبديل طبقة النقل
لواحدة أنضج (إعادة اتصال تلقائية + Rooms جاهزة بدل connection_manager
اليدوي) — نفس بالضبط المنطق/الأحداث القديمة (محادثة + رفع يد + بند
أجندة قيد المناقشة + تعاون تحرير المحضر)، فقط بآلية نقل مختلفة.

تنويه صريح موثّق مع لاما: هذا التحويل *لا* يحل مشكلة تعليق جلسات DB
بطلبات REST العادية (GET/PATCH على /meetings، /committees، ...) —
السبب الموثّق (فحص pg_stat_activity حيًا) هو جلسة get_db تفضل مفتوحة
داخل طلب REST نفسه (على الأغلب BackgroundTask بريد SMTP بلا timeout —
راجعي app/core/email_client.py)، لا علاقة له بقناة الاجتماع اللحظية.
هذا تحسين منفصل لطبقة النقل فقط، بناءً على طلب صريح.

المصادقة: التوكن يصل عبر Socket.IO "auth" (لا Query String كالسابق —
أنظف ولا يظهر بسجلات الشبكة/الخادم) — راجعي معالج connect أدناه، ونفس
منطق get_current_user_ws بالضبط (app/core/dependencies.py) لكن مباشرة
هنا بدل Dependency (Socket.IO ما يستخدم نظام Depends الخاص بـFastAPI).

الغرفة (room) = meeting:{meeting_id} — كل من قناة غرفة الاجتماع
(useMeetingRealtime) وقناة المحضر (useMinutesRealtime) يفتحان اتصالين
منفصلين (namespace الافتراضي، sid مختلف) وينضمان لنفس الغرفة، بالضبط
كسلوك connection_manager القديم (كلاهما يبث/يستقبل بنفس القناة، والفرونت
يتجاهل الأحداث اللي ما يهتم فيها).

جلسة DB: قصيرة العمر دائمًا (async with AsyncSessionLocal() لكل حدث
يحتاج قاعدة بيانات فعليًا) — لا جلسة مفتوحة طوال عمر الاتصال، بنفس روح
إصلاح 2026-09-09/2026-09-10 بـdependencies.py. المستخدم (User) نفسه
يُحمَّل مرة واحدة فقط عند connect (query واحدة، eager-loaded عبر
user_service.get_user) ويُخزَّن بجلسة Socket.IO (sio.save_session) —
آمن القراءة بعد إغلاق الجلسة لأن AsyncSessionLocal مضبوطة
expire_on_commit=False (راجعي db/session.py)، بالضبط نفس افتراض الكود
القديم (current_user كان يُمرَّر لكل الحلقة من نفس التحميل الأول).
"""

import asyncio
import json
import logging
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

import socketio

from app.core.config import settings
from app.core.redis_client import is_session_valid, redis_client, touch_session
from app.core.security import InvalidTokenError, decode_token
from app.db.session import AsyncSessionLocal
from app.models.user import User, UserStatus
from app.schemas.meeting_chat import MeetingChatMessageOut
from app.services import meeting_chat_service, meeting_service, user_service
from app.services.meeting_chat_service import MeetingChatForbiddenError, MeetingChatNotFoundError

# تحديث 2026-09-12 (نشر المنصة): نفس تقييد main.py CORSMiddleware —
# مفتوح بالتطوير فقط، ومقيَّد بالإنتاج لنطاقات settings.CORS_ORIGINS.
sio = socketio.AsyncServer(
    async_mode="asgi",
    cors_allowed_origins="*" if settings.ENVIRONMENT == "development" else settings.cors_origins_list,
)

logger = logging.getLogger(__name__)


def _room(meeting_id: str) -> str:
    return f"meeting:{meeting_id}"


# ============================== حالة الغرفة (Redis) ==============================
# تحديث لاما 2026-11-03 (دفعة تحسينات الاجتماع): طابور رفع اليد وبند المناقشة
# الحالي (مع مؤقته) صاروا يُحفظون بـRedis — فاللي يدخل متأخر يستلم الصورة
# الحالية (room.state) بدل ما يشوف الغرفة "فاضية" لين يصير حدث جديد.
# مؤقتة بطبيعتها (12 ساعة) — ما تُخزَّن بقاعدة البيانات.
_ROOM_STATE_TTL = timedelta(hours=12)
# حدود مؤقت البند: من دقيقة إلى 4 ساعات (بالثواني).
_TIMER_MIN_SECONDS = 60
_TIMER_MAX_SECONDS = 4 * 60 * 60


def _hands_key(meeting_id: str) -> str:
    return f"meeting:{meeting_id}:hands"


def _discussing_key(meeting_id: str) -> str:
    return f"meeting:{meeting_id}:discussing"


def _captions_key(meeting_id: str) -> str:
    return f"meeting:{meeting_id}:captions"


def _presentation_key(meeting_id: str) -> str:
    """مفتاح Redis لحالة الملف المعروض للحضور (2026-11-30) — نفس مفتاح خدمة العرض
    (meeting_service.presentation_state_key) اللي تقرأه لتسمح للحاضرين بفتح الملف المعروض."""
    return meeting_service.presentation_state_key(meeting_id)


def _now_iso() -> str:
    return datetime.now(UTC).isoformat()


async def _room_state(meeting_id: str) -> dict[str, Any]:
    """الصورة الحالية للغرفة: طابور الأيدي المرفوعة (بالترتيب) + بند المناقشة الحالي."""
    hands: list[dict[str, Any]] = []
    discussing: dict[str, Any] | None = None
    captions: dict[str, Any] | None = None
    recording: dict[str, Any] | None = None
    presentation: dict[str, Any] | None = None
    try:
        raw_hands = await redis_client.hgetall(_hands_key(meeting_id))
        for user_id, value in raw_hands.items():
            data = json.loads(value)
            hands.append({"user_id": user_id, "full_name": data.get("full_name", ""), "raised_at": data.get("raised_at")})
        hands.sort(key=lambda h: h.get("raised_at") or "")
        raw_discussing = await redis_client.get(_discussing_key(meeting_id))
        if raw_discussing:
            discussing = json.loads(raw_discussing)
        raw_captions = await redis_client.get(_captions_key(meeting_id))
        if raw_captions:
            captions = json.loads(raw_captions)
        # مؤشر "جاري التسجيل" (Agora — قرار لاما 2026-11-04): للي يدخل والتسجيل شغّال.
        raw_recording = await redis_client.get(f"meeting:{meeting_id}:recording")
        if raw_recording:
            recording = json.loads(raw_recording)
        # الملف المعروض للحضور الآن (2026-11-30) — اللي يدخل متأخر يشوفه مباشرة.
        raw_presentation = await redis_client.get(_presentation_key(meeting_id))
        if raw_presentation:
            presentation = json.loads(raw_presentation)
    except Exception:  # noqa: BLE001 — حالة مساعدة فقط، ما توقف الاتصال
        logger.warning("room.state: تعذّر قراءة حالة الغرفة من Redis (meeting=%s)", meeting_id, exc_info=True)
    return {
        "hands": hands,
        "discussing": discussing,
        "captions": captions,
        "recording": recording,
        "presentation": presentation,
    }


async def _user_has_other_connection(meeting_id: str, user_id: str, exclude_sid: str) -> bool:
    """هل للمستخدم اتصال آخر بنفس الغرفة (غرفة الاجتماع + المحضر يفتحان اتصالين)."""
    for other_sid, _eio in sio.manager.get_participants("/", _room(meeting_id)):
        if other_sid == exclude_sid:
            continue
        try:
            other = await sio.get_session(other_sid)
        except KeyError:
            continue
        other_user: User | None = other.get("user")
        if other_user is not None and str(other_user.user_id) == user_id:
            return True
    return False


async def _resolve_user_from_token(token: str) -> User | None:
    """مكافئ app.core.dependencies._resolve_user_from_token — مكرَّر هنا
    عمدًا (بدل استيراده) لأنه يفتح جلسة DB خاصة به بنمط مختلف قليلًا
    (Socket.IO ما يدعم رفع HTTPException)، ولتفادي أي استيراد دائري بين
    core.dependencies وcore.socketio_server مستقبلًا."""
    try:
        payload = decode_token(token, expected_type="access")
    except InvalidTokenError:
        return None

    session_id = payload.get("sid")
    if session_id is None or not await is_session_valid(session_id):
        return None

    user_id = payload.get("sub")
    if user_id is None:
        return None

    async with AsyncSessionLocal() as db:
        user = await user_service.get_user(db, user_id)
        if user is None or user.status == UserStatus.suspended:
            return None
        await touch_session(session_id)
        return user


@sio.event
async def connect(sid: str, environ: dict, auth: dict | None) -> bool:
    auth = auth or {}
    token = auth.get("token")
    meeting_id_raw = auth.get("meeting_id")
    if not token or not meeting_id_raw:
        return False

    try:
        meeting_id = uuid.UUID(str(meeting_id_raw))
    except ValueError:
        return False

    user = await _resolve_user_from_token(token)
    if user is None:
        return False
    # حساب ضيف (0047): اجتماعه فقط وما دام قائمًا — نفس قيد enforce_guest_scope لطلبات HTTP.
    if user.is_guest:
        if user.guest_meeting_id != meeting_id:
            return False
        from app.models.meeting import Meeting
        from app.services import meeting_guest_service

        async with AsyncSessionLocal() as db:
            guest_meeting = await db.get(Meeting, meeting_id)
            if guest_meeting is None or not meeting_guest_service.is_guest_meeting_active(guest_meeting):
                return False

    try:
        async with AsyncSessionLocal() as db:
            await meeting_chat_service.require_realtime_access(db, actor=user, meeting_id=meeting_id)
    except (MeetingChatNotFoundError, MeetingChatForbiddenError):
        return False

    await sio.save_session(sid, {"user": user, "meeting_id": str(meeting_id)})
    room = _room(str(meeting_id))

    # إصلاح 2026-09-13 (بلاغ لاما — عضو يفتح الاجتماع بعد غيره يرى البقية
    # "غير متصلين" رغم اتصالهم الفعلي): onlineUserIds بالفرونت كان يُبنى
    # فقط من أحداث presence.joined/presence.left المستقبلية — بلا أي
    # صورة (snapshot) لحالة الغرفة الحالية عند الاتصال. أي مستخدم متصل
    # *قبل* هذا الانضمام يبقى غير معروف للقادم الجديد للأبد (حدث انضمامه
    # بُثّ قبل وجود مستمع له أصلًا). الحل: قبل ضم sid الجديد لنفسه، نجمع
    # كل من هو متصل فعليًا بالغرفة الآن (بيانات جلسة كل sid آخر، بلا أي
    # استعلام DB إضافي) ونرسلها لهذا الاتصال فقط (to=sid، لا بث للغرفة)
    # كصورة أولية — presence.joined يبقى كما هو لبث الانضمامات اللاحقة.
    existing_user_ids: set[str] = set()
    for other_sid, _eio_sid in sio.manager.get_participants("/", room):
        try:
            other_session = await sio.get_session(other_sid)
        except KeyError:
            continue
        other_user: User | None = other_session.get("user")
        if other_user is not None:
            existing_user_ids.add(str(other_user.user_id))

    # إصلاح 2026-09-15 (تحقيق أداء لاما — تحليل.pdf، البند رقم 8): sio.enter_room
    # بـAsyncServer هو coroutine فعليًا (موثّق صراحة بمصدر python-socketio:
    # "Note: this method is a coroutine") — استدعاؤه بدون await كان يُنشئ
    # كائن coroutine ولا يُنفَّذه إطلاقًا، أي هذا الـsid لم يكن ينضم لغرفة
    # الاجتماع فعليًا رغم نجاح connect() ورجوع True. الأثر: presence.joined/
    # chat.message/hand.raised/agenda.discussing/minutes.updated —
    # كل بث لاحق عبر room=room (وكلها تمر بنفس هذا المسار) كان لا يصل أبدًا
    # لهذا الاتصال تحديدًا (بينما الرسائل المباشرة to=sid، مثل presence.roster
    # أعلاه، كانت تصل بشكل طبيعي لأنها لا تعتمد على عضوية الغرفة). الإصلاح:
    # إضافة await فقط — لا تغيير بالمنطق.
    await sio.enter_room(sid, room)

    if existing_user_ids:
        await sio.emit("presence.roster", {"user_ids": list(existing_user_ids)}, to=sid)

    # الصورة الحالية للطابور وبند المناقشة (مع مؤقته) — للقادم الجديد فقط.
    await sio.emit("room.state", await _room_state(str(meeting_id)), to=sid)

    # 2026-11-09 (مراجعة PR لوحة المحضر داخل الغرفة): مستخدم عنده اتصال قائم
    # أصلًا بالغرفة (غرفة الاجتماع + صفحة المحضر بتبويب آخر) لا يُعلَن "انضم"
    # مرة ثانية — كان يتكرر بسجل النشاط عند الكل.
    if str(user.user_id) not in existing_user_ids:
        await sio.emit(
            "presence.joined",
            {"user_id": str(user.user_id), "full_name": user.full_name, "is_guest": user.is_guest},
            room=room,
        )
    return True


@sio.event
async def disconnect(sid: str) -> None:
    try:
        session = await sio.get_session(sid)
    except KeyError:
        return
    user: User | None = session.get("user")
    meeting_id: str | None = session.get("meeting_id")
    if not user or not meeting_id:
        return
    # خرج فعليًا (ما عنده اتصال ثاني بالغرفة) ⇒ تنزل يده من الطابور ويُعلَن
    # خروجه. 2026-11-09 (مراجعة PR لوحة المحضر داخل الغرفة): presence.left كان
    # يُبث حتى لو بقي له اتصال آخر (مثال: أغلق تبويب صفحة المحضر وهو ما زال
    # بالاجتماع) — فيظهر للكل "غير متصل" وتختفي يده المرفوعة ومشاركة شاشته.
    if await _user_has_other_connection(meeting_id, str(user.user_id), sid):
        return
    try:
        await redis_client.hdel(_hands_key(meeting_id), str(user.user_id))
    except Exception:  # noqa: BLE001
        logger.warning("disconnect: تعذّر إنزال اليد من Redis", exc_info=True)
    # العارض خرج من الاجتماع ⇒ ينتهي عرضه (ما يعلق الملف على شاشات الكل بدون أحد يقلّبه).
    await _stop_presentation_if_presenter(meeting_id, str(user.user_id))
    await sio.emit(
        "presence.left",
        {"user_id": str(user.user_id), "full_name": user.full_name},
        room=_room(meeting_id),
    )


async def _session_user_and_room(sid: str) -> tuple[User, str] | None:
    try:
        session = await sio.get_session(sid)
    except KeyError:
        return None
    user: User | None = session.get("user")
    meeting_id: str | None = session.get("meeting_id")
    if not user or not meeting_id:
        return None
    return user, meeting_id


# إصلاح 2026-09-14 (بلاغ لاما — "أرسل رسالة، تختفي من الحقل، ما تظهر
# بالدردشة، ما أدري وصلت ولا لا"): المعالج القديم كان بلا Acknowledgment
# إطلاقًا (Socket.IO يدعم إرجاع قيمة من المعالج تصل تلقائيًا كـ callback
# بجهة العميل — socket.emit(event, payload, callback) بدل emit عادي بلا
# رد) — فالفرونت (useMeetingRealtime.ts::send) كان ينادي socket.emit
# بلا أي callback إطلاقًا، أي حتى لو أُرجعت قيمة هنا، ما أحد يستقبلها.
# الأخطر: كان يُمسك ValueError فقط ثم return صامتة — أي استثناء آخر
# (MeetingChatForbiddenError/MeetingChatNotFoundError من
# require_realtime_access داخل send_message، أو أي خطأ DB/تسلسل غير
# متوقع) يخرج من المعالج بلا معالجة؛ python-socketio يبتلعه داخليًا
# (يسجّله بـstderr فقط) بلا أي إشعار للعميل — فتبدو الرسالة "اختفت
# بصمت" رغم عدم حفظها إطلاقًا. الحل: (1) إرجاع dict ack من كل مسار
# (نجاح/فشل) ليصل كـcallback حقيقي للمرسل تحديدًا (لا بث)، (2) الإمساك
# بكل فئات الفشل المعروفة صراحة (تحقق/صلاحية/عدم-وجود) مع رسالة عربية
# واضحة لكل حالة، (3) لوغ فعلي (logger.exception) لأي خطأ غير متوقع بدل
# ابتلاعه، بدل try/except عام صامت. البث لبقية أعضاء الغرفة (بما فيها
# المرسل نفسه، لأنه منضم لنفس الغرفة) يبقى كما هو تمامًا عند النجاح
# فقط — هذا الجزء لم يتغير، كان يعمل صحيحًا أصلًا.
@sio.on("chat.send")
async def chat_send(sid: str, data: dict[str, Any] | None) -> dict[str, Any]:
    resolved = await _session_user_and_room(sid)
    if resolved is None:
        return {"ok": False, "error": "انتهت صلاحية جلسة الاتصال — يُرجى إعادة تحميل الصفحة."}
    user, meeting_id = resolved
    body = str((data or {}).get("body", "")).strip()
    if not body:
        return {"ok": False, "error": "نص الرسالة لا يمكن أن يكون فارغًا."}
    try:
        async with AsyncSessionLocal() as db:
            message = await meeting_chat_service.send_message(
                db, actor=user, meeting_id=uuid.UUID(meeting_id), body=body
            )
    except ValueError as exc:
        return {"ok": False, "error": str(exc) or "نص الرسالة غير صالح."}
    except (MeetingChatForbiddenError, MeetingChatNotFoundError) as exc:
        return {"ok": False, "error": str(exc)}
    except Exception:
        logger.exception(
            "chat.send: فشل غير متوقع بحفظ رسالة الدردشة — meeting_id=%s user_id=%s",
            meeting_id,
            user.user_id,
        )
        return {"ok": False, "error": "تعذّر إرسال الرسالة بسبب خطأ في الخادم — يُرجى المحاولة مجددًا."}

    payload = {"message": MeetingChatMessageOut.model_validate(message).model_dump(mode="json")}
    await sio.emit("chat.message", payload, room=_room(meeting_id))
    return {"ok": True, "message": payload["message"]}


@sio.on("hand.raise")
async def hand_raise(sid: str, _data: dict[str, Any] | None = None) -> None:
    """رفع اليد — يدخل طابور المتحدثين بوقت الرفع (أول من رفع أول من يتكلم)."""
    resolved = await _session_user_and_room(sid)
    if resolved is None:
        return
    user, meeting_id = resolved
    key = _hands_key(meeting_id)
    raised_at = _now_iso()
    try:
        # hsetnx: لو رافع يده أصلًا يبقى بمكانه بالطابور (ما يرجع لآخره).
        existing = await redis_client.hget(key, str(user.user_id))
        if existing:
            raised_at = json.loads(existing).get("raised_at") or raised_at
        else:
            await redis_client.hset(
                key, str(user.user_id), json.dumps({"full_name": user.full_name, "raised_at": raised_at}, ensure_ascii=False)
            )
        await redis_client.expire(key, _ROOM_STATE_TTL)
    except Exception:  # noqa: BLE001 — البث يكمل حتى لو Redis تعطل
        logger.warning("hand.raise: تعذّر حفظ الطابور بـRedis", exc_info=True)
    await sio.emit(
        "hand.raised",
        {"user_id": str(user.user_id), "full_name": user.full_name, "raised_at": raised_at},
        room=_room(meeting_id),
    )


@sio.on("hand.lower")
async def hand_lower(sid: str, _data: dict[str, Any] | None = None) -> None:
    resolved = await _session_user_and_room(sid)
    if resolved is None:
        return
    user, meeting_id = resolved
    try:
        await redis_client.hdel(_hands_key(meeting_id), str(user.user_id))
    except Exception:  # noqa: BLE001
        logger.warning("hand.lower: تعذّر تحديث الطابور بـRedis", exc_info=True)
    await sio.emit("hand.lowered", {"user_id": str(user.user_id)}, room=_room(meeting_id))


@sio.on("floor.give")
async def floor_give(sid: str, data: dict[str, Any] | None) -> dict[str, Any]:
    """
    الهدف (طابور المتحدثين — قرار لاما 2026-11-03): رئيس اللجنة يعطي الكلمة
    لصاحب يد مرفوعة ⇒ تنزل يده من الطابور ويُبث "floor.given" للكل.
    الصلاحية: نفس إدارة الأجندة (رئيس اللجنة أو meetings.agenda.item.update عامة).
    """
    resolved = await _session_user_and_room(sid)
    if resolved is None:
        return {"ok": False, "error": "انتهت صلاحية جلسة الاتصال — يُرجى إعادة تحميل الصفحة."}
    user, meeting_id = resolved
    target_user_id = str((data or {}).get("user_id") or "")
    if not target_user_id:
        return {"ok": False, "error": "يُرجى تحديد العضو."}
    try:
        async with AsyncSessionLocal() as db:
            await meeting_chat_service.require_agenda_manage_access(db, actor=user, meeting_id=uuid.UUID(meeting_id))
    except (MeetingChatForbiddenError, MeetingChatNotFoundError) as exc:
        return {"ok": False, "error": str(exc)}
    except Exception:
        logger.exception("floor.give: فشل غير متوقع — meeting_id=%s", meeting_id)
        return {"ok": False, "error": "تعذّر إعطاء الكلمة بسبب خطأ في الخادم — يُرجى المحاولة مجددًا."}
    full_name = ""
    try:
        raw = await redis_client.hget(_hands_key(meeting_id), target_user_id)
        if raw:
            full_name = json.loads(raw).get("full_name", "")
        await redis_client.hdel(_hands_key(meeting_id), target_user_id)
    except Exception:  # noqa: BLE001
        logger.warning("floor.give: تعذّر تحديث الطابور بـRedis", exc_info=True)
    await sio.emit("hand.lowered", {"user_id": target_user_id}, room=_room(meeting_id))
    await sio.emit("floor.given", {"user_id": target_user_id, "full_name": full_name}, room=_room(meeting_id))
    return {"ok": True}


@sio.on("agenda.discussing")
async def agenda_discussing(sid: str, data: dict[str, Any] | None) -> dict[str, Any]:
    resolved = await _session_user_and_room(sid)
    if resolved is None:
        return {"ok": False, "error": "انتهت صلاحية جلسة الاتصال — يُرجى إعادة تحميل الصفحة."}
    user, meeting_id = resolved
    agenda_item_id = (data or {}).get("agenda_item_id")
    title = (data or {}).get("title")
    if not agenda_item_id or not title:
        return {"ok": False, "error": "بيانات بند الأجندة ناقصة."}
    # مؤقت البند اختياري (قرار لاما 2026-11-03): None = بدون مؤقت.
    duration_raw = (data or {}).get("duration_seconds")
    duration_seconds: int | None = None
    if duration_raw is not None:
        try:
            duration_seconds = int(duration_raw)
        except (TypeError, ValueError):
            return {"ok": False, "error": "مدة المؤقت غير صالحة."}
        if not _TIMER_MIN_SECONDS <= duration_seconds <= _TIMER_MAX_SECONDS:
            return {"ok": False, "error": "مدة المؤقت لازم تكون بين دقيقة و4 ساعات."}
    # إصلاح 2026-09-14 (بلاغ لاما): كان أي مشارك بالغرفة يقدر يبث هذا
    # الحدث، لا رئيس اللجنة فقط — راجعي require_agenda_manage_access
    # بـmeeting_chat_service.py للتفصيل الكامل. فشل الصلاحية هنا = خطأ
    # صريح تُعرَض للضاغط (الواجهة أصلًا تحجب الزر عن غير رئيس اللجنة،
    # فهذا خط دفاع ثانٍ لو استُدعي الحدث مباشرة — لكن لا يعود بعدها صمتًا).
    # إصلاح 2026-09-14 (بلاغ لاما الثاني — الزر لا يعطي رئيس اللجنة أي
    # مؤشر عند الضغط، كأنه لا يفعل شيئًا): هذا المعالج لم يكن يُرجع أي رد
    # إطلاقًا (نفس عِلّة chat_send قبل إصلاحها) — الواجهة تعتمد فقط على
    # استقبال بثّ "agenda.discussing" رجوعًا لتحديث حالتها، فأي فشل صامت
    # هنا (صلاحية، بند غير موجود، خطأ خادم غير متوقع) يعني عدم ظهور أي
    # شيء إطلاقًا لرئيس اللجنة. الآن يُرجع {ok, error?} دائمًا — راجعي
    # useMeetingRealtime.ts::announceDiscussing وMeetingRoom.tsx::
    # handleStartDiscussing لكيفية استخدام هذا الرد بالواجهة.
    try:
        async with AsyncSessionLocal() as db:
            await meeting_chat_service.require_agenda_manage_access(
                db, actor=user, meeting_id=uuid.UUID(meeting_id)
            )
    except (MeetingChatForbiddenError, MeetingChatNotFoundError) as exc:
        return {"ok": False, "error": str(exc)}
    except Exception:
        logger.exception(
            "agenda.discussing: فشل غير متوقع أثناء التحقق من صلاحية إدارة الأجندة — "
            "meeting_id=%s user_id=%s",
            meeting_id,
            user.user_id,
        )
        return {"ok": False, "error": "تعذّر بدء المناقشة بسبب خطأ في الخادم — يُرجى المحاولة مجددًا."}
    payload = {
        "agenda_item_id": agenda_item_id,
        "title": title,
        "started_at": _now_iso(),
        "duration_seconds": duration_seconds,
    }
    try:
        await redis_client.set(_discussing_key(meeting_id), json.dumps(payload, ensure_ascii=False), ex=_ROOM_STATE_TTL)
    except Exception:  # noqa: BLE001
        logger.warning("agenda.discussing: تعذّر حفظ البند الحالي بـRedis", exc_info=True)
    # فترة مناقشة البند تُحفظ للإحصائيات (migration 0044) — فشلها ما يوقف البث.
    try:
        async with AsyncSessionLocal() as db:
            await meeting_service.open_agenda_session(
                db, meeting_id=uuid.UUID(meeting_id), agenda_item_id=str(agenda_item_id), planned_seconds=duration_seconds
            )
    except Exception:  # noqa: BLE001
        logger.warning("agenda.discussing: تعذّر حفظ فترة المناقشة (meeting=%s)", meeting_id, exc_info=True)
    await sio.emit("agenda.discussing", payload, room=_room(meeting_id))
    return {"ok": True}


@sio.on("agenda.stop")
async def agenda_stop(sid: str, _data: dict[str, Any] | None = None) -> dict[str, Any]:
    """
    الهدف (بلاغ لاما 2026-11-03): "إيقاف المناقشة" — ينهي البند الحالي (ومؤقته)
    بدون ما يضطر الرئيس يبدأ بند ثاني. نفس صلاحية بدء المناقشة.
    """
    resolved = await _session_user_and_room(sid)
    if resolved is None:
        return {"ok": False, "error": "انتهت صلاحية جلسة الاتصال — يُرجى إعادة تحميل الصفحة."}
    user, meeting_id = resolved
    try:
        async with AsyncSessionLocal() as db:
            await meeting_chat_service.require_agenda_manage_access(db, actor=user, meeting_id=uuid.UUID(meeting_id))
    except (MeetingChatForbiddenError, MeetingChatNotFoundError) as exc:
        return {"ok": False, "error": str(exc)}
    except Exception:
        logger.exception("agenda.stop: فشل غير متوقع — meeting_id=%s", meeting_id)
        return {"ok": False, "error": "تعذّر إيقاف المناقشة بسبب خطأ في الخادم — يُرجى المحاولة مجددًا."}
    stopped: dict[str, Any] | None = None
    try:
        raw = await redis_client.get(_discussing_key(meeting_id))
        stopped = json.loads(raw) if raw else None
        await redis_client.delete(_discussing_key(meeting_id))
    except Exception:  # noqa: BLE001
        logger.warning("agenda.stop: تعذّر تحديث Redis", exc_info=True)
    try:
        async with AsyncSessionLocal() as db:
            await meeting_service.close_agenda_sessions(db, meeting_id=uuid.UUID(meeting_id))
    except Exception:  # noqa: BLE001
        logger.warning("agenda.stop: تعذّر إقفال فترة المناقشة", exc_info=True)
    await sio.emit(
        "agenda.stopped",
        {"agenda_item_id": (stopped or {}).get("agenda_item_id"), "title": (stopped or {}).get("title")},
        room=_room(meeting_id),
    )
    return {"ok": True}


@sio.on("captions.set")
async def captions_set(sid: str, data: dict[str, Any] | None) -> dict[str, Any]:
    """
    الهدف (الترجمة النصية الحية — قرار لاما 2026-11-03): رئيس اللجنة يشغّل/يوقف
    الترجمة النصية للكل ⇒ كل الأجهزة تشغّلها عندها (وكل عضو يقدر يخفي العرض).
    تُحفظ الحالة (Redis) للي يدخل متأخر. الصلاحية: إدارة الأجندة.
    """
    resolved = await _session_user_and_room(sid)
    if resolved is None:
        return {"ok": False, "error": "انتهت صلاحية جلسة الاتصال — يُرجى إعادة تحميل الصفحة."}
    user, meeting_id = resolved
    enabled = bool((data or {}).get("enabled"))
    language = str((data or {}).get("language") or "ar-sa")[:20]
    try:
        async with AsyncSessionLocal() as db:
            await meeting_chat_service.require_agenda_manage_access(db, actor=user, meeting_id=uuid.UUID(meeting_id))
    except (MeetingChatForbiddenError, MeetingChatNotFoundError) as exc:
        return {"ok": False, "error": str(exc)}
    except Exception:
        logger.exception("captions.set: فشل غير متوقع — meeting_id=%s", meeting_id)
        return {"ok": False, "error": "تعذر تغيير الترجمة النصية بسبب خطأ بالخادم."}
    state = {"enabled": enabled, "language": language}
    try:
        if enabled:
            await redis_client.set(_captions_key(meeting_id), json.dumps(state), ex=_ROOM_STATE_TTL)
        else:
            await redis_client.delete(_captions_key(meeting_id))
    except Exception:  # noqa: BLE001
        logger.warning("captions.set: تعذّر حفظ الحالة بـRedis", exc_info=True)
    await sio.emit("captions.state", state, room=_room(meeting_id))
    return {"ok": True}


_CAPTION_LINE_MAX_CHARS = 500


@sio.on("captions.line")
async def captions_line(sid: str, data: dict[str, Any] | None) -> None:
    """
    الهدف (Agora — قرار لاما 2026-11-04، التعرف على الكلام المجاني بالمتصفح):
    كل عضو يحوّل كلامه هو لنص بمتصفحه ويبث السطر هنا ⇒ يظهر تحت الفيديو عند الكل.
    - الهوية من جلسة السوكِت (المسجّل دخوله) — مو من البيانات، فما أحد يتكلم باسم غيره.
    - الحفظ الدائم (للمسودة و"وش فاتني؟") بمسار منفصل: POST transcript/segments (own_speech).
    - بلا حفظ هنا: أسطر جزئية كثيرة تتغير وهو يتكلم — بث لحظي فقط.
    """
    resolved = await _session_user_and_room(sid)
    if resolved is None:
        return
    user, meeting_id = resolved
    payload = data or {}
    text = str(payload.get("text") or "").strip()[:_CAPTION_LINE_MAX_CHARS]
    key = str(payload.get("key") or "")[:100]
    if not text or not key:
        return
    await sio.emit(
        "captions.line",
        {
            "user_id": str(user.user_id),
            "full_name": user.full_name,
            "text": text,
            "final": bool(payload.get("final")),
            "key": key,
            "at": _now_iso(),
        },
        room=_room(meeting_id),
        skip_sid=sid,
    )


_REACTION_TYPES = {"like", "heart", "laugh", "surprised", "applause"}


@sio.on("room.signal")
async def room_signal(sid: str, data: dict[str, Any] | None) -> None:
    """
    الهدف (Agora — قرار لاما 2026-11-04): إشارات لحظية خفيفة بين الحضور كانت
    توفّرها Teams سابقًا:
    - reaction: تفاعل (👍 ❤️ 😂 😮 👏) يطير فوق فيديو صاحبه.
    - screen: بدأ/أوقف مشاركة الشاشة (الكل يعرض الشاشة كبيرة تلقائيًا).
    الهوية من جلسة السوكِت، والقيم من قائمة مسموحة فقط. بث لحظي بلا حفظ.
    """
    resolved = await _session_user_and_room(sid)
    if resolved is None:
        return
    user, meeting_id = resolved
    payload = data or {}
    signal_type = str(payload.get("type") or "")
    if signal_type == "reaction":
        value: Any = str(payload.get("value") or "")
        if value not in _REACTION_TYPES:
            return
    elif signal_type == "screen":
        value = bool(payload.get("value"))
    else:
        return
    await sio.emit(
        "room.signal",
        {"user_id": str(user.user_id), "full_name": user.full_name, "type": signal_type, "value": value},
        room=_room(meeting_id),
        skip_sid=sid,
    )


# ============================== عرض ملف للحضور ==============================
# طلب 2026-11-30: رئيس اللجنة يختار ملف (عادةً مرفق بند) ⇒ يُعرض بالمساحة الكبيرة
# عند كل الحاضرين، وهو يقلّب الصفحات والكل يشوف نفس الصفحة. الحالة بـRedis (مثل
# بند المناقشة) فاللي يدخل متأخر يستلمها بـroom.state. المحتوى نفسه يجيبه كل جهاز
# من GET /meetings/{id}/attachments/{doc}/preview (بفحص صلاحية العرض هناك).
_PRESENTATION_MAX_PAGE = 5000
# قفل لكل اجتماع حول قراءة/تعديل حالة العرض: تقليب سريع (صفحة 3 ثم 4) يوصل كحدثين
# يُعالَجان بالتوازي، وبدون القفل ممكن يُحفظ الأقدم آخر شي. الخادم عملية واحدة
# (راجعي docker-compose.prod.yml) فالقفل بالذاكرة يكفي، ومعه "seq" من العارض يرفض الأقدم.
_presentation_locks: dict[str, asyncio.Lock] = {}


def _presentation_lock(meeting_id: str) -> asyncio.Lock:
    """قفل الاجتماع لتعديل حالة العرض (يُنشأ أول مرة ويبقى — كائن صغير لكل اجتماع عُرض فيه ملف)."""
    return _presentation_locks.setdefault(meeting_id, asyncio.Lock())


async def _read_presentation(meeting_id: str) -> dict[str, Any] | None:
    """حالة العرض الحالية من Redis (None لو ما فيه عرض). أخطاء Redis تنتقل للمستدعي."""
    raw = await redis_client.get(_presentation_key(meeting_id))
    return json.loads(raw) if raw else None


async def _require_presentation_control(user: User, meeting_id: str, state: dict[str, Any] | None) -> None:
    """العارض نفسه يتحكم بعرضه؛ غيره لازم يملك إدارة الأجندة (يقدر ياخذ العرض أو يوقفه)."""
    if state is not None and state.get("presenter_id") == str(user.user_id):
        return
    async with AsyncSessionLocal() as db:
        await meeting_chat_service.require_agenda_manage_access(db, actor=user, meeting_id=uuid.UUID(meeting_id))


async def _stop_presentation_if_presenter(meeting_id: str, user_id: str) -> None:
    """ينهي العرض لو صاحبه هو اللي خرج (يُستدعى من disconnect)."""
    try:
        state = await _read_presentation(meeting_id)
        if state is None or state.get("presenter_id") != user_id:
            return
        await redis_client.delete(_presentation_key(meeting_id))
    except Exception:  # noqa: BLE001
        logger.warning("disconnect: تعذّر إنهاء عرض الملف بـRedis", exc_info=True)
        return
    await sio.emit("presentation.state", {"presentation": None, "ended_by": None}, room=_room(meeting_id))


@sio.on("presentation.start")
async def presentation_start(sid: str, data: dict[str, Any] | None) -> dict[str, Any]:
    """
    الهدف: بدء عرض مرفق للحضور (أو تبديل الملف المعروض).

    المدخلات: {document_id} — المرفق لازم يكون ضمن هذا الاجتماع وقابل للعرض
    (PDF/Word/PowerPoint/صورة). البند المرتبط يُقرأ من القاعدة (أي agenda_item_id
    يرسله العميل يُتجاهل).

    الصلاحية: إدارة الأجندة (رئيس اللجنة أو meetings.agenda.item.update عامة) —
    نفس من يبدأ مناقشة البند، لأن العرض ياخذ الشاشة الكبيرة عند الكل.

    التأثير الجانبي: يحفظ الحالة بـRedis ويبث "presentation.state" للغرفة.
    المخرجات: {ok, error?} (ack للمرسل).
    """
    resolved = await _session_user_and_room(sid)
    if resolved is None:
        return {"ok": False, "error": "انتهت صلاحية جلسة الاتصال — يُرجى إعادة تحميل الصفحة."}
    user, meeting_id = resolved
    payload = data or {}
    try:
        document_id = uuid.UUID(str(payload.get("document_id") or ""))
    except ValueError:
        return {"ok": False, "error": "حدد الملف المراد عرضه."}
    try:
        async with AsyncSessionLocal() as db:
            await meeting_chat_service.require_agenda_manage_access(db, actor=user, meeting_id=uuid.UUID(meeting_id))
            document, agenda_item_id = await meeting_service.get_presentable_attachment(
                db, meeting_id=uuid.UUID(meeting_id), document_id=document_id
            )
    except (MeetingChatForbiddenError, MeetingChatNotFoundError) as exc:
        return {"ok": False, "error": str(exc)}
    except (meeting_service.AttachmentNotFoundError, meeting_service.AttachmentNotPresentableError) as exc:
        return {"ok": False, "error": str(exc)}
    except Exception:
        logger.exception("presentation.start: فشل غير متوقع — meeting_id=%s", meeting_id)
        return {"ok": False, "error": "تعذّر بدء العرض بسبب خطأ في الخادم — يُرجى المحاولة مجددًا."}
    state = {
        "document_id": str(document.document_id),
        "file_name": document.file_name,
        "mime_type": document.mime_type,
        "kind": meeting_service.presentable_kind(document.file_name, document.mime_type),
        "agenda_item_id": str(agenda_item_id) if agenda_item_id else None,
        "page": 1,
        "presenter_id": str(user.user_id),
        "presenter_name": user.full_name,
        "started_at": _now_iso(),
    }
    async with _presentation_lock(meeting_id):
        try:
            await redis_client.set(
                _presentation_key(meeting_id), json.dumps(state, ensure_ascii=False), ex=_ROOM_STATE_TTL
            )
        except Exception:  # noqa: BLE001
            logger.warning("presentation.start: تعذّر حفظ الحالة بـRedis", exc_info=True)
        await sio.emit("presentation.state", {"presentation": state}, room=_room(meeting_id))
    return {"ok": True}


@sio.on("presentation.page")
async def presentation_page(sid: str, data: dict[str, Any] | None) -> dict[str, Any]:
    """
    الهدف: تقليب صفحة الملف المعروض ⇒ كل الحضور ينتقلون لنفس الصفحة.

    المدخلات: {document_id, page, seq?} — document_id يمنع تطبيق صفحة قديمة على ملف
    تبدّل للتو. page بين 1 و5000 (الواجهة تقيّده بعدد صفحات الملف). seq (اختياري):
    رقم متزايد من جهاز العارض — تقليب وصل متأخر عن اللي بعده يُتجاهل (ok بدون بث).

    الصلاحية: العارض نفسه، أو من يملك إدارة الأجندة.
    """
    resolved = await _session_user_and_room(sid)
    if resolved is None:
        return {"ok": False, "error": "انتهت صلاحية جلسة الاتصال — يُرجى إعادة تحميل الصفحة."}
    user, meeting_id = resolved
    payload = data or {}
    try:
        page = int(payload.get("page"))
        seq = int(payload["seq"]) if payload.get("seq") is not None else None
    except (TypeError, ValueError):
        return {"ok": False, "error": "رقم الصفحة غير صالح."}
    if not 1 <= page <= _PRESENTATION_MAX_PAGE:
        return {"ok": False, "error": "رقم الصفحة غير صالح."}
    async with _presentation_lock(meeting_id):
        try:
            state = await _read_presentation(meeting_id)
        except Exception:  # noqa: BLE001
            logger.warning("presentation.page: تعذّر قراءة الحالة من Redis", exc_info=True)
            return {"ok": False, "error": "تعذّر تغيير الصفحة — يُرجى المحاولة مجددًا."}
        if state is None or state.get("document_id") != str(payload.get("document_id") or ""):
            return {"ok": False, "error": "انتهى هذا العرض."}
        try:
            await _require_presentation_control(user, meeting_id, state)
        except (MeetingChatForbiddenError, MeetingChatNotFoundError) as exc:
            return {"ok": False, "error": str(exc)}
        except Exception:
            logger.exception("presentation: فشل غير متوقع بفحص الصلاحية — meeting_id=%s", meeting_id)
            return {"ok": False, "error": "تعذّر تنفيذ الطلب بسبب خطأ في الخادم — يُرجى المحاولة مجددًا."}
        if seq is not None and seq <= int(state.get("seq") or 0):
            return {"ok": True}  # تقليب أقدم من الحالي — وصل متأخر.
        state["page"] = page
        if seq is not None:
            state["seq"] = seq
        try:
            await redis_client.set(
                _presentation_key(meeting_id), json.dumps(state, ensure_ascii=False), ex=_ROOM_STATE_TTL
            )
        except Exception:  # noqa: BLE001
            logger.warning("presentation.page: تعذّر حفظ الصفحة بـRedis", exc_info=True)
        await sio.emit("presentation.state", {"presentation": state}, room=_room(meeting_id))
    return {"ok": True}


@sio.on("presentation.stop")
async def presentation_stop(sid: str, _data: dict[str, Any] | None = None) -> dict[str, Any]:
    """
    الهدف: إنهاء العرض ⇒ ترجع الشاشة الكبيرة للفيديو عند الكل.
    الصلاحية: العارض نفسه، أو من يملك إدارة الأجندة.
    """
    resolved = await _session_user_and_room(sid)
    if resolved is None:
        return {"ok": False, "error": "انتهت صلاحية جلسة الاتصال — يُرجى إعادة تحميل الصفحة."}
    user, meeting_id = resolved
    try:
        state = await _read_presentation(meeting_id)
    except Exception:  # noqa: BLE001
        logger.warning("presentation.stop: تعذّر قراءة الحالة من Redis", exc_info=True)
        state = None
    if state is None:
        return {"ok": True}
    try:
        await _require_presentation_control(user, meeting_id, state)
    except (MeetingChatForbiddenError, MeetingChatNotFoundError) as exc:
        return {"ok": False, "error": str(exc)}
    except Exception:
        logger.exception("presentation: فشل غير متوقع بفحص الصلاحية — meeting_id=%s", meeting_id)
        return {"ok": False, "error": "تعذّر تنفيذ الطلب بسبب خطأ في الخادم — يُرجى المحاولة مجددًا."}
    async with _presentation_lock(meeting_id):
        try:
            await redis_client.delete(_presentation_key(meeting_id))
        except Exception:  # noqa: BLE001
            logger.warning("presentation.stop: تعذّر حذف الحالة من Redis", exc_info=True)
        await sio.emit(
            "presentation.state", {"presentation": None, "ended_by": user.full_name}, room=_room(meeting_id)
        )
    return {"ok": True}


@sio.on("minutes.editing")
async def minutes_editing(sid: str, data: dict[str, Any] | None) -> None:
    """حدث عابر بحت (لا يُحفَظ) — راجعي تعليق meeting_live_socket القديم."""
    resolved = await _session_user_and_room(sid)
    if resolved is None:
        return
    user, meeting_id = resolved
    section_id = (data or {}).get("section_id")
    if not section_id:
        return
    await sio.emit(
        "minutes.editing",
        {"user_id": str(user.user_id), "full_name": user.full_name, "section_id": section_id},
        room=_room(meeting_id),
    )


@sio.on("minutes.updated")
async def minutes_updated(sid: str, data: dict[str, Any] | None) -> None:
    """يبثّ نسخة المحضر المحفوظة فعليًا (بعد نجاح PUT /minutes/sections
    عبر REST) لبقية الحاضرين — لا يكتب شيئًا هنا، بث فقط."""
    resolved = await _session_user_and_room(sid)
    if resolved is None:
        return
    user, meeting_id = resolved
    sections = (data or {}).get("sections")
    if not isinstance(sections, list):
        return
    await sio.emit(
        "minutes.updated",
        {"user_id": str(user.user_id), "full_name": user.full_name, "sections": sections},
        room=_room(meeting_id),
    )
