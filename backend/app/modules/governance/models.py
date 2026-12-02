"""
الهدف:
نماذج بيانات وحدة الحوكمة (المرحلة 1): الجهات ومسارات الإسناد.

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

from sqlalchemy import Boolean, DateTime, ForeignKey, String, func
from sqlalchemy.dialects.postgresql import UUID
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
