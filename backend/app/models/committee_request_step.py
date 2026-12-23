"""
الهدف:
تسلسل طلب تشكيل اللجنة (migration 0057 — قرار 2026-12-23): من أرسل الطلب، ولمن،
ومتى، وملاحظته. يظهر للآدمن والمكتب التنفيذي والرئيس التنفيذي.

قواعد العمل:
- للإضافة فقط: trigger القاعدة يمنع التعديل والحذف.
- لا يُعرض لمقدّم الطلب (يُفرض بطبقة الخدمة).
- الملاحظة اختيارية عند الإرسال، وإلزامية (سبب) عند الإرجاع والرفض.
"""

import enum
import uuid
from datetime import datetime

from sqlalchemy import BigInteger, DateTime, ForeignKey, Identity, String, Text, func
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base


class CommitteeRequestStepAction(str, enum.Enum):
    """أنواع الخطوات — تطابق قيد chk_committee_request_steps_action بالقاعدة."""

    sent_to_department = "sent_to_department"
    sent_to_office = "sent_to_office"
    returned_to_requester = "returned_to_requester"
    returned_to_department = "returned_to_department"
    escalated = "escalated"
    returned_to_office = "returned_to_office"
    approved = "approved"
    rejected = "rejected"


class CommitteeRequestStep(Base):
    """خطوة واحدة في تسلسل الطلب. actor_role_name = صفة الفاعل وقت الخطوة (نص ثابت)."""

    __tablename__ = "committee_request_steps"

    step_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, server_default=func.gen_random_uuid()
    )
    # ترتيب الخطوات (يولّده الخادم) — أدق من الوقت لو تساوى.
    seq: Mapped[int] = mapped_column(BigInteger, Identity(always=True), nullable=False)
    request_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("committee_formation_requests.request_id", ondelete="CASCADE"),
        nullable=False,
    )
    action: Mapped[str] = mapped_column(String(30), nullable=False)
    actor_user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.user_id", ondelete="RESTRICT"), nullable=False
    )
    actor_role_name: Mapped[str | None] = mapped_column(String(150), nullable=True)
    note: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )

    # lazy="raise_on_sql": يُحمَّل صراحةً فقط عند عرض التسلسل.
    actor: Mapped["User"] = relationship(  # noqa: F821
        foreign_keys=[actor_user_id], lazy="raise_on_sql"
    )
