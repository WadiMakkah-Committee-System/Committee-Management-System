"""
الهدف:
محادثات المهمة (migration 0055) بين طرف اللجنة (رئيسها وأمين سرها) والشخص المكلّف
بالمهمة، بنفس نمط محادثة إسناد القرارات في وحدة الحوكمة (decision_services).

قرارات صاحب المشروع:
- (2026-12-13) المشاركون: رئيس اللجنة، وأمين سرها، والمكلّف. باقي الأعضاء ما يشوفون
  المحادثة (ولا أصحاب نطاق النظام اللي يشوفون المهمة نفسها). المهمة المكتملة: قراءة فقط.
- (2026-12-14) المحادثة مربوطة بالشخص المكلّف، مو بالمهمة: لكل مكلّف محادثته
  (task_replies.assignee_user_id). إعادة الإسناد لشخص جديد = محادثة نظيفة، ورجوع
  المهمة لنفس الشخص يرجّع محادثته القديمة.
- (2026-12-14) المحادثات القديمة للقراءة فقط: يشوفها الرئيس والأمين وصاحبها.

قواعد العرض والكتابة:
- الرئيس والأمين الحاليان: يشوفون محادثة كل مكلّف (الحالي والسابقين)، ويردّون في
  محادثة المكلّف الحالي فقط.
- المكلّف الحالي: محادثته فقط، ويرد فيها.
- المكلّف السابق: محادثته فقط، للقراءة.
- الرد نص أو مرفق أو الاثنين، وصاحبه يعدّله أو يحذفه خلال 10 دقائق ما دامت المحادثة
  للمكلّف الحالي والمهمة غير مكتملة. القاعدة تفرض المهلة والقراءة فقط أيضًا (0055).

التأثيرات الجانبية: التخزين (المرفقات)، سجل التدقيق، والإشعار (جرس + بريد مختصر).
الصلاحيات مبنية على الأدوار الحالية للجنة والمهمة ومسار الإسناد (مو على الأسماء).
"""

import uuid
from datetime import UTC, datetime, timedelta

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import storage_client
from app.core.background import run_detached
from app.core.config import settings
from app.models.task import Task, TaskStatus
from app.models.task_reply import TaskReply, TaskReplyAttachment
from app.models.user import User
from app.schemas.task_reply import (
    REPLY_EDIT_WINDOW_MINUTES,
    REPLY_MAX_CHARS,
    REPLY_MAX_FILES,
    TaskConversationOut,
    TaskReplyAttachmentOut,
    TaskReplyOut,
    TaskReplyPerson,
    TaskThreadOut,
)
from app.services import audit_service, notification_service
from app.services.task_service.access import _former_assignee_ids
from app.services.task_service.errors import (
    TaskForbiddenError,
    TaskInvalidStateError,
    TaskNotFoundError,
    TaskValidationError,
)
from app.services.task_service.loading import load_task

#: ملف مرفوع: (الاسم، النوع، المحتوى).
UploadedFile = tuple[str, str, bytes]

_STORAGE_PREFIX = "tasks"
_READ_ONLY_COMPLETED = "المهمة مكتملة، والمحادثة للقراءة فقط."
_READ_ONLY_FORMER_FOR_COMMITTEE = "هذه محادثة مع مكلّف سابق، وهي للقراءة فقط."
_READ_ONLY_FORMER_FOR_OWNER = "لم تعد المهمة مسندة إليك، والمحادثة للقراءة فقط."
_NOT_PARTICIPANT = "المحادثة متاحة لرئيس اللجنة وأمين سرها والمكلّف بالمهمة فقط"
_FORMER_THREAD_LOCKED = "المحادثة مع مكلّف سابق للقراءة فقط"

_LABEL_CHAIR = "رئيس اللجنة"
_LABEL_SECRETARY = "أمين السر"
_LABEL_ASSIGNEE = "المكلّف بالمهمة"
_LABEL_FORMER_ASSIGNEE = "المكلّف سابقًا"


class ReplyNotFoundError(TaskNotFoundError):
    """الرد أو المرفق أو المحادثة غير موجودة ضمن هذه المهمة (404)."""


# ============================== الأطراف والصلاحيات ==============================


def _committee_side(task: Task) -> set[uuid.UUID]:
    """طرف اللجنة الحالي (الرئيس والأمين): يشوف كل المحادثات ويرد في الحالية."""
    committee = task.committee
    return {uid for uid in (committee.chair_user_id, committee.secretary_user_id) if uid is not None}


def _writers(task: Task) -> set[uuid.UUID]:
    """من يقدر يكتب في محادثة المكلّف الحالي: طرف اللجنة + المكلّف الحالي."""
    return _committee_side(task) | {task.assignee_user_id}


def _visible_owners(task: Task, actor: User) -> set[uuid.UUID]:
    """
    أصحاب المحادثات اللي يحق لـ actor يشوفها:
    طرف اللجنة = المكلّف الحالي وكل المكلّفين السابقين؛ المكلّف (حالي أو سابق) = نفسه فقط.
    مجموعة فارغة = مو من أطراف أي محادثة.
    """
    formers = _former_assignee_ids(task)
    if actor.user_id in _committee_side(task):
        return {task.assignee_user_id} | formers
    if actor.user_id == task.assignee_user_id or actor.user_id in formers:
        return {actor.user_id}
    return set()


def _role_label(task: Task, user_id: uuid.UUID, owner_id: uuid.UUID) -> str | None:
    """صفة كاتب الرد الآن (الرئيس/الأمين أولًا، ثم صاحب المحادثة: حالي أو سابق)."""
    committee = task.committee
    if user_id == committee.chair_user_id:
        return _LABEL_CHAIR
    if user_id == committee.secretary_user_id:
        return _LABEL_SECRETARY
    if user_id == owner_id:
        return _LABEL_ASSIGNEE if owner_id == task.assignee_user_id else _LABEL_FORMER_ASSIGNEE
    return None


async def _load_task_for_viewer(db: AsyncSession, actor: User, task_id: uuid.UUID) -> tuple[Task, set[uuid.UUID]]:
    """المهمة + أصحاب المحادثات المسموحة لـ actor. غير طرف: 403. المحذوفة: 404."""
    task = await load_task(db, task_id)
    owners = _visible_owners(task, actor)
    if not owners:
        raise TaskForbiddenError(_NOT_PARTICIPANT)
    return task, owners


# ============================== العرض ==============================


def _editable_until(reply: TaskReply) -> datetime:
    return reply.created_at + timedelta(minutes=REPLY_EDIT_WINDOW_MINUTES)


async def _names(db: AsyncSession, user_ids: set[uuid.UUID]) -> dict[uuid.UUID, str]:
    if not user_ids:
        return {}
    rows = await db.execute(select(User.user_id, User.first_name, User.last_name).where(User.user_id.in_(user_ids)))
    return {uid: f"{first} {last}".strip() for uid, first, last in rows.all()}


async def _threads(db: AsyncSession, task: Task, owners: set[uuid.UUID], names: dict[uuid.UUID, str]) -> list[TaskThreadOut]:
    """
    محادثات المهمة المتاحة: محادثة المكلّف الحالي دائمًا (لو مسموحة)، والسابقة اللي فيها ردود.
    الترتيب: الحالية أولًا، ثم الأحدث نشاطًا.
    """
    rows = (
        await db.execute(
            select(TaskReply.assignee_user_id, func.count(), func.max(TaskReply.created_at))
            .where(TaskReply.task_id == task.task_id, TaskReply.assignee_user_id.in_(owners))
            .group_by(TaskReply.assignee_user_id)
        )
    ).all()
    stats = {owner: (count, last) for owner, count, last in rows}
    shown = set(stats)
    if task.assignee_user_id in owners:
        shown.add(task.assignee_user_id)
    threads = [
        TaskThreadOut(
            assignee=TaskReplyPerson(
                user_id=owner,
                full_name=names.get(owner, "—"),
                role_label=_LABEL_ASSIGNEE if owner == task.assignee_user_id else _LABEL_FORMER_ASSIGNEE,
            ),
            is_current=owner == task.assignee_user_id,
            reply_count=stats.get(owner, (0, None))[0],
            last_reply_at=stats.get(owner, (0, None))[1],
        )
        for owner in shown
    ]
    epoch = datetime.min.replace(tzinfo=UTC)
    threads.sort(key=lambda t: (not t.is_current, -(t.last_reply_at or epoch).timestamp()))
    return threads


async def get_conversation(
    db: AsyncSession, *, actor: User, task_id: uuid.UUID, assignee_id: uuid.UUID | None = None
) -> TaskConversationOut:
    """
    الهدف: محادثة مكلّف واحد في المهمة، كما يراها actor.
    المدخلات: assignee_id = صاحب المحادثة المطلوبة. بدونه: محادثة المكلّف الحالي لطرف
    اللجنة والمكلّف الحالي، ومحادثة المكلّف السابق نفسه له.
    المخرجات: الردود بالترتيب الزمني مع مرفقاتها، وقائمة المحادثات المتاحة له، وهل يرد الآن.
    الأخطاء: 403 لغير الأطراف أو لمحادثة شخص آخر، 404 للمهمة المحذوفة أو محادثة غير موجودة.
    """
    task, owners = await _load_task_for_viewer(db, actor, task_id)
    committee_side = _committee_side(task)
    if assignee_id is None:
        assignee_id = task.assignee_user_id if task.assignee_user_id in owners else actor.user_id
    if assignee_id not in owners:
        if actor.user_id in committee_side:
            raise ReplyNotFoundError("المحادثة غير موجودة")
        raise TaskForbiddenError("لا يمكنك الاطلاع على محادثة شخص آخر")

    replies = list(
        (
            await db.scalars(
                select(TaskReply)
                .where(TaskReply.task_id == task.task_id, TaskReply.assignee_user_id == assignee_id)
                .order_by(TaskReply.created_at, TaskReply.reply_id)
            )
        ).all()
    )
    reply_ids = [r.reply_id for r in replies]
    attachments = (
        list(
            (
                await db.scalars(
                    select(TaskReplyAttachment)
                    .where(TaskReplyAttachment.reply_id.in_(reply_ids))
                    .order_by(TaskReplyAttachment.created_at)
                )
            ).all()
        )
        if reply_ids
        else []
    )
    names = await _names(
        db, {r.author_id for r in replies} | {a.uploaded_by for a in attachments} | owners
    )

    by_reply: dict[uuid.UUID, list[TaskReplyAttachmentOut]] = {}
    for a in attachments:
        by_reply.setdefault(a.reply_id, []).append(
            TaskReplyAttachmentOut(
                attachment_id=a.attachment_id,
                file_name=a.file_name,
                mime_type=a.mime_type,
                size_bytes=a.size_bytes,
                uploaded_by_name=names.get(a.uploaded_by),
                created_at=a.created_at,
            )
        )

    completed = task.status == TaskStatus.completed
    is_current = assignee_id == task.assignee_user_id
    writable = is_current and not completed and actor.user_id in _writers(task)
    now = datetime.now(UTC)
    out: list[TaskReplyOut] = []
    for r in replies:
        deleted = r.deleted_at is not None
        until = _editable_until(r)
        editable = writable and r.author_id == actor.user_id and not deleted and now < until
        # طرف المكلّف = صاحب المحادثة (لو مو من طرف اللجنة حاليًا)، وغيره طرف اللجنة.
        side = "incoming" if r.author_id == assignee_id and r.author_id not in committee_side else "outgoing"
        out.append(
            TaskReplyOut(
                reply_id=r.reply_id,
                body=None if deleted else r.body,
                author=TaskReplyPerson(
                    user_id=r.author_id,
                    full_name=names.get(r.author_id, "—"),
                    role_label=_role_label(task, r.author_id, assignee_id),
                ),
                author_side=side,
                attachments=[] if deleted else by_reply.get(r.reply_id, []),
                is_edited=r.edited_at is not None,
                is_deleted=deleted,
                can_edit=editable,
                editable_until=until if editable else None,
                created_at=r.created_at,
            )
        )

    threads = await _threads(db, task, owners, names)
    thread = next((t for t in threads if t.assignee.user_id == assignee_id), None)
    if thread is None:  # محادثة مكلّف سابق بدون ردود (ما تظهر في القائمة)
        thread = TaskThreadOut(
            assignee=TaskReplyPerson(
                user_id=assignee_id, full_name=names.get(assignee_id, "—"), role_label=_LABEL_FORMER_ASSIGNEE
            ),
            is_current=False,
            reply_count=0,
            last_reply_at=None,
        )

    if completed:
        reason = _READ_ONLY_COMPLETED
    elif not is_current:
        reason = _READ_ONLY_FORMER_FOR_COMMITTEE if actor.user_id in committee_side else _READ_ONLY_FORMER_FOR_OWNER
    else:
        reason = None
    return TaskConversationOut(
        thread=thread,
        threads=threads,
        replies=out,
        can_reply=writable,
        read_only_reason=reason,
    )


# ============================== الكتابة ==============================


def _db_message(exc: Exception, default: str) -> str:
    """رسالة القاعدة العربية من trigger (check_violation) بدل نص داخلي."""
    cause = getattr(getattr(exc, "orig", None), "__cause__", None)
    text = getattr(cause, "message", None) or str(getattr(exc, "orig", "") or "")
    for marker in ("الرد", "انتهت مهلة", "المهمة مكتملة", "المهمة محذوفة", "مرفقات الردود", "مكلّف سابق"):
        if marker in text:
            return text.split("\n")[0].replace("ERROR:", "").strip()
    return default


def _check_files(files: list[UploadedFile]) -> None:
    """حتى 5 ملفات، وكل ملف غير فارغ وضمن حد رفع الوثائق (MAX_DOCUMENT_UPLOAD_MB)."""
    if len(files) > REPLY_MAX_FILES:
        raise TaskValidationError(f"الحد الأقصى {REPLY_MAX_FILES} ملفات لكل رد")
    limit = settings.MAX_DOCUMENT_UPLOAD_MB * 1024 * 1024
    for name, _, content in files:
        if not content:
            raise TaskValidationError(f"الملف فارغ: {name}")
        if len(content) > limit:
            raise TaskValidationError(f"حجم الملف يتجاوز الحد المسموح ({settings.MAX_DOCUMENT_UPLOAD_MB} ميجابايت)")


async def _store_files(prefix: str, files: list[UploadedFile]) -> list[tuple[str, str, int, str]]:
    """يرفع الملفات للتخزين ويرجع (الاسم، النوع، الحجم، المسار). عند الفشل يحذف ما رُفع."""
    stored: list[tuple[str, str, int, str]] = []
    try:
        for name, mime, content in files:
            path = f"{prefix}/{uuid.uuid4()}"
            await storage_client.upload_object(path, content, content_type=mime)
            stored.append((name[:255] or "ملف", mime[:150] or "application/octet-stream", len(content), path))
    except Exception:
        await _delete_stored(stored)
        raise
    return stored


async def _delete_stored(stored: list[tuple[str, str, int, str]]) -> None:
    """لا نترك ملفًا يتيمًا في التخزين لو فشل الحفظ في القاعدة."""
    for *_, path in stored:
        try:
            await storage_client.delete_object(path)
        except Exception:  # noqa: BLE001 — أفضل جهد
            pass


async def add_reply(
    db: AsyncSession, *, actor: User, task_id: uuid.UUID, body: str | None, files: list[UploadedFile]
) -> TaskConversationOut:
    """
    الهدف: رد جديد (نص أو مرفقات أو الاثنين) في محادثة المكلّف الحالي.
    من يرد: الرئيس، والأمين، والمكلّف الحالي — والمهمة غير مكتملة.
    التأثيرات الجانبية: رفع الملفات (tasks/<المهمة>/replies/...)، كتابة الرد والمرفقات
    وسجل التدقيق، وإشعار باقي الأطراف (جرس + بريد مختصر بدون نص الرد).
    الأخطاء: TaskForbiddenError، TaskInvalidStateError (مكتملة)، TaskValidationError.
    """
    task = await load_task(db, task_id)
    if actor.user_id not in _writers(task):
        if actor.user_id in _former_assignee_ids(task):
            raise TaskInvalidStateError(_READ_ONLY_FORMER_FOR_OWNER)
        raise TaskForbiddenError(_NOT_PARTICIPANT)
    if task.status == TaskStatus.completed:
        raise TaskInvalidStateError(_READ_ONLY_COMPLETED)
    body = (body or "").strip() or None
    if body is not None and len(body) > REPLY_MAX_CHARS:
        raise TaskValidationError(f"الرد أطول من {REPLY_MAX_CHARS} حرف")
    if body is None and not files:
        raise TaskValidationError("اكتب ردًا أو أرفق ملفًا")
    _check_files(files)

    owner_id = task.assignee_user_id
    stored = await _store_files(f"{_STORAGE_PREFIX}/{task.task_id}/replies", files)
    try:
        reply = TaskReply(task_id=task.task_id, assignee_user_id=owner_id, body=body, author_id=actor.user_id)
        db.add(reply)
        await db.flush()
        for name, mime, size, path in stored:
            db.add(
                TaskReplyAttachment(
                    task_id=task.task_id,
                    reply_id=reply.reply_id,
                    file_name=name,
                    mime_type=mime,
                    size_bytes=size,
                    storage_path=path,
                    uploaded_by=actor.user_id,
                )
            )
        await audit_service.log_action(
            db,
            actor_user_id=actor.user_id,
            action_type="create",
            target_type="task_reply",
            target_id=reply.reply_id,
            metadata={"task_id": str(task.task_id), "assignee_user_id": str(owner_id), "attachments": len(stored)},
        )
        await db.commit()
    except IntegrityError as exc:
        await db.rollback()
        await _delete_stored(stored)
        raise TaskValidationError(_db_message(exc, "تعذّر حفظ الرد")) from exc
    except Exception:
        await db.rollback()
        await _delete_stored(stored)
        raise

    run_detached(
        notification_service.notify_task_reply(
            _writers(task) - {actor.user_id},
            task_id=task.task_id,
            task_title=task.title,
            actor_name=f"{actor.first_name} {actor.last_name}".strip(),
        )
    )
    return await get_conversation(db, actor=actor, task_id=task_id, assignee_id=owner_id)


async def _own_reply(db: AsyncSession, actor: User, task_id: uuid.UUID, reply_id: uuid.UUID) -> TaskReply:
    """
    الرد لازم يكون: من نفس المهمة، ومن كتابة المستخدم، وفي محادثة المكلّف الحالي،
    وغير محذوف، وضمن المهلة، والمهمة غير مكتملة.
    """
    task, owners = await _load_task_for_viewer(db, actor, task_id)
    reply = await db.get(TaskReply, reply_id)
    if reply is None or reply.task_id != task.task_id or reply.assignee_user_id not in owners:
        raise ReplyNotFoundError("الرد غير موجود")
    if reply.author_id != actor.user_id:
        raise TaskForbiddenError("تعديل الرد وحذفه لصاحبه فقط")
    if task.status == TaskStatus.completed:
        raise TaskInvalidStateError(_READ_ONLY_COMPLETED)
    if reply.assignee_user_id != task.assignee_user_id or actor.user_id not in _writers(task):
        raise TaskInvalidStateError(_FORMER_THREAD_LOCKED)
    if reply.deleted_at is not None:
        raise TaskValidationError("الرد محذوف")
    if datetime.now(UTC) >= _editable_until(reply):
        raise TaskValidationError(f"انتهت مهلة تعديل الرد أو حذفه ({REPLY_EDIT_WINDOW_MINUTES} دقائق)")
    return reply


async def edit_reply(
    db: AsyncSession, *, actor: User, task_id: uuid.UUID, reply_id: uuid.UUID, body: str | None
) -> TaskConversationOut:
    """
    الهدف: تعديل نص الرد خلال 10 دقائق (صاحبه فقط). فارغ مسموح لو الرد فيه مرفق.
    التأثيرات الجانبية: النص القديم يُحفظ في سجل التدقيق (ما يظهر بالمنصة). بدون إشعار.
    """
    reply = await _own_reply(db, actor, task_id, reply_id)
    owner_id = reply.assignee_user_id
    body = (body or "").strip() or None
    if body is not None and len(body) > REPLY_MAX_CHARS:
        raise TaskValidationError(f"الرد أطول من {REPLY_MAX_CHARS} حرف")
    if body == reply.body:
        return await get_conversation(db, actor=actor, task_id=task_id, assignee_id=owner_id)
    old_body = reply.body
    reply.body = body
    await audit_service.log_action(
        db,
        actor_user_id=actor.user_id,
        action_type="update",
        target_type="task_reply",
        target_id=reply.reply_id,
        metadata={"task_id": str(task_id), "old_body": old_body},
    )
    try:
        await db.commit()
    except IntegrityError as exc:
        await db.rollback()
        raise TaskValidationError(_db_message(exc, "تعذّر تعديل الرد")) from exc
    return await get_conversation(db, actor=actor, task_id=task_id, assignee_id=owner_id)


async def delete_reply(db: AsyncSession, *, actor: User, task_id: uuid.UUID, reply_id: uuid.UUID) -> TaskConversationOut:
    """
    الهدف: حذف الرد خلال 10 دقائق (صاحبه فقط) — حذف ناعم: يختفي نصه ومرفقاته من
    المنصة ويبقى في القاعدة للتدقيق. بدون إشعار.
    """
    reply = await _own_reply(db, actor, task_id, reply_id)
    owner_id = reply.assignee_user_id
    reply.deleted_at = datetime.now(UTC)
    await audit_service.log_action(
        db,
        actor_user_id=actor.user_id,
        action_type="delete",
        target_type="task_reply",
        target_id=reply.reply_id,
        metadata={"task_id": str(task_id)},
    )
    try:
        await db.commit()
    except IntegrityError as exc:
        await db.rollback()
        raise TaskValidationError(_db_message(exc, "تعذّر حذف الرد")) from exc
    return await get_conversation(db, actor=actor, task_id=task_id, assignee_id=owner_id)


async def download_reply_attachment(
    db: AsyncSession, *, actor: User, task_id: uuid.UUID, attachment_id: uuid.UUID
) -> tuple[TaskReplyAttachment, bytes]:
    """تنزيل مرفق رد — لمن يحق له رؤية محادثته فقط. مرفقات الرد المحذوف ما تنزل (404)."""
    task, owners = await _load_task_for_viewer(db, actor, task_id)
    attachment = await db.get(TaskReplyAttachment, attachment_id)
    if attachment is None or attachment.task_id != task.task_id:
        raise ReplyNotFoundError("المرفق غير موجود")
    reply = await db.get(TaskReply, attachment.reply_id)
    if reply is None or reply.deleted_at is not None or reply.assignee_user_id not in owners:
        raise ReplyNotFoundError("المرفق غير موجود")
    return attachment, await storage_client.download_object(attachment.storage_path)
