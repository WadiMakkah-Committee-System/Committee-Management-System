"""
الهدف:
منطق العمل لإسناد القرارات وتعميمها في وحدة الحوكمة (g0004 — بدل إحالة القرارات).
مرجع المتطلبات: claude/decision_assignments_spec.md (مشروع "ادارة اللجان").

المسؤولية:
- assign_options / meeting_decisions: بيانات نافذة "إسناد قرار" وخانة "قرارات الاجتماعات".
- create_assignments: إسناد قرار (موجود أو جديد) لجهة أو أكثر — كل قرار مع كل جهة إسناد مستقل.
- list_assignments / get_detail / list_my_shares: الوارد والصادر والتفاصيل.
- update_status / add_reply / edit_reply / delete_reply: المتابعة والمحادثة (تعديل وحذف 10 دقائق).
- download_attachment / download_decision_document: التنزيل بعد فحص الرؤية.
- decision_panel / share_decision: زرا "إسناد قرار" و"تعميم قرار" في صفحة القرار.
- profile_flags: أعلام /users/me (التاريخ الاختياري، ووجود قرارات واردة).

قواعد العمل:
1) المُسنِد يملك gov.decisions.assign في لجنة القرار، والقرار معتمد وغير محذوف (والقاعدة تفرضه).
2) لا إسناد إلا عبر مسار نشط allow_decision إلى جهة نشطة. الإسناد للأعلى = مسار يُضاف.
3) "قرار جديد": يُنشأ نهائيًا ويُعتمد بخدمة النواة نفسها (decisions.create وdecisions.approve
   تُفحص هناك)، ثم يُسند. التاريخان اختياريان (نقطة التوسعة decisions.dates_optional).
4) نفس القرار لا يُسند لنفس الجهة مرتين — المكرر يُتخطى ويُرجع عدده.
5) الحالة للجهة المستلمة فقط. المحادثة للطرفين، وكل رد يقبل مرفقات.
6) تعديل الرد وحذفه: صاحبه فقط، خلال 10 دقائق (والقاعدة تفرض المهلة). الحذف ناعم.
7) التعميم: من يملك gov.decisions.share_members، لأعضاء لجنة القرار فقط، للاطلاع.
8) أي إسناد غير مرئي = 404 (منع IDOR وكشف الوجود).

الأخطاء: GovDecisionNotFound (404)، GovDecisionForbidden (403)، GovConflictError (409)،
ValueError (400)، وأخطاء خدمة القرارات في النواة تُترك للمسار يحوّلها.
"""

import uuid
from datetime import UTC, datetime, timedelta

from sqlalchemy import exists, func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import storage_client
from app.core.background import run_detached
from app.models.committee import Committee, committee_members
from app.models.decision import Decision, DecisionClassification, DecisionStatus
from app.models.document import Document, DocumentLink
from app.models.meeting import Meeting
from app.models.role import Role
from app.models.user import User, UserStatus
from app.modules.governance import access, decision_access
from app.modules.governance.decision_models import (
    REPLY_EDIT_WINDOW_MINUTES,
    GovDecisionAssignment,
    GovDecisionAssignmentAttachment,
    GovDecisionAssignmentEvent,
    GovDecisionAssignmentReply,
    GovDecisionShare,
)
from app.modules.governance.decision_schemas import (
    MAX_FILES,
    REPLY_MAX,
    GovAssignOption,
    GovAssignResult,
    GovAttachmentOut,
    GovDecisionAssignCreate,
    GovDecisionAssignmentDetailOut,
    GovDecisionAssignmentOut,
    GovDecisionBrief,
    GovDecisionDocumentOut,
    GovDecisionPanel,
    GovDecisionShareCreate,
    GovEventOut,
    GovMeetingDecisionItem,
    GovMeetingDecisionsGroup,
    GovMemberOption,
    GovReplyOut,
    GovShareOut,
    GovShareResult,
)
from app.modules.governance.files import check_upload
from app.modules.governance.models import GovEntity, GovEntityTask, GovEntityType, GovRoutingRule
from app.modules.governance.notify import notify_decision_assignment_event, notify_decision_share
from app.modules.governance.schemas import GovEntityBrief
from app.modules.governance.services import GovConflictError, allowed_targets
from app.modules.governance.task_services import _names, _person, _responsible_id, _secretaries
from app.services import audit_service, decision_service, document_service, notification_service
from app.services.committee_access import CommitteeAccess

STATUS_LABELS_AR = {"todo": "جديد", "in_progress": "قيد التنفيذ", "on_hold": "معلّق", "completed": "مكتمل"}
#: مكان ملفات الإسناد في التخزين (uninstall.sql يذكره للحذف اليدوي).
STORAGE_PREFIX = "governance/decisions"
#: نوع ربط مرفقات القرار في النواة (document_links.linked_entity_type).
_DECISION_LINK_TYPE = "decision"
#: نوع ربط مرآة مرفقات الإسناد بوحدة الوثائق العامة — نفس نمط
#: task_services._DOC_LINK_TYPE بالضبط (طلب لجين 2026-12-13: مرفق أرفقه
#: بإسناد قرار ما يظهر بمرفقات اللجان بصفحة الوثائق، خلاف مهام الجهات).
_DOC_LINK_TYPE = "gov_decision_assignment_attachment"


class GovDecisionNotFound(Exception):
    """الإسناد أو القرار غير موجود أو غير مرئي (404)."""


class GovDecisionForbidden(Exception):
    """المستخدم يرى لكنه لا يملك هذا الإجراء (403)."""


#: ملف مرفوع جاهز للحفظ: (الاسم، النوع، المحتوى).
UploadedFile = tuple[str, str, bytes]


# ------------------------------------------------------------ helpers


def _approved(status) -> bool:
    return getattr(status, "value", status) == DecisionStatus.approved.value


def _check_files(files: list[UploadedFile]) -> None:
    if len(files) > MAX_FILES:
        raise ValueError(f"الحد الأقصى {MAX_FILES} ملفات")
    for _, _, content in files:
        check_upload(content)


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


async def _mirror_attachments_to_documents(
    db: AsyncSession, *, actor: User, assignment: GovDecisionAssignment, files: list[UploadedFile]
) -> None:
    """مرآة إضافية بوحدة الوثائق العامة — نفس نمط task_services.add_attachment
    بالضبط (طلب لجين 2026-12-13). إضافي بحت بمعاملة مستقلة بعد نجاح الحفظ
    الأساسي؛ فشلها لا يفشّل رفع المرفق نفسه — GovDecisionAssignmentAttachment
    يبقى السجل الرسمي الوحيد الذي يعتمد عليه التنزيل والصلاحيات."""
    committee_ids = {cid for cid in (assignment.from_entity.committee_id, assignment.to_entity.committee_id) if cid}
    if not committee_ids:
        return
    for name, mime, content in files:
        try:
            document = await document_service.create_document(
                db,
                actor=actor,
                title=name,
                description=None,
                category_id=None,
                is_public=False,
                department_ids=[],
                committee_ids=list(committee_ids),
                user_ids=[],
                file_name=name,
                mime_type=mime,
                content=content,
            )
            db.add(DocumentLink(
                document_id=document.document_id,
                linked_entity_type=_DOC_LINK_TYPE,
                linked_entity_id=assignment.assignment_id,
                linked_by=actor.user_id,
            ))
            await db.commit()
        except Exception:
            await db.rollback()


def _db_message(exc: Exception, default: str) -> str:
    """رسالة القاعدة العربية من trigger (check_violation) بدل نص داخلي."""
    cause = getattr(getattr(exc, "orig", None), "__cause__", None)
    text = getattr(cause, "message", None) or str(getattr(exc, "orig", "") or "")
    for marker in ("لا يُسند", "لا يُعمَّم", "الرد", "انتهت مهلة", "التعميم", "الإسناد", "الجهة المُسنِدة"):
        if marker in text:
            return text.split("\n")[0].replace("ERROR:", "").strip()
    return default


async def _decision_briefs(db: AsyncSession, decision_ids: set[uuid.UUID]) -> dict[uuid.UUID, GovDecisionBrief]:
    """ملخصات القرارات باستعلام واحد (أعمدة محددة، بلا علاقات القرار الثقيلة)."""
    if not decision_ids:
        return {}
    rows = await db.execute(
        select(
            Decision.decision_id,
            Decision.title,
            Decision.committee_id,
            Committee.name,
            Decision.classification,
            Decision.start_date,
            Decision.end_date,
            Decision.meeting_id,
            Meeting.title,
            Decision.voting_closed_at,
            Decision.updated_at,
        )
        .join(Committee, Committee.committee_id == Decision.committee_id)
        .outerjoin(Meeting, Meeting.meeting_id == Decision.meeting_id)
        .where(Decision.decision_id.in_(decision_ids))
    )
    return {
        r[0]: GovDecisionBrief(
            decision_id=r[0],
            title=r[1],
            committee_id=r[2],
            committee_name=r[3],
            classification=getattr(r[4], "value", r[4]),
            start_date=r[5],
            end_date=r[6],
            meeting_id=r[7],
            meeting_title=r[8],
            approved_at=r[9] or r[10],
        )
        for r in rows.all()
    }


async def _counts(db: AsyncSession, ids: list[uuid.UUID]) -> tuple[dict, dict]:
    """عدد الردود غير المحذوفة، وعدد مرفقات الإسناد نفسه (بدون مرفقات الردود)."""
    if not ids:
        return {}, {}
    replies = dict(
        (await db.execute(
            select(GovDecisionAssignmentReply.assignment_id, func.count())
            .where(GovDecisionAssignmentReply.assignment_id.in_(ids), GovDecisionAssignmentReply.deleted_at.is_(None))
            .group_by(GovDecisionAssignmentReply.assignment_id)
        )).all()
    )
    files = dict(
        (await db.execute(
            select(GovDecisionAssignmentAttachment.assignment_id, func.count())
            .where(
                GovDecisionAssignmentAttachment.assignment_id.in_(ids),
                GovDecisionAssignmentAttachment.reply_id.is_(None),
            )
            .group_by(GovDecisionAssignmentAttachment.assignment_id)
        )).all()
    )
    return replies, files


# صفة المرسل حسب دوره في لجنة القرار. الاسمان الأساسيان مختصران مثل ما يقولها الناس،
# وأي دور ثاني يظهر باسمه في شاشة الأدوار.
_SENDER_ROLE_LABELS = {"chair": "رئيس اللجنة", "secretary": "أمين السر"}


async def _sender_role(db: AsyncSession, committee_id: uuid.UUID, user_id: uuid.UUID) -> str | None:
    row = (await db.execute(
        select(Role.committee_role_slug, Role.name)
        .join(committee_members, committee_members.c.committee_role_id == Role.role_id)
        .where(committee_members.c.committee_id == committee_id, committee_members.c.user_id == user_id)
    )).first()
    if row is None:
        return None
    return _SENDER_ROLE_LABELS.get(row.committee_role_slug or "", row.name)


def _sender_text(role: str | None, name: str | None) -> str:
    """للإشعار: "أمين السر نورة" أو الاسم بس إذا ما له صفة في اللجنة."""
    if not name:
        return role or ""
    return f"{role} {name}" if role else name


def _out(a: GovDecisionAssignment, scope, briefs, names, secretaries, counts) -> dict:
    replies, files = counts
    return dict(
        assignment_id=a.assignment_id,
        decision=briefs[a.decision_id],
        from_entity=GovEntityBrief.model_validate(a.from_entity),
        to_entity=GovEntityBrief.model_validate(a.to_entity),
        sender=_person(a.created_by, names),
        sender_role=a.sender_role,
        responsible=_person(_responsible_id(a.to_entity, secretaries), names),
        note=a.note,
        status=a.status,
        my_side=decision_access.my_side(scope, a),
        can_respond=decision_access.can_respond(scope, a),
        can_reply=decision_access.can_reply(scope, a),
        replies_count=replies.get(a.assignment_id, 0),
        attachments_count=files.get(a.assignment_id, 0),
        completed_at=a.completed_at,
        created_at=a.created_at,
    )


async def _build(db: AsyncSession, scope, assignments: list[GovDecisionAssignment]) -> list[GovDecisionAssignmentOut]:
    if not assignments:
        return []
    counts = await _counts(db, [a.assignment_id for a in assignments])
    briefs = await _decision_briefs(db, {a.decision_id for a in assignments})
    secretaries = await _secretaries(db, {a.to_entity.committee_id for a in assignments if a.to_entity.committee_id})
    names = await _names(
        db, {a.created_by for a in assignments} | set(secretaries.values()) | {a.to_entity.user_id for a in assignments}
    )
    return [GovDecisionAssignmentOut(**_out(a, scope, briefs, names, secretaries, counts)) for a in assignments]


async def _load_visible(db: AsyncSession, actor: User, assignment_id: uuid.UUID):
    assignment = await db.get(GovDecisionAssignment, assignment_id)
    if assignment is None:
        raise GovDecisionNotFound()
    scope = await decision_access.load_decision_scope(db, actor)
    if not decision_access.can_view(scope, assignment):
        raise GovDecisionNotFound()
    return assignment, scope


def _event(assignment_id: uuid.UUID, event_type: str, actor_id: uuid.UUID, **details) -> GovDecisionAssignmentEvent:
    return GovDecisionAssignmentEvent(assignment_id=assignment_id, event_type=event_type, actor_id=actor_id, details=details)


async def _committee_member_ids(db: AsyncSession, committee_id: uuid.UUID) -> set[uuid.UUID]:
    """أعضاء اللجنة الحاليين النشطين، ومعهم رئيسها (قد لا يكون في committee_members)."""
    ids = await access._active(  # noqa: SLF001
        db,
        select(User.user_id)
        .join(committee_members, committee_members.c.user_id == User.user_id)
        .where(committee_members.c.committee_id == committee_id),
    )
    chair = (await db.execute(select(Committee.chair_user_id).where(Committee.committee_id == committee_id))).scalar()
    if chair:
        ids |= await access._active(db, select(User.user_id).where(User.user_id == chair))  # noqa: SLF001
    return ids


# ------------------------------------------------------------ options


async def assign_options(db: AsyncSession, actor: User) -> list[GovAssignOption]:
    """
    الهدف: اللجان اللي يقدر المستخدم يسند منها، والجهات المسموحة لكل لجنة،
    وهل يقدر يكتب "قرار جديد" (decisions.create + decisions.approve) وهل يقدر يعمّم.
    المخرجات: قائمة فارغة لمن ما يملك gov.decisions.assign في أي لجنة.
    """
    scope = await decision_access.load_decision_scope(db, actor)
    # لجان الحوكمة بس: اللجنة اللي مو جهة مفعّلة ما تطلع في نافذة الإسناد أصلًا (2026-12-15).
    assignable = await decision_access.governance_committee_ids(db, scope.assign_committees)
    if not assignable:
        return []
    committees = list(
        (await db.execute(
            select(Committee).where(Committee.committee_id.in_(assignable), Committee.deleted_at.is_(None))
        )).scalars().all()
    )
    core_access = CommitteeAccess(db, actor)
    options = []
    for committee in committees:
        targets = await allowed_targets(db, committee_id=committee.committee_id, kind="decision")
        can_new = await core_access.has(committee, "decisions.create") and await core_access.has(
            committee, "decisions.approve"
        )
        options.append(
            GovAssignOption(
                committee_id=committee.committee_id,
                committee_name=committee.name,
                targets=[GovEntityBrief.model_validate(t) for t in targets],
                can_create_new=can_new,
                can_share=committee.committee_id in scope.share_committees,
            )
        )
    return sorted(options, key=lambda o: o.committee_name)


async def meeting_decisions(
    db: AsyncSession, actor: User, *, committee_id: uuid.UUID | None = None
) -> list[GovMeetingDecisionsGroup]:
    """
    الهدف: القرارات اللي طلعت من الاجتماعات (DEC-ASG-FR-010)، مجمّعة حسب الاجتماع.
    الرؤية: نفس قائمة القرارات في النواة حرفيًا (decision_service.list_decisions).
    selectable = معتمد. awaiting_approval = خلص تصويته وينتظر الاعتماد.
    """
    decisions = await decision_service.list_decisions(db, actor=actor, with_assignees=False)
    decisions = [d for d in decisions if d.meeting_id is not None]
    if committee_id is not None:
        decisions = [d for d in decisions if d.committee_id == committee_id]
    if not decisions:
        return []
    meetings = {
        m.meeting_id: m
        for m in (await db.execute(
            select(Meeting.meeting_id, Meeting.title, Meeting.scheduled_at, Meeting.committee_id).where(
                Meeting.meeting_id.in_({d.meeting_id for d in decisions}), Meeting.deleted_at.is_(None)
            )
        )).all()
    }
    groups: dict[uuid.UUID, GovMeetingDecisionsGroup] = {}
    for d in decisions:
        meeting = meetings.get(d.meeting_id)
        if meeting is None:
            continue
        group = groups.get(d.meeting_id)
        if group is None:
            group = groups[d.meeting_id] = GovMeetingDecisionsGroup(
                meeting_id=meeting.meeting_id,
                meeting_title=meeting.title,
                scheduled_at=meeting.scheduled_at,
                committee_id=d.committee_id,
                committee_name=d.committee.name,
                decisions=[],
            )
        status = getattr(d.status, "value", d.status)
        group.decisions.append(
            GovMeetingDecisionItem(
                decision_id=d.decision_id,
                title=d.title,
                status=status,
                classification=getattr(d.classification, "value", d.classification),
                awaiting_approval=status == DecisionStatus.voting.value and d.voting_closed_at is not None,
                selectable=status == DecisionStatus.approved.value,
            )
        )
    for group in groups.values():
        group.decisions.sort(key=lambda i: i.title)
    return sorted(groups.values(), key=lambda g: g.scheduled_at, reverse=True)


# ------------------------------------------------------------ create


async def create_assignments(
    db: AsyncSession, *, actor: User, payload: GovDecisionAssignCreate, files: list[UploadedFile]
) -> GovAssignResult:
    """
    الهدف: "إسناد قرار" (DEC-ASG-FR-020..027).
    التأثيرات: (قرار جديد: إنشاء واعتماد بخدمة النواة) + صف لكل (قرار، جهة) غير مكرر + حدث
    + سجل تدقيق + المرفقات (ملف واحد في التخزين يظهر في كل الإسنادات)، ثم إشعار كل جهة.
    الأخطاء: GovDecisionForbidden، ValueError، GovConflictError (كل المختار مسند مسبقًا)،
    وأخطاء خدمة القرارات في النواة (قرار جديد).
    """
    scope = await decision_access.load_decision_scope(db, actor)
    if payload.committee_id not in scope.assign_committees:
        raise GovDecisionForbidden("لا تملك صلاحية إسناد قرارات هذه اللجنة")
    allowed = {t.entity_id: t for t in await allowed_targets(db, committee_id=payload.committee_id, kind="decision")}
    missing = [t for t in payload.to_entity_ids if t not in allowed]
    if missing:
        raise ValueError("لا يوجد مسار إسناد قرارات نشط من هذه اللجنة إلى إحدى الجهات المختارة")
    _check_files(files)
    from_entity = (
        await db.execute(select(GovEntity).where(GovEntity.committee_id == payload.committee_id))
    ).scalar_one()

    if payload.mode == "existing":
        rows = (await db.execute(
            select(Decision.decision_id, Decision.committee_id, Decision.status, Decision.deleted_at).where(
                Decision.decision_id.in_(payload.decision_ids)
            )
        )).all()
        found = {r.decision_id: r for r in rows}
        for decision_id in payload.decision_ids:
            row = found.get(decision_id)
            if row is None or row.deleted_at is not None or row.committee_id != payload.committee_id:
                raise GovDecisionNotFound()
            if not _approved(row.status):
                raise ValueError("لا يُسند إلا القرار المعتمد")
        decision_ids = list(payload.decision_ids)
        new_decision_id = None
    else:
        decision_ids = []
        new_decision_id = None

    # التكرار يُحسب قبل أي كتابة (القاعدة تمنعه أيضًا: uq_gov_dec_asg_once).
    done: set[tuple[uuid.UUID, uuid.UUID]] = set()
    if decision_ids:
        done = {
            (d, t)
            for d, t in (await db.execute(
                select(GovDecisionAssignment.decision_id, GovDecisionAssignment.to_entity_id).where(
                    GovDecisionAssignment.decision_id.in_(decision_ids),
                    GovDecisionAssignment.to_entity_id.in_(payload.to_entity_ids),
                )
            )).all()
        }
        pairs = [(d, t) for d in decision_ids for t in payload.to_entity_ids if (d, t) not in done]
        if not pairs:
            raise GovConflictError("سبق إسناد القرارات المختارة لهذه الجهات")

    stored = await _store_files(f"{STORAGE_PREFIX}/{uuid.uuid4()}", files)
    try:
        if payload.mode == "new":
            new = payload.new_decision
            decision = await decision_service.create_decision(
                db,
                actor=actor,
                committee_id=payload.committee_id,
                title=new.title,
                classification=DecisionClassification.final,
                start_date=new.start_date,
                end_date=new.end_date,
            )
            decision = await decision_service.approve_decision(db, actor=actor, decision_id=decision.decision_id)
            run_detached(notification_service.notify_decision_approved(decision, actor_user_id=actor.user_id))
            new_decision_id = decision.decision_id
            decision_ids = [decision.decision_id]
            pairs = [(decision.decision_id, t) for t in payload.to_entity_ids]

        sender_role = await _sender_role(db, payload.committee_id, actor.user_id)
        created: list[GovDecisionAssignment] = []
        for decision_id, to_entity_id in pairs:
            assignment = GovDecisionAssignment(
                decision_id=decision_id,
                from_entity_id=from_entity.entity_id,
                to_entity_id=to_entity_id,
                note=payload.note,
                created_by=actor.user_id,
                sender_role=sender_role,
            )
            db.add(assignment)
            created.append(assignment)
        await db.flush()
        for assignment in created:
            db.add(_event(assignment.assignment_id, "created", actor.user_id))
            for name, mime, size, path in stored:
                db.add(GovDecisionAssignmentAttachment(
                    assignment_id=assignment.assignment_id, file_name=name, mime_type=mime,
                    size_bytes=size, storage_path=path, uploaded_by=actor.user_id,
                ))
            await audit_service.log_action(
                db,
                actor_user_id=actor.user_id,
                action_type="create",
                target_type="gov_decision_assignment",
                target_id=assignment.assignment_id,
                metadata={"decision_id": str(assignment.decision_id), "to_entity_id": str(assignment.to_entity_id)},
            )
        await db.commit()
    except IntegrityError as exc:
        await db.rollback()
        await _delete_stored(stored)
        if "uq_gov_dec_asg_once" in str(exc):
            raise GovConflictError("سبق إسناد هذا القرار لهذه الجهة") from exc
        raise ValueError(_db_message(exc, "تعذّر حفظ الإسناد")) from exc
    except Exception:
        await db.rollback()
        await _delete_stored(stored)
        raise

    ids = [a.assignment_id for a in created]
    loaded = list(
        (await db.execute(
            select(GovDecisionAssignment)
            .where(GovDecisionAssignment.assignment_id.in_(ids))
            .order_by(GovDecisionAssignment.created_at)
            .execution_options(populate_existing=True)
        )).unique().scalars().all()
    )
    if files:
        for assignment in loaded:
            await _mirror_attachments_to_documents(db, actor=actor, assignment=assignment, files=files)

    briefs = await _decision_briefs(db, set(decision_ids))
    for assignment in loaded:
        recipients = await access.entity_viewers(db, assignment.to_entity)
        brief = briefs[assignment.decision_id]
        run_detached(
            notify_decision_assignment_event(
                recipients,
                assignment_id=assignment.assignment_id,
                event_type="gov_decision_assigned",
                title=f"قرار مسند من {assignment.from_entity.name_ar}: {brief.title}",
                body=f"أرسله {_sender_text(assignment.sender_role, actor.full_name)} — إلى {assignment.to_entity.name_ar}.",
                actor_user_id=actor.user_id,
            )
        )
    return GovAssignResult(
        created=await _build(db, scope, loaded),
        skipped=len(done),
        new_decision_id=new_decision_id,
    )


# ------------------------------------------------------------ read


async def list_assignments(db: AsyncSession, *, actor: User, side: str | None = None) -> list[GovDecisionAssignmentOut]:
    """الإسنادات المرئية للمستخدم. side: incoming / outgoing / None. شرط SQL واحد للرؤية."""
    scope = await decision_access.load_decision_scope(db, actor)
    entities = list((await db.execute(select(GovEntity))).scalars().all())
    stmt = (
        select(GovDecisionAssignment)
        .where(decision_access.visible_clause(scope, entities))
        .order_by(GovDecisionAssignment.created_at.desc())
        .limit(500)
    )
    assignments = list((await db.execute(stmt)).unique().scalars().all())
    if side in ("incoming", "outgoing"):
        assignments = [a for a in assignments if decision_access.my_side(scope, a) == side]
    return await _build(db, scope, assignments)


async def list_my_shares(db: AsyncSession, *, actor: User) -> list[GovShareOut]:
    """القرارات المعمّمة لي (تظهر في "الوارد" بوسم للاطلاع). المحذوف من القرارات ما يظهر."""
    shares = list(
        (await db.execute(
            select(GovDecisionShare)
            .join(Decision, Decision.decision_id == GovDecisionShare.decision_id)
            .where(GovDecisionShare.user_id == actor.user_id, Decision.deleted_at.is_(None))
            .order_by(GovDecisionShare.created_at.desc())
            .limit(500)
        )).scalars().all()
    )
    if not shares:
        return []
    briefs = await _decision_briefs(db, {s.decision_id for s in shares})
    names = await _names(db, {s.shared_by for s in shares})
    return [
        GovShareOut(
            share_id=s.share_id, decision=briefs[s.decision_id], shared_by=_person(s.shared_by, names), created_at=s.created_at
        )
        for s in shares
    ]


def _attachment_out(a: GovDecisionAssignmentAttachment, names) -> GovAttachmentOut:
    return GovAttachmentOut(
        attachment_id=a.attachment_id,
        file_name=a.file_name,
        mime_type=a.mime_type,
        size_bytes=a.size_bytes,
        uploaded_by_name=names.get(a.uploaded_by),
        created_at=a.created_at,
    )


def _editable_until(reply: GovDecisionAssignmentReply) -> datetime:
    return reply.created_at + timedelta(minutes=REPLY_EDIT_WINDOW_MINUTES)


async def get_detail(db: AsyncSession, *, actor: User, assignment_id: uuid.UUID) -> GovDecisionAssignmentDetailOut:
    """تفاصيل الإسناد: القرار ومرفقاته، ومرفقات الإسناد، والمحادثة، والمسار. 404 لغير المرئي."""
    assignment, scope = await _load_visible(db, actor, assignment_id)
    replies = list(
        (await db.execute(
            select(GovDecisionAssignmentReply)
            .where(GovDecisionAssignmentReply.assignment_id == assignment_id)
            .order_by(GovDecisionAssignmentReply.created_at)
        )).scalars().all()
    )
    attachments = list(
        (await db.execute(
            select(GovDecisionAssignmentAttachment)
            .where(GovDecisionAssignmentAttachment.assignment_id == assignment_id)
            .order_by(GovDecisionAssignmentAttachment.created_at)
        )).scalars().all()
    )
    events = list(
        (await db.execute(
            select(GovDecisionAssignmentEvent)
            .where(GovDecisionAssignmentEvent.assignment_id == assignment_id)
            .order_by(GovDecisionAssignmentEvent.created_at)
        )).scalars().all()
    )
    documents = (await db.execute(
        select(Document.document_id, Document.file_name, Document.mime_type, Document.file_size_bytes)
        .join(DocumentLink, DocumentLink.document_id == Document.document_id)
        .where(
            DocumentLink.linked_entity_type == _DECISION_LINK_TYPE,
            DocumentLink.linked_entity_id == assignment.decision_id,
            Document.deleted_at.is_(None),
        )
        .order_by(DocumentLink.linked_at)
    )).all()
    secretaries = await _secretaries(db, {assignment.to_entity.committee_id} - {None})
    names = await _names(
        db,
        {assignment.created_by, assignment.to_entity.user_id, *secretaries.values()}
        | {r.author_id for r in replies}
        | {a.uploaded_by for a in attachments}
        | {e.actor_id for e in events},
    )
    sender_side = await decision_access.sender_side_users(db, assignment)
    briefs = await _decision_briefs(db, {assignment.decision_id})
    live_replies = [r for r in replies if r.deleted_at is None]
    base = _out(
        assignment, scope, briefs, names, secretaries,
        ({assignment.assignment_id: len(live_replies)}, {assignment.assignment_id: sum(1 for a in attachments if a.reply_id is None)}),
    )
    now = datetime.now(UTC)
    by_reply: dict[uuid.UUID, list[GovAttachmentOut]] = {}
    for a in attachments:
        if a.reply_id is not None:
            by_reply.setdefault(a.reply_id, []).append(_attachment_out(a, names))
    reply_out = []
    for r in replies:
        deleted = r.deleted_at is not None
        until = _editable_until(r)
        mine = r.author_id == actor.user_id
        reply_out.append(
            GovReplyOut(
                reply_id=r.reply_id,
                body=None if deleted else r.body,
                author=_person(r.author_id, names),
                author_side="outgoing" if r.author_id in sender_side else "incoming",
                attachments=[] if deleted else by_reply.get(r.reply_id, []),
                is_edited=r.edited_at is not None,
                is_deleted=deleted,
                can_edit=mine and not deleted and now < until,
                editable_until=until if mine and not deleted and now < until else None,
                created_at=r.created_at,
            )
        )
    # المسار للعرض: النص القديم في reply_edited للتدقيق فقط، ما يرجع للواجهة.
    event_out = [
        GovEventOut(
            event_type=e.event_type,
            actor_name=names.get(e.actor_id),
            details={k: v for k, v in (e.details or {}).items() if k != "old_body"},
            created_at=e.created_at,
        )
        for e in events
    ]
    return GovDecisionAssignmentDetailOut(
        **base,
        attachments=[_attachment_out(a, names) for a in attachments if a.reply_id is None],
        decision_documents=[
            GovDecisionDocumentOut(document_id=d[0], file_name=d[1], mime_type=d[2], size_bytes=d[3] or 0)
            for d in documents
        ],
        replies=reply_out,
        events=event_out,
    )


# ------------------------------------------------------------ act


async def update_status(db: AsyncSession, *, actor: User, assignment_id: uuid.UUID, status: str) -> GovDecisionAssignmentDetailOut:
    """تغيير الحالة — المسؤول في الجهة المستلمة فقط. يُشعر طرف المُسنِد."""
    assignment, scope = await _load_visible(db, actor, assignment_id)
    if not decision_access.can_respond(scope, assignment):
        raise GovDecisionForbidden("تغيير الحالة متاح للمسؤول في الجهة المستلمة فقط")
    if assignment.status == status:
        return await get_detail(db, actor=actor, assignment_id=assignment_id)
    old = assignment.status
    assignment.status = status
    assignment.completed_at = datetime.now(UTC) if status == "completed" else None
    db.add(_event(assignment.assignment_id, "status_changed", actor.user_id, old=old, new=status))
    await audit_service.log_action(
        db, actor_user_id=actor.user_id, action_type="update",
        target_type="gov_decision_assignment", target_id=assignment.assignment_id, metadata={"old": old, "new": status},
    )
    await db.commit()
    recipients = await decision_access.sender_side_users(db, assignment)
    briefs = await _decision_briefs(db, {assignment.decision_id})
    run_detached(
        notify_decision_assignment_event(
            recipients,
            assignment_id=assignment.assignment_id,
            event_type="gov_decision_status",
            title=f"تحديث حالة قرار مسند: {briefs[assignment.decision_id].title}",
            body=f"{assignment.to_entity.name_ar}: {STATUS_LABELS_AR.get(status, status)}",
            actor_user_id=actor.user_id,
        )
    )
    return await get_detail(db, actor=actor, assignment_id=assignment_id)


async def add_reply(
    db: AsyncSession, *, actor: User, assignment_id: uuid.UUID, body: str | None, files: list[UploadedFile]
) -> GovDecisionAssignmentDetailOut:
    """
    رد في المحادثة (الطرفان) مع مرفقات اختيارية. لازم نص أو مرفق.
    الإشعار للطرف الآخر. التخزين: governance/decisions/<الإسناد>/replies/...
    """
    assignment, scope = await _load_visible(db, actor, assignment_id)
    if not decision_access.can_reply(scope, assignment):
        raise GovDecisionForbidden("الرد متاح للمسؤول في الجهة المستلمة أو للجهة المُسنِدة فقط")
    body = (body or "").strip() or None
    if body is not None and len(body) > REPLY_MAX:
        raise ValueError(f"الرد أطول من {REPLY_MAX} حرف")
    if body is None and not files:
        raise ValueError("يُرجى كتابة رد أو إرفاق ملف")
    _check_files(files)
    stored = await _store_files(f"{STORAGE_PREFIX}/{assignment.assignment_id}/replies", files)
    try:
        reply = GovDecisionAssignmentReply(assignment_id=assignment.assignment_id, body=body, author_id=actor.user_id)
        db.add(reply)
        await db.flush()
        db.add(_event(assignment.assignment_id, "replied", actor.user_id, reply_id=str(reply.reply_id)))
        for name, mime, size, path in stored:
            db.add(GovDecisionAssignmentAttachment(
                assignment_id=assignment.assignment_id, reply_id=reply.reply_id, file_name=name,
                mime_type=mime, size_bytes=size, storage_path=path, uploaded_by=actor.user_id,
            ))
            db.add(_event(assignment.assignment_id, "attachment_added", actor.user_id, file_name=name))
        await db.commit()
    except IntegrityError as exc:
        await db.rollback()
        await _delete_stored(stored)
        raise ValueError(_db_message(exc, "تعذّر حفظ الرد")) from exc
    except Exception:
        await db.rollback()
        await _delete_stored(stored)
        raise
    if files:
        await _mirror_attachments_to_documents(db, actor=actor, assignment=assignment, files=files)

    sender_side = await decision_access.sender_side_users(db, assignment)
    from_sender = actor.user_id in sender_side
    recipients = await decision_access.responders(db, assignment.to_entity) if from_sender else sender_side
    briefs = await _decision_briefs(db, {assignment.decision_id})
    run_detached(
        notify_decision_assignment_event(
            recipients,
            assignment_id=assignment.assignment_id,
            event_type="gov_decision_replied",
            title=f"رد جديد على قرار مسند: {briefs[assignment.decision_id].title}",
            body=f"من {(assignment.from_entity if from_sender else assignment.to_entity).name_ar}",
            actor_user_id=actor.user_id,
        )
    )
    return await get_detail(db, actor=actor, assignment_id=assignment_id)


async def add_attachment(
    db: AsyncSession, *, actor: User, assignment_id: uuid.UUID, file_name: str, mime_type: str, content: bytes
) -> GovDecisionAssignmentDetailOut:
    """
    رفع مرفق مباشر للإسناد بلا رد (طلب لجين 2026-12-08 — بلاغ خطأ: المحادثة
    كانت توفّر مرفقات داخل رد فقط، بلا طريقة لإرفاق ملف وحده دون كتابة رد —
    فجوة لم تكن موجودة أصلًا بمهام الجهات بعد إصلاحها هناك). نفس can_reply
    بالضبط: الطرفان (المُسنِد والمسؤول بالجهة المستلمة)، لا الجهة المستلمة
    فقط. يُخزَّن reply_id=NULL فيظهر ضمن بطاقة "المرفقات" لا المحادثة،
    تمامًا كمرفق وقت إنشاء الإسناد (create_assignments).
    """
    assignment, scope = await _load_visible(db, actor, assignment_id)
    if not decision_access.can_reply(scope, assignment):
        raise GovDecisionForbidden("رفع المرفقات متاح لطرفي الإسناد (المُسنِد والمسؤول بالجهة المستلمة) فقط")
    file = (file_name, mime_type, content)
    _check_files([file])
    stored = await _store_files(f"{STORAGE_PREFIX}/{assignment.assignment_id}/attachments", [file])
    (name, mime, size, path), = stored
    try:
        db.add(GovDecisionAssignmentAttachment(
            assignment_id=assignment.assignment_id, reply_id=None, file_name=name,
            mime_type=mime, size_bytes=size, storage_path=path, uploaded_by=actor.user_id,
        ))
        db.add(_event(assignment.assignment_id, "attachment_added", actor.user_id, file_name=name))
        await db.commit()
    except Exception:
        await db.rollback()
        await _delete_stored(stored)
        raise
    await _mirror_attachments_to_documents(db, actor=actor, assignment=assignment, files=[file])

    sender_side = await decision_access.sender_side_users(db, assignment)
    from_sender = actor.user_id in sender_side
    recipients = await decision_access.responders(db, assignment.to_entity) if from_sender else sender_side
    briefs = await _decision_briefs(db, {assignment.decision_id})
    run_detached(
        notify_decision_assignment_event(
            recipients,
            assignment_id=assignment.assignment_id,
            event_type="gov_decision_attachment",
            title=f"مرفق جديد على قرار مسند: {briefs[assignment.decision_id].title}",
            body=f"من {(assignment.from_entity if from_sender else assignment.to_entity).name_ar}",
            actor_user_id=actor.user_id,
        )
    )
    return await get_detail(db, actor=actor, assignment_id=assignment_id)


async def _own_reply(db: AsyncSession, actor: User, assignment_id: uuid.UUID, reply_id: uuid.UUID):
    """الرد لازم يكون من نفس الإسناد المرئي، ومن كتابة المستخدم، وغير محذوف، وضمن المهلة."""
    assignment, scope = await _load_visible(db, actor, assignment_id)
    reply = await db.get(GovDecisionAssignmentReply, reply_id)
    if reply is None or reply.assignment_id != assignment.assignment_id:
        raise GovDecisionNotFound()
    if reply.author_id != actor.user_id:
        raise GovDecisionForbidden("تعديل الرد وحذفه لصاحبه فقط")
    if reply.deleted_at is not None:
        raise ValueError("الرد محذوف")
    if datetime.now(UTC) >= _editable_until(reply):
        raise ValueError(f"انتهت مهلة تعديل الرد أو حذفه ({REPLY_EDIT_WINDOW_MINUTES} دقائق)")
    return assignment, reply


async def edit_reply(
    db: AsyncSession, *, actor: User, assignment_id: uuid.UUID, reply_id: uuid.UUID, body: str | None
) -> GovDecisionAssignmentDetailOut:
    """تعديل نص الرد خلال 10 دقائق (صاحبه فقط). النص القديم يُحفظ في المسار للتدقيق."""
    assignment, reply = await _own_reply(db, actor, assignment_id, reply_id)
    if body == reply.body:
        return await get_detail(db, actor=actor, assignment_id=assignment_id)
    old_body = reply.body
    reply.body = body
    db.add(_event(assignment.assignment_id, "reply_edited", actor.user_id, reply_id=str(reply.reply_id), old_body=old_body))
    try:
        await db.commit()
    except IntegrityError as exc:
        await db.rollback()
        raise ValueError(_db_message(exc, "تعذّر تعديل الرد")) from exc
    return await get_detail(db, actor=actor, assignment_id=assignment_id)


async def delete_reply(
    db: AsyncSession, *, actor: User, assignment_id: uuid.UUID, reply_id: uuid.UUID
) -> GovDecisionAssignmentDetailOut:
    """حذف الرد خلال 10 دقائق (صاحبه فقط) — حذف ناعم: يختفي نصه ومرفقاته من المنصة."""
    assignment, reply = await _own_reply(db, actor, assignment_id, reply_id)
    reply.deleted_at = datetime.now(UTC)
    db.add(_event(assignment.assignment_id, "reply_deleted", actor.user_id, reply_id=str(reply.reply_id)))
    try:
        await db.commit()
    except IntegrityError as exc:
        await db.rollback()
        raise ValueError(_db_message(exc, "تعذّر حذف الرد")) from exc
    return await get_detail(db, actor=actor, assignment_id=assignment_id)


async def download_attachment(
    db: AsyncSession, *, actor: User, assignment_id: uuid.UUID, attachment_id: uuid.UUID
) -> tuple[GovDecisionAssignmentAttachment, bytes]:
    """تنزيل مرفق — لكل من يرى الإسناد. مرفقات الرد المحذوف ما تنزل."""
    assignment, _ = await _load_visible(db, actor, assignment_id)
    attachment = await db.get(GovDecisionAssignmentAttachment, attachment_id)
    if attachment is None or attachment.assignment_id != assignment.assignment_id:
        raise GovDecisionNotFound()
    if attachment.reply_id is not None:
        reply = await db.get(GovDecisionAssignmentReply, attachment.reply_id)
        if reply is None or reply.deleted_at is not None:
            raise GovDecisionNotFound()
    return attachment, await storage_client.download_object(attachment.storage_path)


async def download_decision_document(
    db: AsyncSession, *, actor: User, assignment_id: uuid.UUID, document_id: uuid.UUID
) -> tuple[Document, bytes]:
    """تنزيل مرفق القرار نفسه (من النواة) لمن يرى الإسناد — حتى لو مو عضو في لجنة القرار."""
    assignment, _ = await _load_visible(db, actor, assignment_id)
    row = (await db.execute(
        select(Document)
        .join(DocumentLink, DocumentLink.document_id == Document.document_id)
        .where(
            DocumentLink.linked_entity_type == _DECISION_LINK_TYPE,
            DocumentLink.linked_entity_id == assignment.decision_id,
            Document.document_id == document_id,
            Document.deleted_at.is_(None),
        )
    )).scalars().first()
    if row is None:
        raise GovDecisionNotFound()
    return row, await storage_client.download_object(row.storage_path)


# ------------------------------------------------------------ decision page


async def decision_panel(db: AsyncSession, *, actor: User, decision_id: uuid.UUID) -> GovDecisionPanel:
    """
    الهدف: بيانات زري "إسناد قرار" و"تعميم قرار" داخل صفحة القرار (DEC-ASG-FR-012/027/034).
    المخرجات: فارغة لمن ما يملك الإسناد ولا التعميم في لجنة القرار (ولا أسند بنفسه).
    """
    empty = GovDecisionPanel(can_assign=False, can_share=False, targets=[], members=[], assignments=[], shared_with=[])
    row = (await db.execute(
        select(Decision.committee_id, Decision.status, Decision.deleted_at, Decision.title).where(
            Decision.decision_id == decision_id
        )
    )).one_or_none()
    if row is None or row.deleted_at is not None:
        return empty
    scope = await decision_access.load_decision_scope(db, actor)
    assign_holder = row.committee_id in scope.assign_committees
    share_holder = row.committee_id in scope.share_committees
    all_assignments = list(
        (await db.execute(
            select(GovDecisionAssignment)
            .where(GovDecisionAssignment.decision_id == decision_id)
            .order_by(GovDecisionAssignment.created_at)
        )).unique().scalars().all()
    )
    mine = all_assignments if assign_holder else [a for a in all_assignments if a.created_by == actor.user_id]
    if not (assign_holder or share_holder or mine):
        return empty
    approved = _approved(row.status)

    targets = []
    if assign_holder and approved:
        done = {a.to_entity_id for a in all_assignments}
        targets = [
            GovEntityBrief.model_validate(t)
            for t in await allowed_targets(db, committee_id=row.committee_id, kind="decision")
            if t.entity_id not in done
        ]

    members: list[GovMemberOption] = []
    shared_with: list[GovMemberOption] = []
    if share_holder:
        shared_ids = set(
            (await db.execute(select(GovDecisionShare.user_id).where(GovDecisionShare.decision_id == decision_id))).scalars().all()
        )
        member_ids = await _committee_member_ids(db, row.committee_id)
        names = await _names(db, member_ids | shared_ids)
        if approved:
            members = sorted(
                (
                    GovMemberOption(user_id=uid, full_name=names.get(uid, ""), already_shared=uid in shared_ids)
                    for uid in member_ids - {actor.user_id}
                ),
                key=lambda m: m.full_name,
            )
        shared_with = sorted(
            (GovMemberOption(user_id=uid, full_name=names.get(uid, ""), already_shared=True) for uid in shared_ids),
            key=lambda m: m.full_name,
        )

    return GovDecisionPanel(
        decision_id=decision_id,
        decision_title=row.title,
        committee_id=row.committee_id,
        can_assign=bool(targets),
        can_share=share_holder and approved and any(not m.already_shared for m in members),
        targets=targets,
        members=members,
        assignments=await _build(db, scope, mine),
        shared_with=shared_with,
    )


async def share_decision(db: AsyncSession, *, actor: User, payload: GovDecisionShareCreate) -> GovShareResult:
    """
    الهدف: "تعميم قرار" على عضو أو أكثر من لجنة القرار، أو على كل الأعضاء الحاليين.
    التأثيرات: صف لكل عضو جديد + سجل تدقيق، ثم إشعار المعمَّم لهم. المكرر يُتخطى.
    """
    row = (await db.execute(
        select(Decision.committee_id, Decision.status, Decision.deleted_at, Decision.title).where(
            Decision.decision_id == payload.decision_id
        )
    )).one_or_none()
    if row is None or row.deleted_at is not None:
        raise GovDecisionNotFound()
    scope = await decision_access.load_decision_scope(db, actor)
    if row.committee_id not in scope.share_committees:
        raise GovDecisionForbidden("لا تملك صلاحية تعميم قرارات هذه اللجنة")
    if not _approved(row.status):
        raise ValueError("لا يُعمَّم إلا القرار المعتمد")
    members = await _committee_member_ids(db, row.committee_id) - {actor.user_id}
    if payload.all_members:
        wanted = members
    else:
        wanted = set(payload.user_ids) - {actor.user_id}
        if not wanted <= members:
            raise ValueError("التعميم لأعضاء لجنة القرار فقط")
    already = set(
        (await db.execute(
            select(GovDecisionShare.user_id).where(GovDecisionShare.decision_id == payload.decision_id)
        )).scalars().all()
    )
    new_ids = wanted - already
    if not new_ids:
        raise GovConflictError("سبق تعميم القرار على الأعضاء المختارين")
    for uid in new_ids:
        db.add(GovDecisionShare(decision_id=payload.decision_id, user_id=uid, shared_by=actor.user_id))
    await audit_service.log_action(
        db,
        actor_user_id=actor.user_id,
        action_type="create",
        target_type="gov_decision_share",
        target_id=payload.decision_id,
        metadata={"user_ids": sorted(str(u) for u in new_ids), "all_members": payload.all_members},
    )
    try:
        await db.commit()
    except IntegrityError as exc:
        await db.rollback()
        if "uq_gov_decision_shares_once" in str(exc):
            raise GovConflictError("سبق تعميم القرار على بعض الأعضاء المختارين") from exc
        raise ValueError(_db_message(exc, "تعذّر حفظ التعميم")) from exc
    committee_name = (await db.execute(select(Committee.name).where(Committee.committee_id == row.committee_id))).scalar()
    run_detached(
        notify_decision_share(
            new_ids,
            decision_id=payload.decision_id,
            title=f"تعميم قرار: {row.title}",
            body=f"للاطلاع — من {committee_name}.",
            actor_user_id=actor.user_id,
        )
    )
    return GovShareResult(shared=len(new_ids), skipped=len(wanted & already))


# ------------------------------------------------------------ profile flags


async def profile_flags(db: AsyncSession, user: User) -> dict[str, bool]:
    """
    أعلام /users/me (نقطة التوسعة users.profile.flags):
    - decision_dates_optional: فورم القرار يخلي التاريخ اختياري (مع الوحدة).
    - decisions_secretary_can_issue: زر "قرار جديد" يظهر لأمين السر أيضًا (الصلاحية نفسها
      تُفحص في الخادم — g0004 يمنحها لدور الأمين).
    - decisions_inbox / tasks_inbox: يظهر له رابط "القرارات" / "المهام" حتى بدون صلاحية
      عرضها، إذا كان جهة مستلمة (هو نفسه، أو إدارته، أو لجنته) ولها مسار نشط يسمح بالقرارات /
      المهام — حتى قبل ما يوصله شيء (طلب صاحبة المشروع 2026-12-08، مثل الرئيس التنفيذي) —
      أو وصله فعلًا قرار مسند أو معمّم / مهمة جهة. الخادم يفحص كل عنصر لحاله.
    - governance_member: هو أو لجنته أو إدارته جهة مفعّلة ⇐ يشوف ميزات الوحدة في صفحة القرارات
      (تبويب "قرارات الاجتماعات"). غيره يشوف القرارات العادية بس (2026-12-15).
    الأسماء عامة (بلا اسم الوحدة) لأن واجهة النواة تقرأها.
    """
    deps = user.member_department_ids()
    entity_match = [
        GovEntity.user_id == user.user_id,
        GovEntity.committee_id.in_(
            select(committee_members.c.committee_id).where(committee_members.c.user_id == user.user_id)
        ),
    ]
    if deps:
        entity_match.append(GovEntity.department_id.in_(deps))
    mine = or_(*entity_match)

    def route_to_me(kind_allowed):
        return exists(
            select(GovRoutingRule.rule_id)
            .join(GovEntity, GovEntity.entity_id == GovRoutingRule.to_entity_id)
            .where(GovRoutingRule.is_active.is_(True), kind_allowed.is_(True), GovEntity.is_active.is_(True), mine)
        )

    def incoming(model):
        return exists(select(model.to_entity_id).join(GovEntity, GovEntity.entity_id == model.to_entity_id).where(mine))

    shared = exists(select(GovDecisionShare.share_id).where(GovDecisionShare.user_id == user.user_id))
    row = (await db.execute(select(
        or_(route_to_me(GovRoutingRule.allow_decision), incoming(GovDecisionAssignment), shared),
        or_(route_to_me(GovRoutingRule.allow_task), incoming(GovEntityTask)),
    ))).one()
    in_governance = (await db.execute(select(exists(
        select(GovEntity.entity_id).where(GovEntity.is_active.is_(True), mine)
    )))).scalar()
    return {
        "decision_dates_optional": True,
        "decisions_secretary_can_issue": True,
        "decisions_inbox": bool(row[0]),
        "tasks_inbox": bool(row[1]),
        # داخل هيكل الحوكمة (هو، أو لجنته، أو إدارته جهة مفعّلة) ⇐ تبويب "قرارات الاجتماعات".
        "governance_member": bool(in_governance),
    }


def decision_dates_optional() -> bool:
    """نقطة التوسعة decisions.dates_optional — التاريخ اختياري ما دامت الوحدة مفعلة."""
    return True
