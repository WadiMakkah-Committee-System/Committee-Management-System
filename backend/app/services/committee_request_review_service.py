"""
الهدف:
إجراءات الآدمن على طلب التشكيل المرفوع من مستخدم في إدارته (قرار 2026-12-23):
الإرسال للمكتب التنفيذي (أو إنشاء اللجنة الدائمة)، والإرجاع لمقدّم الطلب.
تعديل الطلب نفسه يمر بـcommittee_service.update_request.

قواعد العمل:
- الإجراءات لآدمن إدارة الطلب فقط، والطلب "لدى مدير الإدارة".
- أول آدمن يتصرف يكفي: الصف يُقفل، والثاني يستلم 409.
"""

import uuid
from datetime import datetime, timezone

from sqlalchemy.ext.asyncio import AsyncSession

from app.models.committee_request import (
    CommitteeDurationType,
    CommitteeFormationRequest,
    CommitteeRequestStatus,
)
from app.models.committee_request_step import CommitteeRequestStepAction
from app.models.user import User
from app.services import audit_service, committee_service
from app.services import committee_request_flow as flow


async def _load_for_review(
    db: AsyncSession, access: flow.RequestAccess, request_id: uuid.UUID
) -> CommitteeFormationRequest:
    """
    يحمّل الطلب مقفولًا ويتأكد أن المستخدم آدمن إدارته وأنه ما زال عنده.
    الأخطاء: 404 غير موجود، 403 ليس آدمن إدارته، 409 تمت معالجته.
    """
    request = await committee_service._get_request_or_raise(db, request_id, lock=True)
    if not access.reviews(request):
        raise committee_service.CommitteeRequestForbiddenError(
            "هذا الإجراء متاح فقط لمدير الإدارة التي رُفع الطلب عن طريقها"
        )
    if request.status != CommitteeRequestStatus.department_review:
        raise committee_service.CommitteeRequestInvalidTransitionError(
            "الطلب ليس لدى مدير الإدارة حاليًا، وقد تمت معالجته"
        )
    return request


async def forward_request(
    db: AsyncSession, *, actor: User, request_id: uuid.UUID, note: str | None
) -> CommitteeFormationRequest:
    """
    موافقة الآدمن. المؤقتة: ← submitted (المكتب التنفيذي). الدائمة: ← approved
    وتُنشأ اللجنة مباشرة، مثل الدائمة اللي ينشئها الآدمن بنفسه (قرار 2026-12-03).
    التأثيرات الجانبية: يحدّث الطلب، ويضيف خطوة وسجل تدقيق، وقد ينشئ اللجنة.
    """
    access = flow.RequestAccess.of(actor)
    request = await _load_for_review(db, access, request_id)

    is_permanent = request.duration_type == CommitteeDurationType.permanent
    request.forwarded_by = access.user_id
    request.forwarded_at = datetime.now(timezone.utc)
    request.return_reason = None
    request.status = (
        CommitteeRequestStatus.approved if is_permanent else CommitteeRequestStatus.submitted
    )
    if is_permanent:
        await committee_service._create_committee_from_request(db, request)

    step = CommitteeRequestStepAction.approved if is_permanent else CommitteeRequestStepAction.sent_to_office
    flow.add_step(db, access, request_id, step, note)
    metadata = {
        "from_status": CommitteeRequestStatus.department_review.value,
        "to_status": request.status.value,
    }
    if is_permanent:
        metadata["direct_permanent"] = True
    await audit_service.log_action(
        db,
        actor_user_id=access.user_id,
        action_type="approve" if is_permanent else "forward",
        target_type="committee_formation_request",
        target_id=request_id,
        metadata=metadata,
    )
    return await committee_service._finish(db, request_id)


async def return_to_requester(
    db: AsyncSession, *, actor: User, request_id: uuid.UUID, return_reason: str
) -> CommitteeFormationRequest:
    """department_review → returned بسبب إلزامي. مقدّم الطلب يعدّل ويعيد الإرسال للآدمن."""
    access = flow.RequestAccess.of(actor)
    request = await _load_for_review(db, access, request_id)

    request.status = CommitteeRequestStatus.returned
    request.return_reason = return_reason
    flow.add_step(
        db, access, request_id, CommitteeRequestStepAction.returned_to_requester, return_reason
    )
    await audit_service.log_action(
        db,
        actor_user_id=access.user_id,
        action_type="returned",
        target_type="committee_formation_request",
        target_id=request_id,
        metadata={"direction": "department_to_requester", "return_reason": return_reason},
    )
    return await committee_service._finish(db, request_id)
