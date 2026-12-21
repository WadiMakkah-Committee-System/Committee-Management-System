"""
الهدف:
صلاحيات العقود ونطاقاتها — النقطة الوحيدة التي تقرر من يرى العقد ومن يعدّله ومن يراجعه.

القواعد (الخطة 5):
- contracts.access: شرط لكل المسارات، ولا يكفي وحده.
- contracts.create: إنشاء العقود، وتعديل المسودات والمعادة ورفعها.
- contracts.review: عرض العقود المرفوعة (ليست المسودات)، والتعليق والإعادة والاعتماد.
- contracts.manage: عرض كل العقود (عرض فقط).

النطاق لكل صلاحية على حدة:
- own: العقود التي أنشأها المستخدم.
- department / department_tree: ومعها عقود إدارته (وما تحتها). إدارة العقد هي
  إدارة من أنشأه وقت الإنشاء.
- all: كل العقود.
"""

import uuid
from dataclasses import dataclass

from sqlalchemy import ColumnElement, and_, false, or_, true

from app.models.user import User
from app.modules.contracts.models import CtrContract

ACCESS = "contracts.access"
CREATE = "contracts.create"
REVIEW = "contracts.review"
MANAGE = "contracts.manage"


@dataclass(frozen=True)
class Reach:
    """مدى صلاحية واحدة. granted = يملك الصلاحية؛ everything = نطاقها كل العقود."""

    user_id: uuid.UUID
    granted: bool
    everything: bool
    departments: frozenset[uuid.UUID]

    def covers(self, contract: CtrContract) -> bool:
        if not self.granted:
            return False
        return self.everything or contract.owner_id == self.user_id or contract.department_id in self.departments

    def sql(self) -> ColumnElement[bool]:
        """نفس covers كشرط SQL لقائمة العقود."""
        if not self.granted:
            return false()
        if self.everything:
            return true()
        mine = CtrContract.owner_id == self.user_id
        if not self.departments:
            return mine
        return or_(mine, CtrContract.department_id.in_(self.departments))


@dataclass(frozen=True)
class ContractAccess:
    """صلاحيات مستخدم على العقود، محسوبة مرة واحدة لكل طلب من دوره الحالي."""

    user_id: uuid.UUID
    home_department_id: uuid.UUID | None
    create: Reach
    review: Reach
    manage: Reach

    def can_edit(self, contract: CtrContract) -> bool:
        return self.create.covers(contract)

    def can_review(self, contract: CtrContract) -> bool:
        return contract.status != "draft" and self.review.covers(contract)

    def can_view(self, contract: CtrContract) -> bool:
        return self.can_edit(contract) or self.can_review(contract) or self.manage.covers(contract)

    def visible(self) -> ColumnElement[bool]:
        """نفس can_view كشرط SQL."""
        return or_(self.create.sql(), self.manage.sql(), and_(CtrContract.status != "draft", self.review.sql()))


def _reach(user: User, code: str) -> Reach:
    scope = user.scope_for(code)
    return Reach(
        user_id=user.user_id,
        granted=scope is not None,
        everything=scope == "all",
        departments=frozenset(user.department_ids_for_scope(scope)),
    )


def _home_department(user: User) -> uuid.UUID | None:
    """إدارة العقد الجديد: الأساسية إن كان الدور الحالي يشملها، وإلا إدارة هذا الدور."""
    departments = user.department_ids_for_scope("department")
    if not departments or user.dep_id in departments:
        return user.dep_id
    return min(departments, key=str)


def access_for(user: User) -> ContractAccess:
    return ContractAccess(
        user_id=user.user_id,
        home_department_id=_home_department(user),
        create=_reach(user, CREATE),
        review=_reach(user, REVIEW),
        manage=_reach(user, MANAGE),
    )
