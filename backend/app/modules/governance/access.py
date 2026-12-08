"""
الهدف:
قواعد "من يرى ومن يتصرف" في مهام الجهات (المرحلة 2) وإحالات القرارات
(المرحلة 3) — في مكان واحد،
حتى لا تتكرر الفحوص في كل مسار (Centralized Authorization).

المسؤولية:
- UserScope: علاقة المستخدم الحالي بالجهات، تُحسب مرة لكل طلب (4 استعلامات خفيفة).
- can_view / can_respond / can_reply / can_assign_from: قرارات الصلاحية.
- visible_tasks_clause: نفس قاعدة can_view لكن كشرط SQL للقوائم.
- مستلمو الإشعارات لكل طرف.

قواعد العمل:
1) الجهة المستلمة "لجنة": كل أعضائها الحاليين يرون المهمة. العضو الذي غادر
   يرى فقط ما أُسند قبل خروجه (سجل committee_changes: member_removed).
2) الجهة المستلمة "شخص": ذلك الشخص فقط. "إدارة": موظفو الإدارة.
3) الحالة: من يملك gov.tasks.respond في دور اللجنة المستلمة (أمين السر
   افتراضيًا)، أو الشخص نفسه، أو موظف الإدارة الذي يملك
   gov.tasks.department_respond في دوره. المرفقات والرد: نفس هؤﻻء، زائد
   طرف الإسناد (منشئ المهمة، أو من يملك gov.tasks.assign في اللجنة
   المُسنِدة الآن) — تصحيح 2026-12، راجعي can_respond/can_reply
   وtask_services.add_attachment.
4) الطرف المُسنِد: منشئ المهمة، ومن يملك gov.tasks.assign في اللجنة المُسنِدة
   الآن (لو تغيّر أمين السر يتابع الأمين الجديد) — يرون ويردّون.
5) لا شيء مثبت بالاسم؛ كله من الصلاحيات والعضوية.
6) الإحالة (المرحلة 3): نفس قواعد الرؤية للجهة المستلمة (1 و2)، وطرف المُحيل =
   منشئ الإحالة ومن يملك gov.decisions.refer في لجنة القرار. لا أحد "يتصرف".
"""

import uuid
from dataclasses import dataclass, field
from datetime import datetime

from sqlalchemy import and_, false, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.committee import committee_members
from app.models.committee_change import CommitteeChange
from app.models.role import Permission, RolePermission
from app.models.user import User, UserStatus
from app.models.user_department_role import UserDepartmentRole
from app.models.user_role import UserRole
from app.modules.governance.models import GovDecisionReferral, GovEntity, GovEntityTask, GovEntityType

ASSIGN = "gov.tasks.assign"
RESPOND = "gov.tasks.respond"
DEPARTMENT_RESPOND = "gov.tasks.department_respond"
REFER = "gov.decisions.refer"


@dataclass
class UserScope:
    """علاقة المستخدم بالجهات — تُحسب مرة واحدة لكل طلب."""

    user_id: uuid.UUID
    member_committees: set[uuid.UUID] = field(default_factory=set)
    removed_committees: dict[uuid.UUID, datetime] = field(default_factory=dict)
    departments: set[uuid.UUID] = field(default_factory=set)
    assign_committees: set[uuid.UUID] = field(default_factory=set)
    respond_committees: set[uuid.UUID] = field(default_factory=set)
    refer_committees: set[uuid.UUID] = field(default_factory=set)
    department_respond: bool = False


async def _committees_with_code(db: AsyncSession, user_id: uuid.UUID, code: str) -> set[uuid.UUID]:
    """اللجان التي يملك فيها المستخدم صلاحية code ضمن دوره في اللجنة (استعلام واحد)."""
    stmt = (
        select(committee_members.c.committee_id)
        .join(RolePermission, RolePermission.role_id == committee_members.c.committee_role_id)
        .join(Permission, Permission.permission_id == RolePermission.permission_id)
        .where(committee_members.c.user_id == user_id, Permission.code == code, Permission.active_clause())
    )
    return {row[0] for row in (await db.execute(stmt)).all()}


async def load_scope(db: AsyncSession, user: User) -> UserScope:
    """
    الهدف: حساب علاقة المستخدم بالجهات.
    المخرجات: UserScope. ملاحظة أداء: استعلامات صغيرة مفهرسة، بلا N+1.
    """
    scope = UserScope(user_id=user.user_id)
    rows = await db.execute(
        select(committee_members.c.committee_id).where(committee_members.c.user_id == user.user_id)
    )
    scope.member_committees = {r[0] for r in rows.all()}

    removed = await db.execute(
        select(CommitteeChange.committee_id, func.max(CommitteeChange.created_at))
        .where(CommitteeChange.subject_user_id == user.user_id, CommitteeChange.change_type == "member_removed")
        .group_by(CommitteeChange.committee_id)
    )
    scope.removed_committees = {
        cid: at for cid, at in removed.all() if cid not in scope.member_committees
    }

    deps = await db.execute(select(UserDepartmentRole.dep_id).where(UserDepartmentRole.user_id == user.user_id))
    scope.departments = {r[0] for r in deps.all()}
    if user.dep_id:
        scope.departments.add(user.dep_id)

    scope.assign_committees = await _committees_with_code(db, user.user_id, ASSIGN)
    scope.respond_committees = await _committees_with_code(db, user.user_id, RESPOND)
    scope.refer_committees = await _committees_with_code(db, user.user_id, REFER)
    scope.department_respond = DEPARTMENT_RESPOND in user.permission_codes
    return scope


# ------------------------------------------------------------ decisions


def is_recipient_viewer(scope: UserScope, entity: GovEntity, created_at: datetime) -> bool:
    if entity.entity_type == GovEntityType.committee.value:
        if entity.committee_id in scope.member_committees:
            return True
        removed_at = scope.removed_committees.get(entity.committee_id)
        return removed_at is not None and created_at < removed_at
    if entity.entity_type == GovEntityType.user.value:
        return entity.user_id == scope.user_id
    return entity.department_id in scope.departments


def is_sender_side(scope: UserScope, task: GovEntityTask) -> bool:
    return task.created_by == scope.user_id or task.from_entity.committee_id in scope.assign_committees


def can_view(scope: UserScope, task: GovEntityTask) -> bool:
    return is_sender_side(scope, task) or is_recipient_viewer(scope, task.to_entity, task.created_at)


def can_respond(scope: UserScope, task: GovEntityTask) -> bool:
    """تحديث الحالة ورفع المرفقات (الجهة المستلمة فقط)."""
    entity = task.to_entity
    if entity.entity_type == GovEntityType.committee.value:
        return entity.committee_id in scope.respond_committees
    if entity.entity_type == GovEntityType.user.value:
        return entity.user_id == scope.user_id
    return scope.department_respond and entity.department_id in scope.departments


def can_reply(scope: UserScope, task: GovEntityTask) -> bool:
    """الرد داخل المهمة: المسؤول في الجهة المستلمة، أو الطرف المُسنِد."""
    return can_respond(scope, task) or is_sender_side(scope, task)


def visible_tasks_clause(scope: UserScope, entities: list[GovEntity]):
    """شرط رؤية مهام الجهات للقوائم (راجعي _visible_clause)."""
    return _visible_clause(scope, entities, GovEntityTask, scope.assign_committees)


def visible_referrals_clause(scope: UserScope, entities: list[GovEntity]):
    """شرط رؤية إحالات القرارات للقوائم (راجعي _visible_clause)."""
    return _visible_clause(scope, entities, GovDecisionReferral, scope.refer_committees)


def is_referral_sender_side(scope: UserScope, referral: GovDecisionReferral) -> bool:
    return referral.created_by == scope.user_id or referral.from_entity.committee_id in scope.refer_committees


def can_view_referral(scope: UserScope, referral: GovDecisionReferral) -> bool:
    return is_referral_sender_side(scope, referral) or is_recipient_viewer(
        scope, referral.to_entity, referral.created_at
    )


def _visible_clause(scope: UserScope, entities: list[GovEntity], model, sender_committees: set[uuid.UUID]):
    """
    الهدف: قاعدة الرؤية كشرط SQL واحد للقوائم (بلا فلترة في الذاكرة) — مشتركة
    بين المهام والإحالات (كلاهما فيه from/to_entity_id و created_by و created_at).
    المدخلات: scope، وكل الجهات (جدول صغير يُقرأ مرة)، النموذج، ولجان طرف المرسل.
    """
    by_committee = {e.committee_id: e.entity_id for e in entities if e.committee_id}
    incoming = {by_committee[c] for c in scope.member_committees if c in by_committee}
    incoming |= {e.entity_id for e in entities if e.user_id == scope.user_id}
    incoming |= {e.entity_id for e in entities if e.department_id and e.department_id in scope.departments}
    outgoing = {by_committee[c] for c in sender_committees if c in by_committee}

    conditions = [model.created_by == scope.user_id]
    if incoming:
        conditions.append(model.to_entity_id.in_(incoming))
    if outgoing:
        conditions.append(model.from_entity_id.in_(outgoing))
    for committee_id, removed_at in scope.removed_committees.items():
        if committee_id in by_committee:
            conditions.append(
                and_(model.to_entity_id == by_committee[committee_id], model.created_at < removed_at)
            )
    return or_(*conditions) if conditions else false()


# ------------------------------------------------------------ recipients


async def _active(db: AsyncSession, stmt) -> set[uuid.UUID]:
    stmt = stmt.where(User.status == UserStatus.active, User.deleted_at.is_(None))
    return {r[0] for r in (await db.execute(stmt)).all()}


async def entity_viewers(db: AsyncSession, entity: GovEntity) -> set[uuid.UUID]:
    """كل من يرى ما يُسند لهذه الجهة الآن (لإشعار الإسناد)."""
    if entity.entity_type == GovEntityType.user.value:
        return {entity.user_id}
    if entity.entity_type == GovEntityType.committee.value:
        return await _active(
            db,
            select(User.user_id)
            .join(committee_members, committee_members.c.user_id == User.user_id)
            .where(committee_members.c.committee_id == entity.committee_id),
        )
    via_role = select(UserDepartmentRole.user_id).where(UserDepartmentRole.dep_id == entity.department_id)
    return await _active(
        db, select(User.user_id).where(or_(User.dep_id == entity.department_id, User.user_id.in_(via_role)))
    )


async def entity_responders(db: AsyncSession, entity: GovEntity) -> set[uuid.UUID]:
    """من يتصرف عن الجهة الآن (لإشعار الرد القادم من الطرف المُسنِد)."""
    if entity.entity_type == GovEntityType.user.value:
        return {entity.user_id}
    if entity.entity_type == GovEntityType.committee.value:
        return await _active(
            db,
            select(User.user_id)
            .join(committee_members, committee_members.c.user_id == User.user_id)
            .join(RolePermission, RolePermission.role_id == committee_members.c.committee_role_id)
            .join(Permission, Permission.permission_id == RolePermission.permission_id)
            .where(committee_members.c.committee_id == entity.committee_id, Permission.code == RESPOND),
        )
    viewers = await entity_viewers(db, entity)
    if not viewers:
        return set()
    return await _active(
        db,
        select(User.user_id)
        .join(UserRole, UserRole.user_id == User.user_id)
        .join(RolePermission, RolePermission.role_id == UserRole.role_id)
        .join(Permission, Permission.permission_id == RolePermission.permission_id)
        .where(User.user_id.in_(viewers), Permission.code == DEPARTMENT_RESPOND)
        .distinct(),
    )


async def sender_side_users(db: AsyncSession, task: GovEntityTask) -> set[uuid.UUID]:
    """منشئ المهمة + من يملك الإسناد الآن في اللجنة المُسنِدة (لإشعار الرد/تغيير الحالة)."""
    holders = await _active(
        db,
        select(User.user_id)
        .join(committee_members, committee_members.c.user_id == User.user_id)
        .join(RolePermission, RolePermission.role_id == committee_members.c.committee_role_id)
        .join(Permission, Permission.permission_id == RolePermission.permission_id)
        .where(committee_members.c.committee_id == task.from_entity.committee_id, Permission.code == ASSIGN),
    )
    return holders | {task.created_by}
