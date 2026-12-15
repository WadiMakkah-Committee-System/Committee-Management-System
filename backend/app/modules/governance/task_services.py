"""
الهدف:
منطق العمل لمهام الجهات — المرحلة 2.

المسؤولية:
- assign_options: اللجان التي يقدر المستخدم يُسند منها والجهات المسموحة لكل لجنة.
- create_task: إسناد مهمة من لجنة إلى جهة عبر مسار نشط يسمح بالمهام.
- list_tasks / get_task_detail: العرض حسب قواعد الرؤية (access.py).
- update_status / add_reply / add_attachment / download_attachment.
- كل عملية تُسجَّل في gov_task_events (مسار المهمة) + سجل التدقيق.
- add_attachment (إضافة 2026-12، طلب لجين): كل مرفق يُحفظ مرتين إضافيًا —
  (أ) GovTaskAttachment كما هو (التخزين والعرض داخل تفاصيل المهمة، بلا
  تغيير)، (ب) وثيقة حقيقية بوحدة "إدارة الوثائق" (نفس نمط
  app/services/task_service/attachments.py بالضبط) مربوطة عبر document_links
  بـlinked_entity_type='gov_task_attachment' — فتظهر مرتّبة ضمن مرفقات
  اللجنة (اللجنتين: المُسنِدة والمستلمة، أيّهما لجنة فعلًا) بصفحة الوثائق
  العامة، دون المساس بجدول gov_task_attachments أو مساره الحالي إطلاقًا
  (إضافي بحت). الرؤية مقصورة على اللجنة/اللجان (is_public=False دائمًا) —
  نفس قيد الخصوصية المطبَّق على كل مرفقات اللجان الأخرى.

قواعد العمل:
1) المرسل يجب أن يكون عضوًا في اللجنة المُسنِدة ويملك gov.tasks.assign فيها.
2) لا إسناد إلا عبر مسار نشط allow_task إلى جهة نشطة (لا إسناد للأعلى).
3) الحالة: الجهة المستلمة فقط (can_respond). المرفقات والرد: طرفا المهمة
   كلاهما (can_respond أو is_sender_side — نفس منطق can_reply بالضبط،
   تصحيح 2026-12 — راجعي add_attachment أدناه).
4) المهمة المكتملة لا تقبل تغيير حالة إلا بإعادة فتحها من المسؤول نفسه.
5) المهمة غير المرئية تُعامل كغير موجودة (404) — منع IDOR وكشف الوجود.

الأخطاء: GovTaskNotFound (404)، GovTaskForbidden (403)، ValueError (400).
الأداء: القائمة = استعلام واحد بشرط مفهرس + استعلام أسماء واحد + عدّ ردود واحد.
"""

import uuid
from datetime import UTC, datetime, timedelta

from sqlalchemy import func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.background import run_detached
from app.core import storage_client
from app.models.committee import Committee
from app.models.document import DocumentLink
from app.models.user import User
from app.modules.governance import access
from app.modules.governance.task_schemas import GovEntityTaskBriefOut
from app.services import document_service
from app.services.committee_access import CommitteeAccess
from app.services.meeting_service.errors import MeetingForbiddenError, MeetingNotFoundError
from app.services.meeting_service.loading import load_committee
from app.modules.governance.models import (
    TASK_REPLY_EDIT_WINDOW_MINUTES,
    GovEntity,
    GovEntityTask,
    GovEntityType,
    GovTaskAttachment,
    GovTaskEvent,
    GovTaskReply,
)
from app.modules.governance.files import check_upload
from app.modules.governance.notify import notify_task_event
from app.modules.governance.schemas import GovEntityBrief
from app.modules.governance.services import allowed_targets
from app.modules.governance.task_schemas import (
    GovAssignOption,
    GovPersonBrief,
    GovTaskAttachmentOut,
    GovTaskCreate,
    GovTaskDetailOut,
    GovTaskEventOut,
    GovTaskOut,
    GovTaskReplyOut,
)
from app.modules.governance.task_schemas import GovTaskReplyEdit
from app.services import audit_service

STATUS_LABELS_AR = {"todo": "جديدة", "in_progress": "قيد التنفيذ", "on_hold": "معلّقة", "completed": "مكتملة"}


class GovTaskNotFound(Exception):
    """المهمة غير موجودة أو غير مرئية للمستخدم (404)."""


class GovTaskForbidden(Exception):
    """المستخدم يرى المهمة لكنه لا يملك هذا الإجراء (403)."""


# نوع ربط مرآة مرفقات مهام الجهات بوحدة الوثائق العامة — راجعي docstring
# رأس الملف وadd_attachment أدناه. قيمة مستقلة تمامًا عن 'task_attachment'
# (مرفقات مهام النواة) حتى لا تختلط القائمتان بأي استعلام.
_DOC_LINK_TYPE = "gov_task_attachment"


# ------------------------------------------------------------ helpers


def _full_name(first: str | None, middle: str | None, last: str | None) -> str:
    return " ".join(part for part in (first, middle, last) if part)


async def _names(db: AsyncSession, ids: set[uuid.UUID]) -> dict[uuid.UUID, str]:
    ids = {i for i in ids if i}
    if not ids:
        return {}
    rows = await db.execute(
        select(User.user_id, User.first_name, User.middle_name, User.last_name).where(User.user_id.in_(ids))
    )
    return {uid: _full_name(f, m, l) for uid, f, m, l in rows.all()}


async def _secretaries(db: AsyncSession, committee_ids: set[uuid.UUID]) -> dict[uuid.UUID, uuid.UUID]:
    if not committee_ids:
        return {}
    rows = await db.execute(
        select(Committee.committee_id, Committee.secretary_user_id).where(Committee.committee_id.in_(committee_ids))
    )
    return {cid: sid for cid, sid in rows.all() if sid}


def _responsible_id(entity: GovEntity, secretaries: dict[uuid.UUID, uuid.UUID]) -> uuid.UUID | None:
    """المسؤول المعروض: أمين سر اللجنة الحالي (يتحدّث تلقائيًا)، أو الشخص نفسه، أو لا أحد للإدارة."""
    if entity.entity_type == GovEntityType.committee.value:
        return secretaries.get(entity.committee_id)
    if entity.entity_type == GovEntityType.user.value:
        return entity.user_id
    return None


def _person(uid: uuid.UUID | None, names: dict[uuid.UUID, str]) -> GovPersonBrief | None:
    return GovPersonBrief(user_id=uid, full_name=names[uid]) if uid and uid in names else None


def _side(scope: access.UserScope, task: GovEntityTask) -> str:
    recipient = access.is_recipient_viewer(scope, task.to_entity, task.created_at) or access.can_respond(scope, task)
    return "incoming" if recipient else "outgoing"


def _to_out(task, scope, names, secretaries, replies_count=0) -> dict:
    return dict(
        task_id=task.task_id,
        title=task.title,
        description=task.description,
        priority=task.priority,
        status=task.status,
        start_date=task.start_date,
        end_date=task.end_date,
        from_entity=GovEntityBrief.model_validate(task.from_entity),
        to_entity=GovEntityBrief.model_validate(task.to_entity),
        sender=_person(task.created_by, names),
        responsible=_person(_responsible_id(task.to_entity, secretaries), names),
        my_side=_side(scope, task),
        can_respond=access.can_respond(scope, task),
        can_reply=access.can_reply(scope, task),
        replies_count=replies_count,
        completed_at=task.completed_at,
        created_at=task.created_at,
    )


async def _load_visible(db: AsyncSession, actor: User, task_id: uuid.UUID):
    task = await db.get(GovEntityTask, task_id)
    if task is None:
        raise GovTaskNotFound()
    scope = await access.load_scope(db, actor)
    if not access.can_view(scope, task):
        raise GovTaskNotFound()
    return task, scope


def _event(task_id: uuid.UUID, event_type: str, actor_id: uuid.UUID, **details) -> GovTaskEvent:
    return GovTaskEvent(task_id=task_id, event_type=event_type, actor_id=actor_id, details=details)


def _db_message(exc: Exception, default: str) -> str:
    """رسالة القاعدة العربية من trigger (check_violation) بدل نص داخلي — نفس نمط decision_services._db_message."""
    cause = getattr(getattr(exc, "orig", None), "__cause__", None)
    text = getattr(cause, "message", None) or str(getattr(exc, "orig", "") or "")
    for marker in ("الرد", "انتهت مهلة"):
        if marker in text:
            return text.split("\n")[0].replace("ERROR:", "").strip()
    return default


def _editable_until(reply: GovTaskReply) -> datetime:
    return reply.created_at + timedelta(minutes=TASK_REPLY_EDIT_WINDOW_MINUTES)


# ------------------------------------------------------------ assign


async def assign_options(db: AsyncSession, actor: User) -> list[GovAssignOption]:
    """اللجان التي يملك فيها المستخدم gov.tasks.assign، والجهات المسموحة لكل منها (فارغة = لا تُعرض)."""
    scope = await access.load_scope(db, actor)
    if not scope.assign_committees:
        return []
    names = dict(
        (await db.execute(
            select(Committee.committee_id, Committee.name).where(Committee.committee_id.in_(scope.assign_committees))
        )).all()
    )
    options = []
    for committee_id in scope.assign_committees:
        targets = await allowed_targets(db, committee_id=committee_id, kind="task")
        if targets:
            options.append(
                GovAssignOption(
                    committee_id=committee_id,
                    committee_name=names.get(committee_id, ""),
                    targets=[GovEntityBrief.model_validate(t) for t in targets],
                )
            )
    return sorted(options, key=lambda o: o.committee_name)


async def create_task(db: AsyncSession, *, actor: User, payload: GovTaskCreate) -> GovTaskOut:
    """
    الهدف: إسناد مهمة لجهة.
    الصلاحيات: عضو في اللجنة المُسنِدة يملك gov.tasks.assign فيها (يُتحقق في الخادم).
    التأثيرات: إدراج المهمة + حدث created + سجل تدقيق (معاملة واحدة)، ثم إشعار الجهة المستلمة.
    """
    scope = await access.load_scope(db, actor)
    if payload.from_committee_id not in scope.assign_committees:
        raise GovTaskForbidden("لا تملك صلاحية الإسناد من هذه اللجنة")
    targets = {t.entity_id: t for t in await allowed_targets(db, committee_id=payload.from_committee_id, kind="task")}
    target = targets.get(payload.to_entity_id)
    if target is None:
        raise ValueError("لا يوجد مسار إسناد مهام نشط من هذه اللجنة إلى الجهة المختارة")
    from_entity = (
        await db.execute(select(GovEntity).where(GovEntity.committee_id == payload.from_committee_id))
    ).scalar_one()

    task = GovEntityTask(
        from_entity_id=from_entity.entity_id,
        to_entity_id=target.entity_id,
        title=payload.title,
        description=(payload.description or "").strip() or None,
        priority=payload.priority,
        start_date=payload.start_date,
        end_date=payload.end_date,
        created_by=actor.user_id,
    )
    db.add(task)
    await db.flush()
    db.add(_event(task.task_id, "created", actor.user_id))
    await audit_service.log_action(
        db,
        actor_user_id=actor.user_id,
        action_type="create",
        target_type="gov_entity_task",
        target_id=task.task_id,
        metadata={"from_entity_id": str(from_entity.entity_id), "to_entity_id": str(target.entity_id)},
    )
    await db.commit()

    task = await db.get(GovEntityTask, task.task_id, populate_existing=True)
    recipients = await access.entity_viewers(db, task.to_entity)
    run_detached(
        notify_task_event(
            recipients,
            task_id=task.task_id,
            event_type="gov_task_assigned",
            title=f"مهمة جديدة من {task.from_entity.name_ar}: {task.title}",
            body=f"أُسندت إلى {task.to_entity.name_ar}.",
            actor_user_id=actor.user_id,
        )
    )
    secretaries = await _secretaries(db, {task.to_entity.committee_id} - {None})
    names = await _names(db, {actor.user_id, *secretaries.values(), task.to_entity.user_id})
    return GovTaskOut(**_to_out(task, scope, names, secretaries))


# ------------------------------------------------------------ read


async def list_committee_entity_tasks_brief(
    db: AsyncSession, *, actor: User, committee_id: uuid.UUID
) -> list[GovEntityTaskBriefOut]:
    """
    الهدف: مهام الجهات (مُسندة من/إلى هذه اللجنة) لقسم "مهام" بصفحة الوثائق
    > مرفقات اللجنة — تُدمَج بالواجهة مع committee_attachments_service.
    list_committee_tasks_brief (مهام النواة العادية) بقائمة واحدة (طلب
    لجين 2026-12: "مع بعض مو قسم جديد"). لهذا تتعمّد هذه الدالة إعادة
    استخدام نفس بوابة tasks.view على اللجنة بالضبط (لا صلاحيات
    gov.tasks.* الخاصة بالتصرف داخل المهمة — تلك غير ذات صلة هنا، مجرد
    ظهور اسم المهمة ضمن مرفقات لجنتها).

    المخرجات: فارغة دائمًا إن لم تكن هذه اللجنة جهة حوكمة أصلًا (لا
    GovEntity لها) — أي لجنة عادية غير مرتبطة بوحدة الحوكمة لا تتأثر
    إطلاقًا.
    الأخطاء: MeetingNotFoundError (404) لجنة غير موجودة، MeetingForbiddenError (403).
    """
    committee = await load_committee(db, committee_id)
    if not await CommitteeAccess(db, actor).has(committee, "tasks.view"):
        raise MeetingForbiddenError("ليست لديك صلاحية عرض مهام هذه اللجنة")

    entity_id = await db.scalar(select(GovEntity.entity_id).where(GovEntity.committee_id == committee_id))
    if entity_id is None:
        return []

    rows = await db.execute(
        select(GovEntityTask.task_id, GovEntityTask.title, GovEntityTask.status, GovEntityTask.created_at)
        .where(or_(GovEntityTask.from_entity_id == entity_id, GovEntityTask.to_entity_id == entity_id))
        .order_by(GovEntityTask.created_at.desc())
    )
    return [
        GovEntityTaskBriefOut(task_id=r.task_id, title=r.title, status=r.status, created_at=r.created_at)
        for r in rows.all()
    ]


async def list_tasks(db: AsyncSession, *, actor: User, side: str | None = None) -> list[GovTaskOut]:
    """
    الهدف: مهام الجهات المرئية للمستخدم. side: incoming / outgoing / None (الكل).
    الأداء: شرط SQL واحد (visible_tasks_clause) + استعلامان للأسماء وعدد الردود.
    """
    scope = await access.load_scope(db, actor)
    entities = list((await db.execute(select(GovEntity))).scalars().all())
    stmt = (
        select(GovEntityTask)
        .where(access.visible_tasks_clause(scope, entities))
        .order_by(GovEntityTask.created_at.desc())
        .limit(500)
    )
    tasks = list((await db.execute(stmt)).unique().scalars().all())
    if side in ("incoming", "outgoing"):
        tasks = [t for t in tasks if _side(scope, t) == side]
    if not tasks:
        return []

    counts = dict(
        (await db.execute(
            select(GovTaskReply.task_id, func.count())
            .where(GovTaskReply.task_id.in_([t.task_id for t in tasks]))
            .group_by(GovTaskReply.task_id)
        )).all()
    )
    secretaries = await _secretaries(db, {t.to_entity.committee_id for t in tasks if t.to_entity.committee_id})
    names = await _names(
        db, {t.created_by for t in tasks} | set(secretaries.values()) | {t.to_entity.user_id for t in tasks}
    )
    return [GovTaskOut(**_to_out(t, scope, names, secretaries, counts.get(t.task_id, 0))) for t in tasks]


async def get_task_detail(db: AsyncSession, *, actor: User, task_id: uuid.UUID) -> GovTaskDetailOut:
    """تفاصيل المهمة: الردود + المرفقات + المسار. 404 إذا لم تكن مرئية."""
    task, scope = await _load_visible(db, actor, task_id)
    replies = list(
        (await db.execute(
            select(GovTaskReply).where(GovTaskReply.task_id == task_id).order_by(GovTaskReply.created_at)
        )).scalars().all()
    )
    attachments = list(
        (await db.execute(
            select(GovTaskAttachment).where(GovTaskAttachment.task_id == task_id).order_by(GovTaskAttachment.created_at)
        )).scalars().all()
    )
    events = list(
        (await db.execute(
            select(GovTaskEvent).where(GovTaskEvent.task_id == task_id).order_by(GovTaskEvent.created_at)
        )).scalars().all()
    )
    secretaries = await _secretaries(db, {task.to_entity.committee_id} - {None})
    names = await _names(
        db,
        {task.created_by, task.to_entity.user_id, *secretaries.values()}
        | {r.author_id for r in replies}
        | {a.uploaded_by for a in attachments}
        | {e.actor_id for e in events},
    )
    # جهة الرد: هل الكاتب من طرف المرسل (المنشئ أو حامل الإسناد بلجنته)؟
    sender_side = await access.sender_side_users(db, task)
    base = _to_out(task, scope, names, secretaries, len(replies))
    now = datetime.now(UTC)

    def _reply_out(r: GovTaskReply) -> GovTaskReplyOut:
        deleted = r.deleted_at is not None
        until = _editable_until(r)
        mine = r.author_id == actor.user_id
        return GovTaskReplyOut(
            reply_id=r.reply_id,
            body=None if deleted else r.body,
            author=_person(r.author_id, names),
            author_side="outgoing" if r.author_id in sender_side else "incoming",
            is_edited=r.edited_at is not None,
            is_deleted=deleted,
            can_edit=mine and not deleted and now < until,
            editable_until=until if mine and not deleted and now < until else None,
            created_at=r.created_at,
        )

    return GovTaskDetailOut(
        **base,
        replies=[_reply_out(r) for r in replies],
        attachments=[
            GovTaskAttachmentOut(
                attachment_id=a.attachment_id,
                reply_id=a.reply_id,
                file_name=a.file_name,
                mime_type=a.mime_type,
                size_bytes=a.size_bytes,
                uploaded_by_name=names.get(a.uploaded_by),
                created_at=a.created_at,
            )
            for a in attachments
        ],
        events=[
            GovTaskEventOut(
                event_type=e.event_type, actor_name=names.get(e.actor_id), details=e.details, created_at=e.created_at
            )
            for e in events
        ],
    )


# ------------------------------------------------------------ act


async def update_status(db: AsyncSession, *, actor: User, task_id: uuid.UUID, status: str) -> GovTaskDetailOut:
    """تغيير الحالة — الجهة المستلمة فقط (can_respond). يُشعر طرف المرسل."""
    task, scope = await _load_visible(db, actor, task_id)
    if not access.can_respond(scope, task):
        raise GovTaskForbidden("تغيير الحالة متاح للمسؤول في الجهة المستلمة فقط")
    if task.status == status:
        return await get_task_detail(db, actor=actor, task_id=task_id)
    old = task.status
    task.status = status
    task.completed_at = datetime.now(UTC) if status == "completed" else None
    db.add(_event(task.task_id, "status_changed", actor.user_id, old=old, new=status))
    await audit_service.log_action(
        db, actor_user_id=actor.user_id, action_type="update",
        target_type="gov_entity_task", target_id=task.task_id, metadata={"old": old, "new": status},
    )
    await db.commit()
    recipients = await access.sender_side_users(db, task)
    run_detached(
        notify_task_event(
            recipients,
            task_id=task.task_id,
            event_type="gov_task_status",
            title=f"تحديث حالة: {task.title}",
            body=f"{task.to_entity.name_ar}: {STATUS_LABELS_AR.get(status, status)}",
            actor_user_id=actor.user_id,
        )
    )
    return await get_task_detail(db, actor=actor, task_id=task_id)


async def add_reply(db: AsyncSession, *, actor: User, task_id: uuid.UUID, body: str) -> GovTaskReplyOut:
    """
    رد داخل المهمة (الطريق الوحيد للأعلى). الطرفان: المسؤول المستلم أو طرف المرسل.
    الإشعار يذهب للطرف الآخر.
    """
    task, scope = await _load_visible(db, actor, task_id)
    if not access.can_reply(scope, task):
        raise GovTaskForbidden("الرد متاح للمسؤول في الجهة المستلمة أو للجهة المُسنِدة فقط")
    reply = GovTaskReply(task_id=task.task_id, body=body, author_id=actor.user_id)
    db.add(reply)
    await db.flush()
    db.add(_event(task.task_id, "replied", actor.user_id, reply_id=str(reply.reply_id)))
    await db.commit()
    await db.refresh(reply)

    sender_side = await access.sender_side_users(db, task)
    from_sender = actor.user_id in sender_side
    recipients = await access.entity_responders(db, task.to_entity) if from_sender else sender_side
    run_detached(
        notify_task_event(
            recipients,
            task_id=task.task_id,
            event_type="gov_task_replied",
            title=f"رد جديد على: {task.title}",
            body=f"من {(task.from_entity if from_sender else task.to_entity).name_ar}",
            actor_user_id=actor.user_id,
        )
    )
    names = await _names(db, {actor.user_id})
    return GovTaskReplyOut(
        reply_id=reply.reply_id,
        body=reply.body,
        author=_person(actor.user_id, names),
        author_side="outgoing" if from_sender else "incoming",
        can_edit=True,
        editable_until=_editable_until(reply),
        created_at=reply.created_at,
    )


async def _own_reply(db: AsyncSession, actor: User, task_id: uuid.UUID, reply_id: uuid.UUID):
    """الرد لازم يكون من نفس المهمة المرئية، ومن كتابة المستخدم، وغير محذوف، وضمن المهلة."""
    task, scope = await _load_visible(db, actor, task_id)
    reply = await db.get(GovTaskReply, reply_id)
    if reply is None or reply.task_id != task.task_id:
        raise GovTaskNotFound()
    if reply.author_id != actor.user_id:
        raise GovTaskForbidden("تعديل الرد وحذفه لصاحبه فقط")
    if reply.deleted_at is not None:
        raise ValueError("الرد محذوف")
    if datetime.now(UTC) >= _editable_until(reply):
        raise ValueError(f"انتهت مهلة تعديل الرد أو حذفه ({TASK_REPLY_EDIT_WINDOW_MINUTES} دقائق)")
    return task, reply


async def edit_reply(
    db: AsyncSession, *, actor: User, task_id: uuid.UUID, reply_id: uuid.UUID, body: str
) -> GovTaskDetailOut:
    """تعديل نص الرد خلال المهلة (صاحبه فقط). النص القديم يُحفظ في مسار المهمة للتدقيق."""
    task, reply = await _own_reply(db, actor, task_id, reply_id)
    if body == reply.body:
        return await get_task_detail(db, actor=actor, task_id=task_id)
    old_body = reply.body
    reply.body = body
    db.add(_event(task.task_id, "reply_edited", actor.user_id, reply_id=str(reply.reply_id), old_body=old_body))
    try:
        await db.commit()
    except IntegrityError as exc:
        await db.rollback()
        raise ValueError(_db_message(exc, "تعذّر تعديل الرد")) from exc
    return await get_task_detail(db, actor=actor, task_id=task_id)


async def delete_reply(db: AsyncSession, *, actor: User, task_id: uuid.UUID, reply_id: uuid.UUID) -> GovTaskDetailOut:
    """حذف الرد خلال المهلة (صاحبه فقط) — حذف ناعم: يختفي نصه من المنصة ويبقى للتدقيق."""
    task, reply = await _own_reply(db, actor, task_id, reply_id)
    reply.deleted_at = datetime.now(UTC)
    db.add(_event(task.task_id, "reply_deleted", actor.user_id, reply_id=str(reply.reply_id)))
    try:
        await db.commit()
    except IntegrityError as exc:
        await db.rollback()
        raise ValueError(_db_message(exc, "تعذّر حذف الرد")) from exc
    return await get_task_detail(db, actor=actor, task_id=task_id)


async def add_attachment(
    db: AsyncSession, *, actor: User, task_id: uuid.UUID, file_name: str, mime_type: str, content: bytes
) -> GovTaskAttachmentOut:
    """
    رفع مرفق — المسؤول بالجهة المستلمة (can_respond) أو الطرف المُسنِد
    (is_sender_side)، بنفس منطق can_reply بالضبط (طلب لجين 2026-12:
    "الي يسند المهمة يحط مرفقات نفس والي المهمة مسندة له يقدر يرفق أكثر
    من واحد" — الطرفان يرفعان، لا الجهة المستلمة فقط). كانت مقيَّدة
    بـcan_respond وحدها، فحتى مرفق المُسنِد وقت الإنشاء نفسه (AssignEntityTaskModal)
    كان يفشل صامتًا (بلاغ لجين 2026-12).
    التخزين: storage_client الحالي (Supabase أو محلي) بمسار governance/tasks/<task>/<attachment>.
    الحد: MAX_DOCUMENT_UPLOAD_MB (نفس حد وثائق النظام).
    """
    task, scope = await _load_visible(db, actor, task_id)
    if not (access.can_respond(scope, task) or access.is_sender_side(scope, task)):
        raise GovTaskForbidden("رفع المرفقات متاح لطرفي المهمة (المُسنِد والمسؤول بالجهة المستلمة) فقط")
    check_upload(content)

    attachment_id = uuid.uuid4()
    path = f"governance/tasks/{task.task_id}/{attachment_id}"
    await storage_client.upload_object(path, content, content_type=mime_type)
    attachment = GovTaskAttachment(
        attachment_id=attachment_id,
        task_id=task.task_id,
        file_name=file_name[:255],
        mime_type=mime_type[:150],
        size_bytes=len(content),
        storage_path=path,
        uploaded_by=actor.user_id,
    )
    db.add(attachment)
    db.add(_event(task.task_id, "attachment_added", actor.user_id, file_name=file_name[:255]))
    try:
        await db.commit()
    except Exception:
        await db.rollback()
        await storage_client.delete_object(path)  # لا نترك ملفًا يتيمًا في التخزين
        raise
    await db.refresh(attachment)

    # مرآة إضافية بوحدة الوثائق العامة (إضافي بحت — بعد نجاح الحفظ الأساسي
    # أعلاه تمامًا، بمعاملة مستقلة): تُحفظ وثيقة حقيقية مرئية للجنة/اللجان
    # الطرف فيها (المُسنِدة والمستلمة، أيّهما لجنة فعلًا)، فتظهر مرتّبة ضمن
    # "مرفقات اللجنة" بصفحة الوثائق العامة. فشلها لا يفشّل رفع المرفق نفسه
    # إطلاقًا — GovTaskAttachment أعلاه يبقى السجل الرسمي الوحيد الذي يعتمد
    # عليه التنزيل والصلاحيات داخل المهمة.
    committee_ids = {cid for cid in (task.from_entity.committee_id, task.to_entity.committee_id) if cid}
    if committee_ids:
        try:
            document = await document_service.create_document(
                db,
                actor=actor,
                title=file_name,
                description=None,
                category_id=None,
                is_public=False,
                department_ids=[],
                committee_ids=list(committee_ids),
                user_ids=[],
                file_name=file_name,
                mime_type=mime_type,
                content=content,
            )
            db.add(
                DocumentLink(
                    document_id=document.document_id,
                    linked_entity_type=_DOC_LINK_TYPE,
                    linked_entity_id=task.task_id,
                    linked_by=actor.user_id,
                )
            )
            await db.commit()
        except Exception:
            await db.rollback()

    names = await _names(db, {actor.user_id})
    return GovTaskAttachmentOut(
        attachment_id=attachment.attachment_id,
        reply_id=None,
        file_name=attachment.file_name,
        mime_type=attachment.mime_type,
        size_bytes=attachment.size_bytes,
        uploaded_by_name=names.get(actor.user_id),
        created_at=attachment.created_at,
    )


async def download_attachment(
    db: AsyncSession, *, actor: User, task_id: uuid.UUID, attachment_id: uuid.UUID
) -> tuple[GovTaskAttachment, bytes]:
    """تنزيل مرفق — لكل من يرى المهمة (عرض فقط لبقية الأعضاء)."""
    task, _ = await _load_visible(db, actor, task_id)
    attachment = await db.get(GovTaskAttachment, attachment_id)
    if attachment is None or attachment.task_id != task.task_id:
        raise GovTaskNotFound()
    return attachment, await storage_client.download_object(attachment.storage_path)
