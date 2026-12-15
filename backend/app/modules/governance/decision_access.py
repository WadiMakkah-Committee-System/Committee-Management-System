"""
الهدف:
قواعد "من يرى ومن يتصرف" في إسناد القرارات وتعميمها (g0004) — في مكان واحد
(Centralized Authorization). مرجع المتطلبات: claude/decision_assignments_spec.md.

المسؤولية:
- DecisionScope: علاقة المستخدم بالجهات والصلاحيات — تُحسب مرة لكل طلب.
- can_view / can_respond / can_reply / is_sender_side: قرارات الصلاحية لإسناد واحد.
- visible_clause: نفس قاعدة can_view كشرط SQL للقوائم.
- مستلمو الإشعارات لكل طرف.

قواعد العمل:
1) الرؤية في الجهة المستلمة نفس مهام الجهات (access.is_recipient_viewer): أعضاء اللجنة
   (والعضو المغادر يرى ما أُسند قبل خروجه)، أو الشخص نفسه، أو موظفو الإدارة.
2) يتصرف (الحالة والرد والإرفاق) في الجهة المستلمة:
   - لجنة: من يملك gov.decisions.respond في دوره داخلها (الرئيس والأمين افتراضيًا).
   - شخص: الشخص نفسه.
   - إدارة: من يملك gov.decisions.department_respond في دوره الحالي، وتكون الإدارة
     المستلمة من إدارات هذا الدور (مدير الإدارة — تُمنح من شاشة الأدوار).
3) طرف المُسنِد: منشئ الإسناد، ومن يملك gov.decisions.assign في لجنة القرار الآن — يرون ويردّون.
4) لا شيء مثبت بالاسم؛ كله من الصلاحيات والعضوية.

الاعتماديات: app.modules.governance.access (قواعد الرؤية المشتركة مع مهام الجهات).
"""

import uuid
from dataclasses import dataclass, field

from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.committee import committee_members
from app.models.role import Permission, RolePermission
from app.models.user import User
from app.models.user_department_role import UserDepartmentRole
from app.modules.governance import access
from app.modules.governance.decision_models import GovDecisionAssignment
from app.modules.governance.models import GovEntity, GovEntityType

ASSIGN = "gov.decisions.assign"
SHARE = "gov.decisions.share_members"
RESPOND = "gov.decisions.respond"
DEPARTMENT_RESPOND = "gov.decisions.department_respond"


@dataclass
class DecisionScope:
    """علاقة المستخدم بالجهات وصلاحيات القرارات — تُحسب مرة لكل طلب."""

    base: access.UserScope
    assign_committees: set[uuid.UUID] = field(default_factory=set)
    share_committees: set[uuid.UUID] = field(default_factory=set)
    respond_committees: set[uuid.UUID] = field(default_factory=set)
    respond_departments: set[uuid.UUID] = field(default_factory=set)

    @property
    def user_id(self) -> uuid.UUID:
        return self.base.user_id


async def governance_committee_ids(db: AsyncSession, among: set[uuid.UUID] | None = None) -> set[uuid.UUID]:
    """
    لجان الحوكمة: اللجان المعرّفة كجهة مفعّلة في "مسارات الإسناد". باقي اللجان تبقى عادية
    (بدون إسناد ولا تعميم) حتى والوحدة شغّالة. among: يحصر البحث (ويرجع فاضي إذا فاضي).
    """
    if among is not None and not among:
        return set()
    stmt = select(GovEntity.committee_id).where(GovEntity.committee_id.is_not(None), GovEntity.is_active.is_(True))
    if among is not None:
        stmt = stmt.where(GovEntity.committee_id.in_(among))
    return set((await db.execute(stmt)).scalars().all())


async def load_decision_scope(db: AsyncSession, user: User) -> DecisionScope:
    """
    الهدف: حساب علاقة المستخدم بالجهات وصلاحيات القرارات.
    المخرجات: DecisionScope. الأداء: استعلامات صغيرة مفهرسة، بلا N+1.
    ملاحظة: user لازم يكون محمّلًا بمسار المصادقة (department_assignment_rows).
    """
    scope = DecisionScope(base=await access.load_scope(db, user))
    scope.assign_committees = await access._committees_with_code(db, user.user_id, ASSIGN)  # noqa: SLF001
    # التعميم في لجان الحوكمة بس (لجنة معرّفة كجهة مفعّلة) — رئيس أو أمين لجنة عادية ما يطلع
    # له "تعميم قرار" حتى لو دوره فيه الصلاحية (طلب صاحبة المشروع 2026-12-15).
    share_codes = await access._committees_with_code(db, user.user_id, SHARE)  # noqa: SLF001
    scope.share_committees = share_codes & await governance_committee_ids(db, share_codes)
    scope.respond_committees = await access._committees_with_code(db, user.user_id, RESPOND)  # noqa: SLF001
    if DEPARTMENT_RESPOND in user.permission_codes:
        # إدارات الدور الحالي (دور بلا تعيينات = الإدارة الأساسية) — راجعي User.department_ids_for_scope.
        scope.respond_departments = user.department_ids_for_scope("department")
    return scope


# ------------------------------------------------------------ decisions on one assignment


def is_sender_side(scope: DecisionScope, assignment: GovDecisionAssignment) -> bool:
    return (
        assignment.created_by == scope.user_id
        or assignment.from_entity.committee_id in scope.assign_committees
    )


def is_recipient_viewer(scope: DecisionScope, assignment: GovDecisionAssignment) -> bool:
    return access.is_recipient_viewer(scope.base, assignment.to_entity, assignment.created_at)


def can_view(scope: DecisionScope, assignment: GovDecisionAssignment) -> bool:
    return is_sender_side(scope, assignment) or is_recipient_viewer(scope, assignment)


def can_respond(scope: DecisionScope, assignment: GovDecisionAssignment) -> bool:
    """تغيير الحالة (الجهة المستلمة فقط)."""
    entity = assignment.to_entity
    if entity.entity_type == GovEntityType.committee.value:
        return entity.committee_id in scope.respond_committees
    if entity.entity_type == GovEntityType.user.value:
        return entity.user_id == scope.user_id
    return entity.department_id in scope.respond_departments


def can_reply(scope: DecisionScope, assignment: GovDecisionAssignment) -> bool:
    """الرد والإرفاق داخل المحادثة: المسؤول في الجهة المستلمة، أو طرف المُسنِد."""
    return can_respond(scope, assignment) or is_sender_side(scope, assignment)


def my_side(scope: DecisionScope, assignment: GovDecisionAssignment) -> str:
    """incoming للجهة المستلمة (رؤية أو تصرف)، وإلا outgoing."""
    if is_recipient_viewer(scope, assignment) or can_respond(scope, assignment):
        return "incoming"
    return "outgoing"


def visible_clause(scope: DecisionScope, entities: list[GovEntity]):
    """شرط رؤية الإسنادات للقوائم — نفس قاعدة can_view (راجعي access._visible_clause)."""
    return access._visible_clause(  # noqa: SLF001 — القاعدة المشتركة مع مهام الجهات
        scope.base, entities, GovDecisionAssignment, scope.assign_committees
    )


# ------------------------------------------------------------ recipients


async def responders(db: AsyncSession, entity: GovEntity) -> set[uuid.UUID]:
    """من يتصرف عن الجهة الآن (لإشعار الرد القادم من طرف المُسنِد)."""
    if entity.entity_type == GovEntityType.user.value:
        return {entity.user_id}
    if entity.entity_type == GovEntityType.committee.value:
        return await access._active(  # noqa: SLF001
            db,
            select(User.user_id)
            .join(committee_members, committee_members.c.user_id == User.user_id)
            .join(RolePermission, RolePermission.role_id == committee_members.c.committee_role_id)
            .join(Permission, Permission.permission_id == RolePermission.permission_id)
            .where(committee_members.c.committee_id == entity.committee_id, Permission.code == RESPOND),
        )
    # إدارة: دور مُعيَّن على هذه الإدارة يملك الصلاحية، أو الدور الأساسي لموظف إدارته الأساسية هي.
    via_assignment = (
        select(UserDepartmentRole.user_id)
        .join(RolePermission, RolePermission.role_id == UserDepartmentRole.role_id)
        .join(Permission, Permission.permission_id == RolePermission.permission_id)
        .where(UserDepartmentRole.dep_id == entity.department_id, Permission.code == DEPARTMENT_RESPOND)
    )
    via_primary = (
        select(User.user_id)
        .join(RolePermission, RolePermission.role_id == User.role_id)
        .join(Permission, Permission.permission_id == RolePermission.permission_id)
        .where(User.dep_id == entity.department_id, Permission.code == DEPARTMENT_RESPOND)
    )
    return await access._active(  # noqa: SLF001
        db, select(User.user_id).where(or_(User.user_id.in_(via_assignment), User.user_id.in_(via_primary)))
    )


async def sender_side_users(db: AsyncSession, assignment: GovDecisionAssignment) -> set[uuid.UUID]:
    """منشئ الإسناد + من يملك gov.decisions.assign الآن في لجنة القرار (لإشعار الرد وتغيير الحالة)."""
    holders = await access._active(  # noqa: SLF001
        db,
        select(User.user_id)
        .join(committee_members, committee_members.c.user_id == User.user_id)
        .join(RolePermission, RolePermission.role_id == committee_members.c.committee_role_id)
        .join(Permission, Permission.permission_id == RolePermission.permission_id)
        .where(
            committee_members.c.committee_id == assignment.from_entity.committee_id,
            Permission.code == ASSIGN,
        ),
    )
    return holders | {assignment.created_by}
