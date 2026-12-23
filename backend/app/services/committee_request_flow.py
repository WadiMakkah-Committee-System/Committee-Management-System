"""
الهدف:
قواعد "رفع طلب تشكيل لجنة عن طريق مدير الإدارة" المشتركة (migration 0057 —
قرار 2026-12-23): من يراجع أي إدارة، ومن يشوف أي طلب، وتسجيل خطوات التسلسل.

المسؤولية:
فحوصات صلاحية ورؤية فقط + إضافة/قراءة الخطوات. انتقالات الحالة نفسها في
committee_service (المشتركة) وcommittee_request_review_service (إجراءات الآدمن).

قواعد العمل:
- dep_id معبّأ = طلب رفعه مستخدم ويمر على آدمن الإدارة. dep_id فارغ = طلب
  أنشأه الآدمن بنفسه، بمساره القديم.
- المراجعة تتبع الدور الحالي **في نفس إدارة الطلب** فقط. النطاق المخزّن
  للصلاحية (حتى "إدارته وما تحتها" أو "الكل") لا يوسّعها: آدمن الإدارة الأم
  لا يصله طلب إدارة تابعة (قرار صريح).
- لا يعتمد على اسم أي دور.

الاعتماديات: النماذج فقط (تستخدمها committee_service وnotification_service).
"""

import uuid
from dataclasses import dataclass
from enum import Enum

from sqlalchemy import and_, exists, or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import joinedload, raiseload

from app.models.committee_request import CommitteeFormationRequest, CommitteeRequestStatus
from app.models.committee_request_step import CommitteeRequestStep, CommitteeRequestStepAction
from app.models.department import Department
from app.models.role import BROAD_SCOPES, Permission, RolePermission
from app.models.user import User
from app.models.user_department_role import UserDepartmentRole
from app.models.user_role import UserRole

CREATE = "committees.request.create"
UPDATE = "committees.request.update"
VIEW = "committees.request.view"
APPROVE = "committees.request.approve"
PROPOSE = "committees.request.propose"
DEPARTMENT_REVIEW = "committees.request.department_review"


class ViewerLevel(str, Enum):
    """وش يشوف المستخدم من الطلب — راجعي viewer_level."""

    requester = "requester"  # الطلب وحالته وسبب الإرجاع/الرفض فقط
    department = "department"  # الآدمن: التسلسل، بدون ملاحظة المكتب للرئيس التنفيذي
    full = "full"  # المكتب التنفيذي والرئيس التنفيذي: كل شيء


@dataclass(frozen=True)
class RequestAccess:
    """
    لقطة لصلاحيات المستخدم بدوره الحالي، تُؤخذ **قبل** تحميل الطلب: تحميل
    الطلب قد يعيد تحميل كائن المستخدم نفسه (مقدّم أو عضو) بأعمدته فقط.
    """

    user_id: uuid.UUID
    role_name: str | None
    codes: frozenset[str]
    is_super_admin: bool
    view_all: bool
    is_approver: bool
    role_department_ids: frozenset[uuid.UUID]

    @classmethod
    def of(cls, actor: User) -> "RequestAccess":
        """المدخلات: المستخدم المصادَق. المخرجات: لقطة صلاحياته. بلا استعلامات."""
        return cls(
            user_id=actor.user_id,
            role_name=actor.role.name if actor.role is not None else None,
            codes=frozenset(actor.permission_codes),
            is_super_admin=actor.is_super_admin,
            view_all=actor.scope_for(VIEW) in BROAD_SCOPES,
            is_approver=actor.scope_for(APPROVE) in BROAD_SCOPES,
            role_department_ids=frozenset(actor.department_ids_for_scope("department")),
        )

    @property
    def reviewed_department_ids(self) -> frozenset[uuid.UUID]:
        """الإدارات اللي يراجع طلباتها بدوره الحالي (بلا إدارات تابعة)."""
        return self.role_department_ids if DEPARTMENT_REVIEW in self.codes else frozenset()

    def reviews(self, request: CommitteeFormationRequest) -> bool:
        """هل هو آدمن إدارة هذا الطلب؟"""
        return request.dep_id is not None and request.dep_id in self.reviewed_department_ids

    def can_work_as_owner(self, request: CommitteeFormationRequest) -> bool:
        """
        هل دوره الحالي يسمح بتعديل/إرسال طلبه من هذا النوع؟ الطلب المباشر
        يحتاج committees.request.update ودورًا غير مقتصر على "الرفع لمدير
        الإدارة"، حتى لا يصل للمكتب بمسودة قديمة أنشأها بدور آخر.
        """
        if request.dep_id is not None:
            return bool({PROPOSE, UPDATE} & self.codes)
        proposer_only = PROPOSE in self.codes and CREATE not in self.codes
        return UPDATE in self.codes and not proposer_only


def visible_statuses(access: RequestAccess) -> list[CommitteeRequestStatus]:
    """
    الحالات الظاهرة لمن يملك committees.request.view بنطاق واسع (قرار 2026-09-13):
    الرئيس التنفيذي من "بانتظار الاعتماد" وما بعدها فقط، والمكتب التنفيذي كل
    شيء عدا المسودة. طلبات الإدارات لها شرط إضافي — راجعي reached_office.
    """
    if access.is_approver:
        return [
            CommitteeRequestStatus.pending_approval,
            CommitteeRequestStatus.approved,
            CommitteeRequestStatus.rejected,
        ]
    return [s for s in CommitteeRequestStatus if s != CommitteeRequestStatus.draft]


def visibility_clause(access: RequestAccess):
    """
    شرط SQL للطلبات الظاهرة في القائمة. لازم يطابق viewer_level أدناه.
    طلب الإدارة لا يظهر للمكتب إلا بعد ما يرسله الآدمن (forwarded_at).
    """
    req = CommitteeFormationRequest
    clauses = [req.requested_by == access.user_id]
    if access.reviewed_department_ids:
        clauses.append(
            and_(
                req.dep_id.in_(access.reviewed_department_ids),
                req.status != CommitteeRequestStatus.draft,
            )
        )
    if access.view_all:
        clauses.append(
            and_(
                req.status.in_(visible_statuses(access)),
                or_(req.dep_id.is_(None), req.forwarded_at.is_not(None)),
            )
        )
    return or_(*clauses)


def viewer_level(access: RequestAccess, request: CommitteeFormationRequest) -> ViewerLevel | None:
    """
    مستوى رؤية المستخدم لهذا الطلب، أو None لو ما يحق له يشوفه.
    مقدّم طلب الإدارة لا يشوف التسلسل. ومقدّم الطلب المباشر هو الآدمن نفسه.
    """
    reached_office = request.dep_id is None or request.forwarded_at is not None
    if access.view_all and reached_office and request.status in visible_statuses(access):
        return ViewerLevel.full
    if access.reviews(request) and request.status != CommitteeRequestStatus.draft:
        return ViewerLevel.department
    if request.requested_by == access.user_id:
        return ViewerLevel.department if request.dep_id is None else ViewerLevel.requester
    return None


async def proposal_departments(db: AsyncSession, access: RequestAccess) -> list[Department]:
    """
    الإدارات اللي يقدر المستخدم يرفع طلبًا عن طريقها: إدارات دوره الحالي
    المباشرة غير المحذوفة، مرتبة بالاسم.
    """
    if not access.role_department_ids:
        return []
    result = await db.execute(
        select(Department)
        .where(Department.dep_id.in_(access.role_department_ids), Department.deleted_at.is_(None))
        .options(raiseload("*", sql_only=True))
        .order_by(Department.name)
    )
    return list(result.scalars().all())


async def resolve_department(
    db: AsyncSession, access: RequestAccess, dep_id: uuid.UUID | None
) -> uuid.UUID:
    """
    إدارة الطلب: المختارة بعد التأكد أنها من إدارات المستخدم (لا نثق بالمعرّف
    القادم من الواجهة)، أو إدارته الوحيدة لو ما اختار.
    الأخطاء: ValueError (400) — بلا إدارة، أو إدارة ليست له، أو لازم يختار.
    """
    allowed = [d.dep_id for d in await proposal_departments(db, access)]
    if not allowed:
        raise ValueError("لا يمكن رفع الطلب لأن حسابك غير مرتبط بإدارة")
    if dep_id is None:
        if len(allowed) > 1:
            raise ValueError("يُرجى اختيار الإدارة التي يُرفع الطلب عن طريقها")
        return allowed[0]
    if dep_id not in allowed:
        raise ValueError("الإدارة المختارة ليست من إداراتك")
    return dep_id


async def department_reviewer_ids(db: AsyncSession, dep_id: uuid.UUID) -> list[uuid.UUID]:
    """
    المستخدمون النشطون اللي يراجعون طلبات هذه الإدارة عبر أي من أدوارهم
    المسندة (وليس الدور الحالي فقط، مثل بقية الإشعارات). نفس قاعدة
    User.department_ids_for_scope: الدور المعيّن على الإدارة، أو دور بلا
    تعيينات والإدارة هي الأساسية للمستخدم. بلا إدارات أم أو تابعة.
    """
    assigned = (
        select(UserDepartmentRole.user_id)
        .join(Department, Department.dep_id == UserDepartmentRole.dep_id)
        .where(
            UserDepartmentRole.user_id == UserRole.user_id,
            UserDepartmentRole.role_id == UserRole.role_id,
            Department.deleted_at.is_(None),
        )
        .correlate(UserRole)
    )
    result = await db.execute(
        select(User.user_id)
        .join(UserRole, UserRole.user_id == User.user_id)
        .join(RolePermission, RolePermission.role_id == UserRole.role_id)
        .join(Permission, Permission.permission_id == RolePermission.permission_id)
        .where(
            Permission.code == DEPARTMENT_REVIEW,
            User.deleted_at.is_(None),
            User.status == "active",
            or_(
                exists(assigned.where(UserDepartmentRole.dep_id == dep_id)),
                and_(User.dep_id == dep_id, ~exists(assigned)),
            ),
        )
        .distinct()
    )
    return list(result.scalars().all())


def add_step(
    db: AsyncSession,
    access: RequestAccess,
    request_id: uuid.UUID,
    action: CommitteeRequestStepAction,
    note: str | None = None,
) -> None:
    """يضيف خطوة للتسلسل ضمن معاملة المستدعي (بلا commit)."""
    db.add(
        CommitteeRequestStep(
            request_id=request_id,
            action=action.value,
            actor_user_id=access.user_id,
            actor_role_name=access.role_name,
            note=note,
        )
    )


async def list_steps(db: AsyncSession, request_id: uuid.UUID) -> list[CommitteeRequestStep]:
    """خطوات الطلب بترتيبها، مع أعمدة الفاعل فقط. فحص الرؤية على المستدعي."""
    actor = joinedload(CommitteeRequestStep.actor)
    result = await db.execute(
        select(CommitteeRequestStep)
        .where(CommitteeRequestStep.request_id == request_id)
        .options(actor, actor.raiseload("*", sql_only=True))
        .order_by(CommitteeRequestStep.seq)
    )
    return list(result.scalars().all())
