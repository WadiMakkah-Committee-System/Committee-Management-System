"""
الهدف:
منطق العمل لإحالة القرارات المعتمدة إلى الجهات — المرحلة 3.

المسؤولية:
- decision_panel: داخل صفحة القرار — هل أقدر أحيل؟ إلى أين؟ ووش أُحيل سابقًا.
- create_referral: إحالة القرار المعتمد لجهة عبر مسار نشط يسمح بالقرارات.
- list_referrals / get_referral: الإحالات المرئية (واردة لجهتي / صادرة من لجنتي).
- add_attachment / download_attachment: مرفق اختياري من طرف المُحيل.

قواعد العمل:
1) القرار يجب أن يكون معتمدًا (approved) وغير محذوف. القرار نفسه لا يُعدَّل أبدًا.
2) المُحيل عضو في لجنة القرار ويملك gov.decisions.refer فيها (أمين السر افتراضيًا).
3) لا إحالة إلا عبر مسار نشط allow_decision إلى جهة نشطة (لا إحالة للأعلى).
4) نفس القرار لا يُحال لنفس الجهة مرتين (409).
5) الجهة المستلمة: للاطلاع فقط — لا تعديل ولا تصويت ولا رد.
6) الإحالة غير المرئية = 404 (منع IDOR وكشف الوجود).

الأداء: القوائم = شرط SQL واحد + استعلام واحد لملخصات القرارات + واحد للأسماء + واحد لعدّ المرفقات.
"""

import uuid

from sqlalchemy import Row, func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import storage_client
from app.core.background import run_detached
from app.models.committee import Committee
from app.models.decision import Decision, DecisionStatus
from app.models.user import User
from app.modules.governance import access
from app.modules.governance.files import check_upload
from app.modules.governance.models import GovDecisionReferral, GovEntity, GovReferralAttachment
from app.modules.governance.notify import notify_referral_event
from app.modules.governance.referral_schemas import (
    GovDecisionBrief,
    GovDecisionReferralPanel,
    GovReferralAttachmentOut,
    GovReferralCreate,
    GovReferralDetailOut,
    GovReferralOut,
)
from app.modules.governance.schemas import GovEntityBrief
from app.modules.governance.services import GovConflictError, allowed_targets
from app.modules.governance.task_schemas import GovPersonBrief
from app.services import audit_service


class GovReferralNotFound(Exception):
    """الإحالة أو القرار غير موجود أو غير مرئي (404)."""


class GovReferralForbidden(Exception):
    """المستخدم يرى لكنه لا يملك هذا الإجراء (403)."""


# ------------------------------------------------------------ helpers


async def _names(db: AsyncSession, ids: set[uuid.UUID]) -> dict[uuid.UUID, str]:
    ids = {i for i in ids if i}
    if not ids:
        return {}
    rows = await db.execute(
        select(User.user_id, User.first_name, User.middle_name, User.last_name).where(User.user_id.in_(ids))
    )
    return {uid: " ".join(p for p in (f, m, l) if p) for uid, f, m, l in rows.all()}


async def _decision_briefs(db: AsyncSession, decision_ids: set[uuid.UUID]) -> dict[uuid.UUID, GovDecisionBrief]:
    """ملخصات القرارات باستعلام واحد (أعمدة محددة فقط، بلا تحميل علاقات القرار الثقيلة)."""
    if not decision_ids:
        return {}
    rows = await db.execute(
        select(
            Decision.decision_id,
            Decision.title,
            Decision.classification,
            Decision.start_date,
            Decision.end_date,
            Decision.voting_closed_at,
            Decision.updated_at,
            Committee.name,
        )
        .join(Committee, Committee.committee_id == Decision.committee_id)
        .where(Decision.decision_id.in_(decision_ids))
    )
    return {
        did: GovDecisionBrief(
            decision_id=did,
            title=title,
            committee_name=cname,
            classification=getattr(cls, "value", cls),
            start_date=start,
            end_date=end,
            approved_at=closed or updated,
        )
        for did, title, cls, start, end, closed, updated, cname in rows.all()
    }


def _side(scope: access.UserScope, referral: GovDecisionReferral) -> str:
    if access.is_recipient_viewer(scope, referral.to_entity, referral.created_at):
        return "incoming"
    return "outgoing"


def _out(referral, scope, briefs, names, counts) -> dict:
    return dict(
        referral_id=referral.referral_id,
        decision=briefs[referral.decision_id],
        from_entity=GovEntityBrief.model_validate(referral.from_entity),
        to_entity=GovEntityBrief.model_validate(referral.to_entity),
        referrer=GovPersonBrief(user_id=referral.created_by, full_name=names[referral.created_by])
        if referral.created_by in names
        else None,
        note=referral.note,
        my_side=_side(scope, referral),
        can_attach=access.is_referral_sender_side(scope, referral),
        attachments_count=counts.get(referral.referral_id, 0),
        created_at=referral.created_at,
    )


async def _build(db: AsyncSession, scope, referrals: list[GovDecisionReferral]) -> list[GovReferralOut]:
    if not referrals:
        return []
    ids = [r.referral_id for r in referrals]
    counts = dict(
        (await db.execute(
            select(GovReferralAttachment.referral_id, func.count())
            .where(GovReferralAttachment.referral_id.in_(ids))
            .group_by(GovReferralAttachment.referral_id)
        )).all()
    )
    briefs = await _decision_briefs(db, {r.decision_id for r in referrals})
    names = await _names(db, {r.created_by for r in referrals})
    return [GovReferralOut(**_out(r, scope, briefs, names, counts)) for r in referrals]


async def _approved_decision(db: AsyncSession, decision_id: uuid.UUID) -> Row | None:
    """أعمدة القرار اللازمة فقط (بلا علاقاته الثقيلة). None إذا لم يوجد."""
    row = await db.execute(
        select(Decision.decision_id, Decision.committee_id, Decision.status, Decision.title, Decision.deleted_at).where(
            Decision.decision_id == decision_id
        )
    )
    return row.one_or_none()


async def _load_visible(db: AsyncSession, actor: User, referral_id: uuid.UUID):
    referral = await db.get(GovDecisionReferral, referral_id)
    if referral is None:
        raise GovReferralNotFound()
    scope = await access.load_scope(db, actor)
    if not access.can_view_referral(scope, referral):
        raise GovReferralNotFound()
    return referral, scope


# ------------------------------------------------------------ decision page


async def decision_panel(db: AsyncSession, *, actor: User, decision_id: uuid.UUID) -> GovDecisionReferralPanel:
    """
    الهدف: بيانات زر "إحالة لجهة" داخل صفحة القرار.
    المخرجات: can_refer + الجهات المتبقية (غير المُحال لها) + الإحالات السابقة
    (لمن يملك الإحالة في لجنة القرار أو أحال بنفسه فقط). فارغة لغيرهم.
    """
    decision = await _approved_decision(db, decision_id)
    empty = GovDecisionReferralPanel(can_refer=False, targets=[], referrals=[])
    if decision is None or decision.deleted_at is not None:
        return empty
    scope = await access.load_scope(db, actor)
    holder = decision.committee_id in scope.refer_committees
    all_referrals = list(
        (await db.execute(
            select(GovDecisionReferral)
            .where(GovDecisionReferral.decision_id == decision_id)
            .order_by(GovDecisionReferral.created_at)
        )).unique().scalars().all()
    )
    referrals = all_referrals if holder else [r for r in all_referrals if r.created_by == actor.user_id]

    approved = decision.status in (DecisionStatus.approved, DecisionStatus.approved.value)
    targets = []
    if holder and approved:
        done = {r.to_entity_id for r in all_referrals}
        allowed = await allowed_targets(db, committee_id=decision.committee_id, kind="decision")
        targets = [t for t in allowed if t.entity_id not in done]
    return GovDecisionReferralPanel(
        can_refer=bool(targets),
        targets=[GovEntityBrief.model_validate(t) for t in targets],
        referrals=await _build(db, scope, referrals),
    )


async def create_referral(db: AsyncSession, *, actor: User, payload: GovReferralCreate) -> GovReferralOut:
    """
    الهدف: إحالة قرار معتمد لجهة.
    التأثيرات: إدراج الإحالة + سجل تدقيق (معاملة واحدة)، ثم إشعار كل من يرى في الجهة المستلمة.
    """
    decision = await _approved_decision(db, payload.decision_id)
    if decision is None or decision.deleted_at is not None:
        raise GovReferralNotFound()
    scope = await access.load_scope(db, actor)
    if decision.committee_id not in scope.refer_committees:
        raise GovReferralForbidden("لا تملك صلاحية إحالة قرارات هذه اللجنة")
    if decision.status not in (DecisionStatus.approved, DecisionStatus.approved.value):
        raise ValueError("لا يُحال إلا القرار المعتمد")
    targets = {t.entity_id: t for t in await allowed_targets(db, committee_id=decision.committee_id, kind="decision")}
    target = targets.get(payload.to_entity_id)
    if target is None:
        raise ValueError("لا يوجد مسار إحالة قرارات نشط من هذه اللجنة إلى الجهة المختارة")
    from_entity = (
        await db.execute(select(GovEntity).where(GovEntity.committee_id == decision.committee_id))
    ).scalar_one()

    referral = GovDecisionReferral(
        decision_id=decision.decision_id,
        from_entity_id=from_entity.entity_id,
        to_entity_id=target.entity_id,
        note=payload.note,
        created_by=actor.user_id,
    )
    db.add(referral)
    try:
        await db.flush()
    except IntegrityError as exc:
        await db.rollback()
        raise GovConflictError("سبق إحالة هذا القرار إلى هذه الجهة") from exc
    await audit_service.log_action(
        db,
        actor_user_id=actor.user_id,
        action_type="create",
        target_type="gov_decision_referral",
        target_id=referral.referral_id,
        metadata={"decision_id": str(decision.decision_id), "to_entity_id": str(target.entity_id)},
    )
    await db.commit()

    referral = await db.get(GovDecisionReferral, referral.referral_id, populate_existing=True)
    recipients = await access.entity_viewers(db, referral.to_entity)
    run_detached(
        notify_referral_event(
            recipients,
            referral_id=referral.referral_id,
            title=f"قرار محال من {referral.from_entity.name_ar}: {decision.title}",
            body=f"للاطلاع — أُحيل إلى {referral.to_entity.name_ar}.",
            actor_user_id=actor.user_id,
        )
    )
    return (await _build(db, scope, [referral]))[0]


# ------------------------------------------------------------ read


async def list_referrals(db: AsyncSession, *, actor: User, side: str | None = None) -> list[GovReferralOut]:
    """الإحالات المرئية للمستخدم. side: incoming / outgoing / None."""
    scope = await access.load_scope(db, actor)
    entities = list((await db.execute(select(GovEntity))).scalars().all())
    stmt = (
        select(GovDecisionReferral)
        .where(access.visible_referrals_clause(scope, entities))
        .order_by(GovDecisionReferral.created_at.desc())
        .limit(500)
    )
    referrals = list((await db.execute(stmt)).unique().scalars().all())
    if side in ("incoming", "outgoing"):
        referrals = [r for r in referrals if _side(scope, r) == side]
    return await _build(db, scope, referrals)


async def get_referral(db: AsyncSession, *, actor: User, referral_id: uuid.UUID) -> GovReferralDetailOut:
    referral, scope = await _load_visible(db, actor, referral_id)
    base = (await _build(db, scope, [referral]))[0]
    attachments = list(
        (await db.execute(
            select(GovReferralAttachment)
            .where(GovReferralAttachment.referral_id == referral_id)
            .order_by(GovReferralAttachment.created_at)
        )).scalars().all()
    )
    names = await _names(db, {a.uploaded_by for a in attachments})
    return GovReferralDetailOut(
        **base.model_dump(),
        attachments=[
            GovReferralAttachmentOut(
                attachment_id=a.attachment_id,
                file_name=a.file_name,
                mime_type=a.mime_type,
                size_bytes=a.size_bytes,
                uploaded_by_name=names.get(a.uploaded_by),
                created_at=a.created_at,
            )
            for a in attachments
        ],
    )


# ------------------------------------------------------------ attachments


async def add_attachment(
    db: AsyncSession, *, actor: User, referral_id: uuid.UUID, file_name: str, mime_type: str, content: bytes
) -> GovReferralAttachmentOut:
    """مرفق اختياري — طرف المُحيل فقط. التخزين: governance/referrals/<referral>/<attachment>."""
    referral, scope = await _load_visible(db, actor, referral_id)
    if not access.is_referral_sender_side(scope, referral):
        raise GovReferralForbidden("إرفاق الملفات متاح للجهة المُحيلة فقط")
    check_upload(content)
    attachment_id = uuid.uuid4()
    path = f"governance/referrals/{referral.referral_id}/{attachment_id}"
    await storage_client.upload_object(path, content, content_type=mime_type)
    attachment = GovReferralAttachment(
        attachment_id=attachment_id,
        referral_id=referral.referral_id,
        file_name=file_name[:255],
        mime_type=mime_type[:150],
        size_bytes=len(content),
        storage_path=path,
        uploaded_by=actor.user_id,
    )
    db.add(attachment)
    try:
        await db.commit()
    except Exception:
        await db.rollback()
        await storage_client.delete_object(path)  # لا نترك ملفًا يتيمًا
        raise
    await db.refresh(attachment)
    names = await _names(db, {actor.user_id})
    return GovReferralAttachmentOut(
        attachment_id=attachment.attachment_id,
        file_name=attachment.file_name,
        mime_type=attachment.mime_type,
        size_bytes=attachment.size_bytes,
        uploaded_by_name=names.get(actor.user_id),
        created_at=attachment.created_at,
    )


async def download_attachment(
    db: AsyncSession, *, actor: User, referral_id: uuid.UUID, attachment_id: uuid.UUID
) -> tuple[GovReferralAttachment, bytes]:
    """تنزيل — لكل من يرى الإحالة."""
    referral, _ = await _load_visible(db, actor, referral_id)
    attachment = await db.get(GovReferralAttachment, attachment_id)
    if attachment is None or attachment.referral_id != referral.referral_id:
        raise GovReferralNotFound()
    return attachment, await storage_client.download_object(attachment.storage_path)
