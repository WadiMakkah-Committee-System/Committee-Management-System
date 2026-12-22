"""
الهدف:
نماذج بيانات وحدة العقود (الجداول في migrations/c0001_contracts.sql، وجدول القوالب في c0002_templates.sql).

ملاحظات:
- دورة الحالة وثبات السجلات يفرضها trigger في القاعدة أيضًا.
- العلاقات lazy="raise": التحميل صريح في services.py، فلا استعلامات مخفية.
- الحالة "approved" هنا تقابل "approved_demo" في الواجهة (serializers.py).
"""

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import DateTime, ForeignKey, Integer, Sequence, String, Text, func
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base

#: تسلسل الأرقام المرجعية (تنشئه المهاجرة).
reference_seq = Sequence("ctr_reference_seq")


def _pk() -> Any:
    return mapped_column(UUID(as_uuid=True), primary_key=True, server_default=func.gen_random_uuid())


def _user_fk(*, nullable: bool = False) -> Any:
    return mapped_column(UUID(as_uuid=True), ForeignKey("users.user_id", ondelete="RESTRICT"), nullable=nullable)


def _contract_fk(*, primary_key: bool = False) -> Any:
    return mapped_column(
        UUID(as_uuid=True),
        ForeignKey("ctr_contracts.contract_id", ondelete="CASCADE"),
        nullable=False,
        primary_key=primary_key,
    )


def _now_column() -> Any:
    return mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())


class CtrContract(Base):
    """العقد: حالته وصاحبه وإدارته وبيانات نموذجه."""

    __tablename__ = "ctr_contracts"

    contract_id: Mapped[uuid.UUID] = _pk()
    reference: Mapped[str] = mapped_column(String(40), nullable=False, unique=True)
    template_id: Mapped[str] = mapped_column(String(100), nullable=False)
    template_version: Mapped[str] = mapped_column(String(60), nullable=False)
    category: Mapped[str] = mapped_column(String(20), nullable=False)
    title: Mapped[str] = mapped_column(String(500), nullable=False, server_default="")
    status: Mapped[str] = mapped_column(String(20), nullable=False, server_default="draft")
    submission_round: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
    version: Mapped[int] = mapped_column(Integer, nullable=False, server_default="1")
    owner_id: Mapped[uuid.UUID] = _user_fk()
    department_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("departments.dep_id", ondelete="RESTRICT"), nullable=True
    )
    data: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)
    findings: Mapped[list[dict[str, Any]]] = mapped_column(JSONB, nullable=False)
    review_runs: Mapped[list[dict[str, Any]]] = mapped_column(JSONB, nullable=False)
    submitted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = _now_column()
    updated_at: Mapped[datetime] = _now_column()

    clauses: Mapped[list["CtrClause"]] = relationship(
        order_by="[CtrClause.position, CtrClause.clause_key]",
        cascade="all, delete-orphan",
        passive_deletes=True,
        lazy="raise",
    )
    comments: Mapped[list["CtrComment"]] = relationship(
        order_by="[CtrComment.created_at, CtrComment.comment_id]", passive_deletes=True, lazy="raise"
    )
    decisions: Mapped[list["CtrDecision"]] = relationship(
        order_by="CtrDecision.round", passive_deletes=True, lazy="raise"
    )
    versions: Mapped[list["CtrVersion"]] = relationship(
        order_by="CtrVersion.created_at", passive_deletes=True, lazy="raise"
    )
    events: Mapped[list["CtrEvent"]] = relationship(
        order_by="[CtrEvent.created_at, CtrEvent.event_id]", passive_deletes=True, lazy="raise"
    )


class CtrClause(Base):
    """بند في العقد، ومعه تعديل المراجع إن وُجد (أعمدة reviewer_* الخمسة معًا أو كلها فارغة)."""

    __tablename__ = "ctr_clauses"

    contract_id: Mapped[uuid.UUID] = _contract_fk(primary_key=True)
    clause_key: Mapped[str] = mapped_column(String(100), primary_key=True)
    definition_key: Mapped[str | None] = mapped_column(String(100), nullable=True)
    title: Mapped[str] = mapped_column(Text, nullable=False)
    kind: Mapped[str] = mapped_column(String(20), nullable=False)
    body: Mapped[str] = mapped_column(Text, nullable=False)
    original_body: Mapped[str] = mapped_column(Text, nullable=False)
    selected_alternative_id: Mapped[str | None] = mapped_column(String(100), nullable=True)
    position: Mapped[int] = mapped_column(Integer, nullable=False)
    after_clause_key: Mapped[str | None] = mapped_column(String(100), nullable=True)
    updated_at: Mapped[datetime] = _now_column()
    reviewer_body: Mapped[str | None] = mapped_column(Text, nullable=True)
    reviewer_previous_body: Mapped[str | None] = mapped_column(Text, nullable=True)
    reviewer_edited_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    reviewer_round: Mapped[int | None] = mapped_column(Integer, nullable=True)
    reviewer_id: Mapped[uuid.UUID | None] = _user_fk(nullable=True)


class CtrComment(Base):
    """ملاحظة المراجع على العقد كله أو على بند."""

    __tablename__ = "ctr_comments"

    comment_id: Mapped[uuid.UUID] = _pk()
    contract_id: Mapped[uuid.UUID] = _contract_fk()
    scope: Mapped[str] = mapped_column(String(10), nullable=False)
    clause_key: Mapped[str | None] = mapped_column(String(100), nullable=True)
    round: Mapped[int] = mapped_column(Integer, nullable=False)
    body: Mapped[str] = mapped_column(Text, nullable=False)
    author_id: Mapped[uuid.UUID] = _user_fk()
    created_at: Mapped[datetime] = _now_column()
    status: Mapped[str] = mapped_column(String(10), nullable=False, server_default="open")
    addressed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    replies: Mapped[list["CtrCommentReply"]] = relationship(
        order_by="[CtrCommentReply.created_at, CtrCommentReply.reply_id]", passive_deletes=True, lazy="raise"
    )


class CtrCommentReply(Base):
    """رد معدّ العقد على ملاحظة (ثابت بعد الحفظ)."""

    __tablename__ = "ctr_comment_replies"

    reply_id: Mapped[uuid.UUID] = _pk()
    comment_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("ctr_comments.comment_id", ondelete="CASCADE"), nullable=False
    )
    body: Mapped[str] = mapped_column(Text, nullable=False)
    author_id: Mapped[uuid.UUID] = _user_fk()
    created_at: Mapped[datetime] = _now_column()


class CtrDecision(Base):
    """قرار المراجعة: إعادة أو اعتماد، واحد لكل جولة (ثابت بعد الحفظ)."""

    __tablename__ = "ctr_decisions"

    decision_id: Mapped[uuid.UUID] = _pk()
    contract_id: Mapped[uuid.UUID] = _contract_fk()
    kind: Mapped[str] = mapped_column(String(10), nullable=False)
    round: Mapped[int] = mapped_column(Integer, nullable=False)
    reason: Mapped[str] = mapped_column(Text, nullable=False, server_default="")
    acknowledged_high_findings: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
    author_id: Mapped[uuid.UUID] = _user_fk()
    created_at: Mapped[datetime] = _now_column()


class CtrVersion(Base):
    """نسخة ثابتة من العقد وقت الرفع أو الاعتماد."""

    __tablename__ = "ctr_versions"

    version_id: Mapped[uuid.UUID] = _pk()
    contract_id: Mapped[uuid.UUID] = _contract_fk()
    round: Mapped[int] = mapped_column(Integer, nullable=False)
    reason: Mapped[str] = mapped_column(String(10), nullable=False)
    data: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)
    clauses: Mapped[list[dict[str, Any]]] = mapped_column(JSONB, nullable=False)
    created_at: Mapped[datetime] = _now_column()


class CtrEvent(Base):
    """سطر في سجل العقد (ثابت بعد الحفظ)."""

    __tablename__ = "ctr_events"

    event_id: Mapped[uuid.UUID] = _pk()
    contract_id: Mapped[uuid.UUID] = _contract_fk()
    event_type: Mapped[str] = mapped_column(String(30), nullable=False)
    message: Mapped[str] = mapped_column(Text, nullable=False)
    actor_id: Mapped[uuid.UUID] = _user_fk()
    created_at: Mapped[datetime] = _now_column()


class CtrTemplate(Base):
    """إصدار واحد من قالب جهّزه المراجع القانوني من ملف Word. المعتمد ثابت (trigger في القاعدة)."""

    __tablename__ = "ctr_templates"

    template_row_id: Mapped[uuid.UUID] = _pk()
    template_key: Mapped[str] = mapped_column(String(100), nullable=False)
    version: Mapped[int] = mapped_column(Integer, nullable=False)
    status: Mapped[str] = mapped_column(String(10), nullable=False, server_default="draft")
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    group_key: Mapped[str] = mapped_column(String(10), nullable=False)
    document: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)
    source: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)
    source_sha256: Mapped[str | None] = mapped_column(String(64), nullable=True)
    file_name: Mapped[str] = mapped_column(String(255), nullable=False)
    file_sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    revision: Mapped[int] = mapped_column(Integer, nullable=False, server_default="1")
    created_by: Mapped[uuid.UUID] = _user_fk()
    created_at: Mapped[datetime] = _now_column()
    updated_by: Mapped[uuid.UUID] = _user_fk()
    updated_at: Mapped[datetime] = _now_column()
    published_by: Mapped[uuid.UUID | None] = _user_fk(nullable=True)
    published_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
