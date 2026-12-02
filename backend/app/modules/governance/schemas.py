"""
الهدف:
أشكال البيانات (Pydantic) لواجهات وحدة الحوكمة — المرحلة 1.

قواعد Validation الأساسية هنا (الشكل فقط)؛ قواعد العمل (مثل: اللجنة
دائمة، الهدف موجود ونشط) في services.py.
"""

import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.modules.governance.models import GovEntityType


class GovEntityCreate(BaseModel):
    """
    إنشاء جهة. المطلوب: النوع + معرّف الهدف المطابق له فقط.
    name_ar اختياري: الافتراضي اسم اللجنة/الشخص/الإدارة نفسه.
    """

    entity_type: GovEntityType
    committee_id: uuid.UUID | None = None
    user_id: uuid.UUID | None = None
    department_id: uuid.UUID | None = None
    name_ar: str | None = Field(default=None, min_length=2, max_length=200)

    @model_validator(mode="after")
    def _one_target_matching_type(self) -> "GovEntityCreate":
        targets = {
            GovEntityType.committee: self.committee_id,
            GovEntityType.user: self.user_id,
            GovEntityType.department: self.department_id,
        }
        if targets[self.entity_type] is None:
            raise ValueError("يجب تحديد الهدف المطابق لنوع الجهة")
        if sum(v is not None for v in targets.values()) != 1:
            raise ValueError("الجهة تشير لهدف واحد فقط")
        return self


class GovEntityUpdate(BaseModel):
    """تعديل جهة: الاسم، أو التفعيل، أو تغيير الشخص (لجهة من نوع شخص فقط — مثل تغيّر الرئيس التنفيذي)."""

    name_ar: str | None = Field(default=None, min_length=2, max_length=200)
    is_active: bool | None = None
    user_id: uuid.UUID | None = None


class GovEntityOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    entity_id: uuid.UUID
    entity_type: GovEntityType
    name_ar: str
    committee_id: uuid.UUID | None
    user_id: uuid.UUID | None
    department_id: uuid.UUID | None
    is_active: bool
    created_at: datetime


class GovRoutingRuleCreate(BaseModel):
    from_entity_id: uuid.UUID
    to_entity_id: uuid.UUID
    allow_task: bool = True
    allow_decision: bool = True

    @model_validator(mode="after")
    def _valid_pair(self) -> "GovRoutingRuleCreate":
        if self.from_entity_id == self.to_entity_id:
            raise ValueError("لا يمكن أن يكون المسار من الجهة إلى نفسها")
        if not (self.allow_task or self.allow_decision):
            raise ValueError("المسار يجب أن يسمح بالمهام أو القرارات على الأقل")
        return self


class GovRoutingRuleUpdate(BaseModel):
    allow_task: bool | None = None
    allow_decision: bool | None = None
    is_active: bool | None = None


class GovEntityBrief(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    entity_id: uuid.UUID
    entity_type: GovEntityType
    name_ar: str


class GovRoutingRuleOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    rule_id: uuid.UUID
    from_entity: GovEntityBrief
    to_entity: GovEntityBrief
    allow_task: bool
    allow_decision: bool
    is_active: bool
    created_at: datetime
