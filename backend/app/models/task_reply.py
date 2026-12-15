"""
الهدف:
نماذج محادثة المهمة (migration 0055 — طلب صاحب المشروع 2026-12-13): ردود بين
رئيس اللجنة وأمين سرها والمكلّف بالمهمة، ومرفقات الردود.

المحادثة مربوطة بالشخص المكلّف (قرار صاحب المشروع 2026-12-14): assignee_user_id
يحدد محادثة أي مكلّف. الكتابة في محادثة المكلّف الحالي فقط (trigger القاعدة)،
ورجوع المهمة لنفس الشخص يرجّع محادثته القديمة.

قواعد القاعدة (راجعي رأس 0055):
- الرد نص أو مرفق أو الاثنين؛ تعديل النص أو حذفه حذفًا ناعمًا خلال 10 دقائق فقط،
  وعلى مهمة غير مكتملة. edited_at وdeleted_at يضبطهما trigger القاعدة.
- المرفقات ما تنعدّل ولا تنحذف، ومرفق الرد لازم يكون من نفس المهمة.
"""

import uuid
from datetime import datetime

from sqlalchemy import BigInteger, DateTime, FetchedValue, ForeignKey, ForeignKeyConstraint, String, Text, func
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class TaskReply(Base):
    """رد في محادثة المهمة. body فارغ مسموح إذا معه مرفق. deleted_at = حذف ناعم."""

    __tablename__ = "task_replies"
    __mapper_args__ = {"eager_defaults": True}

    reply_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, server_default=func.gen_random_uuid()
    )
    task_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("tasks.task_id", ondelete="CASCADE"), nullable=False
    )
    # صاحب المحادثة: المكلّف بالمهمة وقت كتابة الرد (لا يتغير بعد الإدخال).
    assignee_user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.user_id", ondelete="RESTRICT"), nullable=False
    )
    body: Mapped[str | None] = mapped_column(Text, nullable=True)
    author_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.user_id", ondelete="RESTRICT"), nullable=False
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    # يضبطهما trigger القاعدة (task_reply_guard)؛ الخدمة ترسل أي قيمة غير فارغة لـ deleted_at.
    edited_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True, server_onupdate=FetchedValue()
    )
    deleted_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True, server_onupdate=FetchedValue()
    )


class TaskReplyAttachment(Base):
    """مرفق رد في محادثة المهمة (لا يظهر في مكتبة الوثائق)."""

    __tablename__ = "task_reply_attachments"
    __table_args__ = (
        ForeignKeyConstraint(
            ["reply_id", "task_id"],
            ["task_replies.reply_id", "task_replies.task_id"],
            ondelete="CASCADE",
            name="task_reply_attachments_reply_fk",
        ),
    )

    attachment_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, server_default=func.gen_random_uuid()
    )
    task_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    reply_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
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
