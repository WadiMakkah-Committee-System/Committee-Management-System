"""
الهدف:
منطق العمل لوحدة الحوكمة — المرحلة 1: إدارة الجهات ومسارات الإسناد.

المسؤولية:
- إنشاء/تعديل/حذف الجهات بعد التحقق من الهدف (لجنة دائمة نشطة، مستخدم
  نشط، إدارة غير محذوفة).
- إنشاء/تعديل/حذف المسارات بقواعد العمل أدناه.
- allowed_targets: "إلى أي جهات تُسند هذه اللجنة؟" — تستخدمه المراحل 2 و3.
- تسجيل كل تعديل في سجل التدقيق (audit_service) ضمن نفس المعاملة.

قواعد العمل:
1) اللجنة المؤقتة لا تكون جهة (اللجان المؤقتة تبقى كما هي بلا تغيير).
2) المسار يبدأ دائمًا من جهة من نوع "لجنة" (الإسناد يتم من داخل صفحة اللجنة).
3) المسار باتجاه واحد؛ وجود (أ ← ب) لا يعني (ب ← أ). الإسناد للأعلى = لا مسار.
4) الجهة أو المسار المعطّل لا يُستخدم في الإسناد، ويبقى محفوظًا.

الأخطاء: ValueError برسالة عربية واضحة (تحوّلها api.py إلى 400/409)،
و None عند عدم الوجود (تحوّلها api.py إلى 404).

الاعتماديات: app.services.audit_service، نماذج النواة (Committee, User, Department).
"""

import uuid

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.committee import Committee
from app.models.department import Department
from app.models.user import User, UserStatus
from app.modules.governance.models import GovEntity, GovEntityType, GovRoutingRule
from app.modules.governance.schemas import (
    GovEntityCreate,
    GovEntityUpdate,
    GovRoutingRuleCreate,
    GovRoutingRuleUpdate,
)
from app.services import audit_service


class GovConflictError(ValueError):
    """تعارض مع بيانات موجودة (تكرار جهة أو مسار) — يتحول إلى 409."""


# ----------------------------------------------------------------- helpers


async def _active_user(db: AsyncSession, user_id: uuid.UUID) -> User:
    user = await db.get(User, user_id)
    if user is None or user.status != UserStatus.active or user.is_guest:
        raise ValueError("المستخدم غير موجود أو غير نشط")
    return user


async def _resolve_target_name(db: AsyncSession, payload: GovEntityCreate) -> str:
    """
    الهدف: التحقق من هدف الجهة وإرجاع اسمه الافتراضي.
    الأخطاء: ValueError إذا كان الهدف غير موجود أو غير صالح.
    """
    if payload.entity_type == GovEntityType.committee:
        committee = await db.get(Committee, payload.committee_id)
        if committee is None or committee.deleted_at is not None:
            raise ValueError("اللجنة غير موجودة")
        if not committee.is_permanent:
            raise ValueError("يمكن تعريف اللجان الدائمة فقط كجهات؛ اللجان المؤقتة تبقى كما هي")
        return committee.name
    if payload.entity_type == GovEntityType.user:
        return (await _active_user(db, payload.user_id)).full_name
    department = await db.get(Department, payload.department_id)
    if department is None or department.deleted_at is not None:
        raise ValueError("الإدارة غير موجودة")
    return department.name


async def _get_entity(db: AsyncSession, entity_id: uuid.UUID) -> GovEntity | None:
    return await db.get(GovEntity, entity_id)


# ---------------------------------------------------------------- entities


async def list_entities(db: AsyncSession) -> list[GovEntity]:
    """كل الجهات مرتبة بالاسم (عددها صغير بطبيعته — لا حاجة لتقسيم صفحات)."""
    result = await db.execute(select(GovEntity).order_by(GovEntity.name_ar))
    return list(result.scalars().all())


async def create_entity(db: AsyncSession, *, actor_user_id: uuid.UUID, payload: GovEntityCreate) -> GovEntity:
    """
    الهدف: تعريف جهة جديدة.
    التأثيرات الجانبية: صف في gov_entities + سجل تدقيق.
    الأخطاء: ValueError (هدف غير صالح)، GovConflictError (جهة مكررة).
    """
    default_name = await _resolve_target_name(db, payload)
    entity = GovEntity(
        entity_type=payload.entity_type.value,
        name_ar=(payload.name_ar or default_name).strip(),
        committee_id=payload.committee_id,
        user_id=payload.user_id,
        department_id=payload.department_id,
        created_by=actor_user_id,
    )
    db.add(entity)
    try:
        await db.flush()
    except IntegrityError as exc:
        await db.rollback()
        raise GovConflictError("هذه الجهة معرّفة مسبقًا، أو الاسم مستخدم لجهة أخرى") from exc
    await audit_service.log_action(
        db,
        actor_user_id=actor_user_id,
        action_type="create",
        target_type="gov_entity",
        target_id=entity.entity_id,
        metadata={"entity_type": entity.entity_type, "name_ar": entity.name_ar},
    )
    await db.flush()
    await db.refresh(entity)
    await db.commit()
    return entity


async def update_entity(
    db: AsyncSession, *, actor_user_id: uuid.UUID, entity_id: uuid.UUID, payload: GovEntityUpdate
) -> GovEntity | None:
    """
    الهدف: تعديل اسم الجهة أو تفعيلها، أو تغيير الشخص لجهة من نوع "شخص"
    (مثال: تغيّر الرئيس التنفيذي — تبقى المسارات كما هي).
    الأخطاء: ValueError، GovConflictError. None إذا لم توجد الجهة.
    """
    entity = await _get_entity(db, entity_id)
    if entity is None:
        return None
    changes: dict = {}
    if payload.user_id is not None and payload.user_id != entity.user_id:
        if entity.entity_type != GovEntityType.user.value:
            raise ValueError("تغيير الشخص متاح فقط لجهة من نوع شخص")
        await _active_user(db, payload.user_id)
        changes["user_id"] = [str(entity.user_id), str(payload.user_id)]
        entity.user_id = payload.user_id
    if payload.name_ar is not None and payload.name_ar.strip() != entity.name_ar:
        changes["name_ar"] = [entity.name_ar, payload.name_ar.strip()]
        entity.name_ar = payload.name_ar.strip()
    if payload.is_active is not None and payload.is_active != entity.is_active:
        changes["is_active"] = [entity.is_active, payload.is_active]
        entity.is_active = payload.is_active
    if not changes:
        return entity
    try:
        await db.flush()
    except IntegrityError as exc:
        await db.rollback()
        raise GovConflictError("الاسم مستخدم لجهة أخرى") from exc
    await audit_service.log_action(
        db,
        actor_user_id=actor_user_id,
        action_type="update",
        target_type="gov_entity",
        target_id=entity.entity_id,
        metadata=changes,
    )
    await db.flush()
    await db.refresh(entity)
    await db.commit()
    return entity


async def delete_entity(db: AsyncSession, *, actor_user_id: uuid.UUID, entity_id: uuid.UUID) -> bool:
    """
    الهدف: حذف جهة (ومساراتها تلقائيًا). في المراحل التالية يُرفض الحذف
    إذا كانت للجهة مهام أو إحالات (قيد RESTRICT) — والبديل التعطيل.
    المخرجات: False إذا لم توجد الجهة.
    """
    entity = await _get_entity(db, entity_id)
    if entity is None:
        return False
    await audit_service.log_action(
        db,
        actor_user_id=actor_user_id,
        action_type="delete",
        target_type="gov_entity",
        target_id=entity.entity_id,
        metadata={"name_ar": entity.name_ar},
    )
    await db.delete(entity)
    try:
        await db.flush()
    except IntegrityError as exc:
        await db.rollback()
        raise GovConflictError("لا يمكن حذف جهة مرتبطة ببيانات؛ يُرجى تعطيلها بدلًا من ذلك") from exc
    await db.commit()
    return True


# ------------------------------------------------------------------ routes


async def get_rule(db: AsyncSession, rule_id: uuid.UUID) -> GovRoutingRule | None:
    """مسار واحد محمَّلًا بالجهتين (استعلام واحد بـ JOIN)."""
    result = await db.execute(
        select(GovRoutingRule)
        .where(GovRoutingRule.rule_id == rule_id)
        .execution_options(populate_existing=True)
    )
    return result.unique().scalar_one_or_none()


async def list_rules(db: AsyncSession) -> list[GovRoutingRule]:
    result = await db.execute(select(GovRoutingRule).order_by(GovRoutingRule.created_at))
    return list(result.unique().scalars().all())


async def create_rule(
    db: AsyncSession, *, actor_user_id: uuid.UUID, payload: GovRoutingRuleCreate
) -> GovRoutingRule:
    """
    الهدف: إضافة مسار (من ← إلى).
    قواعد العمل: الجهتان موجودتان ونشطتان، والمرسِلة من نوع لجنة، ولا تكرار.
    الأخطاء: ValueError، GovConflictError.
    """
    from_entity = await _get_entity(db, payload.from_entity_id)
    to_entity = await _get_entity(db, payload.to_entity_id)
    if from_entity is None or to_entity is None:
        raise ValueError("الجهة غير موجودة")
    if not (from_entity.is_active and to_entity.is_active):
        raise ValueError("لا يمكن إضافة مسار لجهة معطّلة")
    if from_entity.entity_type != GovEntityType.committee.value:
        raise ValueError("الإسناد يبدأ من لجنة فقط")
    rule = GovRoutingRule(
        from_entity_id=from_entity.entity_id,
        to_entity_id=to_entity.entity_id,
        allow_task=payload.allow_task,
        allow_decision=payload.allow_decision,
        created_by=actor_user_id,
    )
    db.add(rule)
    try:
        await db.flush()
    except IntegrityError as exc:
        await db.rollback()
        raise GovConflictError("هذا المسار موجود مسبقًا") from exc
    await audit_service.log_action(
        db,
        actor_user_id=actor_user_id,
        action_type="create",
        target_type="gov_routing_rule",
        target_id=rule.rule_id,
        metadata={"from": from_entity.name_ar, "to": to_entity.name_ar},
    )
    await db.commit()
    return await get_rule(db, rule.rule_id)


async def update_rule(
    db: AsyncSession, *, actor_user_id: uuid.UUID, rule_id: uuid.UUID, payload: GovRoutingRuleUpdate
) -> GovRoutingRule | None:
    """تعديل ما يسمح به المسار أو تفعيله. None إذا لم يوجد. ValueError إذا لم يبقَ شيء مسموح."""
    rule = await db.get(GovRoutingRule, rule_id)
    if rule is None:
        return None
    changes: dict = {}
    for field in ("allow_task", "allow_decision", "is_active"):
        value = getattr(payload, field)
        if value is not None and value != getattr(rule, field):
            changes[field] = [getattr(rule, field), value]
            setattr(rule, field, value)
    if not (rule.allow_task or rule.allow_decision):
        await db.rollback()
        raise ValueError("المسار يجب أن يسمح بالمهام أو القرارات على الأقل")
    if not changes:
        return await get_rule(db, rule.rule_id)
    await audit_service.log_action(
        db,
        actor_user_id=actor_user_id,
        action_type="update",
        target_type="gov_routing_rule",
        target_id=rule.rule_id,
        metadata=changes,
    )
    await db.commit()
    return await get_rule(db, rule.rule_id)


async def delete_rule(db: AsyncSession, *, actor_user_id: uuid.UUID, rule_id: uuid.UUID) -> bool:
    rule = await db.get(GovRoutingRule, rule_id)
    if rule is None:
        return False
    await audit_service.log_action(
        db,
        actor_user_id=actor_user_id,
        action_type="delete",
        target_type="gov_routing_rule",
        target_id=rule.rule_id,
        metadata={"from_entity_id": str(rule.from_entity_id), "to_entity_id": str(rule.to_entity_id)},
    )
    await db.delete(rule)
    await db.commit()
    return True


async def allowed_targets(db: AsyncSession, *, committee_id: uuid.UUID, kind: str) -> list[GovEntity]:
    """
    الهدف: الجهات التي يُسمح لهذه اللجنة بالإسناد إليها (تستخدمه المرحلتان 2 و3).

    المدخلات: committee_id — اللجنة المرسِلة، kind — "task" أو "decision".
    المخرجات: جهات نشطة عبر مسارات نشطة تسمح بهذا النوع (فارغة إذا لم تكن اللجنة جهة).
    ملاحظة أداء: استعلام واحد مفهرس (ix_gov_routing_rules_from_active).
    """
    if kind not in ("task", "decision"):
        raise ValueError("نوع غير معروف")
    from_alias = GovEntity.__table__.alias("from_e")
    allow_column = GovRoutingRule.allow_task if kind == "task" else GovRoutingRule.allow_decision
    stmt = (
        select(GovEntity)
        .join(GovRoutingRule, GovRoutingRule.to_entity_id == GovEntity.entity_id)
        .join(from_alias, from_alias.c.entity_id == GovRoutingRule.from_entity_id)
        .where(
            from_alias.c.committee_id == committee_id,
            from_alias.c.is_active.is_(True),
            GovRoutingRule.is_active.is_(True),
            allow_column.is_(True),
            GovEntity.is_active.is_(True),
        )
        .order_by(GovEntity.name_ar)
    )
    result = await db.execute(stmt)
    return list(result.scalars().all())
