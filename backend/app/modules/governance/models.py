"""
الهدف:
نماذج بيانات وحدة الحوكمة: الجهات ومسارات الإسناد (المرحلة 1)، ومهام الجهات
وردودها ومرفقاتها ومسارها (المرحلة 2).

المسؤولية:
- GovEntity: جهة يمكن الإسناد منها أو إليها (لجنة دائمة / شخص / إدارة).
- GovRoutingRule: مسار مسموح من جهة إلى جهة، باتجاه واحد.

قواعد العمل (مطبّقة في القاعدة أيضًا — migrations/g0001):
- الجهة تشير لهدف واحد يطابق نوعها، واللجنة/الإدارة لا تتكرر كجهة.
- لا مسار من الجهة لنفسها، ولا تكرار لنفس الزوج (من، إلى).
- المفاتيح الأجنبية من الوحدة إلى النواة فقط.
"""

import enum
import uuid
from datetime import datetime

from datetime import date

from sqlalchemy import BigInteger, Boolean, Date, DateTime, ForeignKey, String, Text, func
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base


class GovEntityType(str, enum.Enum):
    """نوع الجهة: لجنة دائمة، أو شخص بعينه، أو إدارة."""

    committee = "committee"
    user = "user"
    department = "department"


class GovEntity(Base):
    __tablename__ = "gov_entities"

    entity_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, server_default=func.gen_random_uuid()
    )
    # نص (وليس ENUM بالقاعدة) مع CHECK — نفس فلسفة النواة لسهولة الإضافة لاحقًا.
    entity_type: Mapped[str] = mapped_column(String(20), nullable=False)
    name_ar: Mapped[str] = mapped_column(String(200), nullable=False)
    committee_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("committees.committee_id", ondelete="RESTRICT"), nullable=True
    )
    user_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.user_id", ondelete="RESTRICT"), nullable=True
    )
    department_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("departments.dep_id", ondelete="RESTRICT"), nullable=True
    )
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default="true")
    created_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.user_id", ondelete="SET NULL"), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(), onupdate=func.now()
    )

    @property
    def target_id(self) -> uuid.UUID | None:
        """معرّف الهدف حسب النوع (لجنة أو مستخدم أو إدارة)."""
        return self.committee_id or self.user_id or self.department_id


class GovRoutingRule(Base):
    __tablename__ = "gov_routing_rules"

    rule_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, server_default=func.gen_random_uuid()
    )
    from_entity_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("gov_entities.entity_id", ondelete="CASCADE"), nullable=False
    )
    to_entity_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("gov_entities.entity_id", ondelete="CASCADE"), nullable=False
    )
    allow_task: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default="true")
    allow_decision: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default="true")
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default="true")
    created_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.user_id", ondelete="SET NULL"), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(), onupdate=func.now()
    )

    from_entity: Mapped[GovEntity] = relationship(foreign_keys=[from_entity_id], lazy="joined")
    to_entity: Mapped[GovEntity] = relationship(foreign_keys=[to_entity_id], lazy="joined")


# ------------------------------------------------------------ المرحلة 2


class GovTaskStatus(str, enum.Enum):
    """نفس حالات مهام النواة تمامًا، لتجربة موحدة للمستخدم."""

    todo = "todo"
    in_progress = "in_progress"
    on_hold = "on_hold"
    completed = "completed"


class GovTaskPriority(str, enum.Enum):
    low = "low"
    medium = "medium"
    high = "high"


class GovEntityTask(Base):
    """
    مهمة مسندة من لجنة (from_entity) إلى جهة (to_entity).
    منفصلة تمامًا عن جدول tasks في النواة — حذف الوحدة لا يترك فيه أي أثر.
    """

    __tablename__ = "gov_entity_tasks"

    task_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, server_default=func.gen_random_uuid()
    )
    from_entity_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("gov_entities.entity_id", ondelete="RESTRICT"), nullable=False
    )
    to_entity_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("gov_entities.entity_id", ondelete="RESTRICT"), nullable=False
    )
    title: Mapped[str] = mapped_column(String(255), nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    priority: Mapped[str] = mapped_column(String(10), nullable=False, server_default="medium")
    status: Mapped[str] = mapped_column(String(20), nullable=False, server_default="todo")
    start_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    end_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    created_by: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.user_id", ondelete="RESTRICT"), nullable=False
    )
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(), onupdate=func.now()
    )

    from_entity: Mapped[GovEntity] = relationship(foreign_keys=[from_entity_id], lazy="joined")
    to_entity: Mapped[GovEntity] = relationship(foreign_keys=[to_entity_id], lazy="joined")


class GovTaskReply(Base):
    __tablename__ = "gov_task_replies"

    reply_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, server_default=func.gen_random_uuid()
    )
    task_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("gov_entity_tasks.task_id", ondelete="CASCADE"), nullable=False
    )
    body: Mapped[str] = mapped_column(Text, nullable=False)
    author_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.user_id", ondelete="RESTRICT"), nullable=False
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class GovTaskAttachment(Base):
    __tablename__ = "gov_task_attachments"

    attachment_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, server_default=func.gen_random_uuid()
    )
    task_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("gov_entity_tasks.task_id", ondelete="CASCADE"), nullable=False
    )
    reply_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("gov_task_replies.reply_id", ondelete="CASCADE"), nullable=True
    )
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


class GovTaskEvent(Base):
    """سطر في مسار المهمة: created / status_changed / replied / attachment_added."""

    __tablename__ = "gov_task_events"

    event_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, server_default=func.gen_random_uuid()
    )
    task_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("gov_entity_tasks.task_id", ondelete="CASCADE"), nullable=False
    )
    event_type: Mapped[str] = mapped_column(String(30), nullable=False)
    actor_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.user_id", ondelete="SET NULL"), nullable=True
    )
    details: Mapped[dict] = mapped_column(JSONB, nullable=False, server_default="{}")
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


# ------------------------------------------------------------ المرحلة 3


class GovDecisionReferral(Base):
    """
    إحالة قرار معتمد (من جدول decisions في النواة) إلى جهة — للاطلاع فقط.
    لا تعدّل القرار ولا تُنشئ تصويتًا ولا ردودًا. نفس القرار لا يُحال لنفس الجهة مرتين.
    """

    __tablename__ = "gov_decision_referrals"

    referral_id: Mapped[uuid.UUID] = mapped_column(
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
    created_by: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.user_id", ondelete="RESTRICT"), nullable=False
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )

    from_entity: Mapped[GovEntity] = relationship(foreign_keys=[from_entity_id], lazy="joined")
    to_entity: Mapped[GovEntity] = relationship(foreign_keys=[to_entity_id], lazy="joined")


class GovReferralAttachment(Base):
    __tablename__ = "gov_referral_attachments"

    attachment_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, server_default=func.gen_random_uuid()
    )
    referral_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("gov_decision_referrals.referral_id", ondelete="CASCADE"), nullable=False
    )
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
