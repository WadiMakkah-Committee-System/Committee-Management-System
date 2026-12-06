"""
الهدف:
نماذج بيانات إسناد القرارات وتعميمها في وحدة الحوكمة — تطابق
migrations/g0004_decision_assignments.sql. مرجع المتطلبات:
claude/decision_assignments_spec.md (مشروع "ادارة اللجان").

المسؤولية:
- GovDecisionAssignment: إسناد قرار معتمد (من جدول decisions في النواة) من لجنته إلى جهة.
- GovDecisionAssignmentReply / Attachment / Event: المحادثة والمرفقات ومسار الإسناد.
- GovDecisionShare: "تعميم قرار" على عضو من لجنة القرار (للاطلاع فقط).

قواعد العمل (مفروضة في القاعدة أيضًا — راجعي g0004):
- القرار معتمد وغير محذوف، والجهة المُسنِدة لجنة القرار نفسها، ولا تكرار (قرار، جهة).
- بعد الإرسال تتغير الحالة فقط. الرد يتعدّل أو ينحذف (حذف ناعم) خلال 10 دقائق.
- القيم اللي يضبطها الـ trigger (updated_at، edited_at، deleted_at) تُقرأ من الخادم بعد الحفظ.
"""

import uuid
from datetime import datetime

from sqlalchemy import BigInteger, DateTime, FetchedValue, ForeignKey, ForeignKeyConstraint, String, Text, func
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base
from app.modules.governance.models import GovEntity

#: مهلة تعديل الرد وحذفه (مثل الواتساب) — نفس القيمة في trigger القاعدة (g0004).
REPLY_EDIT_WINDOW_MINUTES = 10


class GovDecisionAssignment(Base):
    """إسناد قرار لجهة. الحالة: todo / in_progress / on_hold / completed (نفس المهام)."""

    __tablename__ = "gov_decision_assignments"
    __mapper_args__ = {"eager_defaults": True}

    assignment_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, server_default=func.gen_random_uuid()
    )
    decision_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("decisions.decision_id", ondelete="RESTRICT"), nullable=False
    )
    from_entity_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("gov_entities.entity_id", ondelete="RESTRICT"), nullable=False
    )
    to_entity_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("gov_entities.entity_id", ondelete="RESTRICT"), nullable=False
    )
    note: Mapped[str | None] = mapped_column(Text, nullable=True)
    status: Mapped[str] = mapped_column(String(20), nullable=False, server_default="todo")
    created_by: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.user_id", ondelete="RESTRICT"), nullable=False
    )
    # صفة المرسل في لجنته وقت الإرسال (مثل "أمين السر"). ثابتة بعد الإرسال.
    sender_role: Mapped[str | None] = mapped_column(String(100), nullable=True)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    # يضبطه trigger القاعدة عند أي تعديل (gov_dec_asg_guard_update).
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(), server_onupdate=FetchedValue()
    )

    from_entity: Mapped[GovEntity] = relationship(foreign_keys=[from_entity_id], lazy="joined")
    to_entity: Mapped[GovEntity] = relationship(foreign_keys=[to_entity_id], lazy="joined")


class GovDecisionAssignmentReply(Base):
    """رد في محادثة الإسناد. body فارغ مسموح إذا معه مرفق. deleted_at = حذف ناعم."""

    __tablename__ = "gov_decision_assignment_replies"
    __mapper_args__ = {"eager_defaults": True}

    reply_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, server_default=func.gen_random_uuid()
    )
    assignment_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("gov_decision_assignments.assignment_id", ondelete="CASCADE"),
        nullable=False,
    )
    body: Mapped[str | None] = mapped_column(Text, nullable=True)
    author_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.user_id", ondelete="RESTRICT"), nullable=False
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    # يضبطهما trigger القاعدة (gov_dec_asg_reply_guard)؛ الخدمة ترسل أي قيمة غير فارغة لـ deleted_at.
    edited_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True, server_onupdate=FetchedValue()
    )
    deleted_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True, server_onupdate=FetchedValue()
    )


class GovDecisionAssignmentAttachment(Base):
    """مرفق الإسناد (reply_id فارغ) أو مرفق رد. storage_path مشترك بين إسنادات العملية الواحدة."""

    __tablename__ = "gov_decision_assignment_attachments"
    __table_args__ = (
        ForeignKeyConstraint(
            ["reply_id", "assignment_id"],
            ["gov_decision_assignment_replies.reply_id", "gov_decision_assignment_replies.assignment_id"],
            ondelete="CASCADE",
            name="gov_dec_asg_att_reply_same_asg",
        ),
    )

    attachment_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, server_default=func.gen_random_uuid()
    )
    assignment_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("gov_decision_assignments.assignment_id", ondelete="CASCADE"),
        nullable=False,
    )
    reply_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), nullable=True)
    file_name: Mapped[str] = mapped_column(String(255), nullable=False)
    mime_type: Mapped[str] = mapped_column(String(150), nullable=False)
    size_bytes: Mapped[int] = mapped_column(BigInteger, nullable=False)
    storage_path: Mapped[str] = mapped_column(String(500), nullable=False)
    uploaded_by: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.user_id", ondelete="RESTRICT"), nullable=False
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class GovDecisionAssignmentEvent(Base):
    """سطر في مسار الإسناد: created / status_changed / replied / reply_edited / reply_deleted / attachment_added."""

    __tablename__ = "gov_decision_assignment_events"

    event_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, server_default=func.gen_random_uuid()
    )
    assignment_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("gov_decision_assignments.assignment_id", ondelete="CASCADE"),
        nullable=False,
    )
    event_type: Mapped[str] = mapped_column(String(30), nullable=False)
    actor_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.user_id", ondelete="SET NULL"), nullable=True
    )
    details: Mapped[dict] = mapped_column(JSONB, nullable=False, server_default="{}")
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class GovDecisionShare(Base):
    """تعميم قرار معتمد على عضو من لجنة القرار — للاطلاع فقط."""

    __tablename__ = "gov_decision_shares"

    share_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, server_default=func.gen_random_uuid()
    )
    decision_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("decisions.decision_id", ondelete="RESTRICT"), nullable=False
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.user_id", ondelete="RESTRICT"), nullable=False
    )
    shared_by: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.user_id", ondelete="RESTRICT"), nullable=False
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
