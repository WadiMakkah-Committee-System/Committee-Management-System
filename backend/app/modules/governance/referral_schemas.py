"""
الهدف:
أشكال البيانات (Pydantic) لإحالة القرارات المعتمدة — المرحلة 3.
Validation الشكل هنا فقط؛ قواعد العمل في referral_services.py.
"""

import uuid
from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, Field, model_validator

from app.modules.governance.schemas import GovEntityBrief
from app.modules.governance.task_schemas import GovPersonBrief


class GovReferralCreate(BaseModel):
    """إحالة قرار معتمد لجهة. الملاحظة اختيارية، والمرفق يُرفع بطلب منفصل (اختياري)."""

    decision_id: uuid.UUID
    to_entity_id: uuid.UUID
    note: str | None = Field(default=None, max_length=2000)

    @model_validator(mode="after")
    def _clean(self) -> "GovReferralCreate":
        self.note = (self.note or "").strip() or None
        return self


class GovDecisionBrief(BaseModel):
    """ملخص القرار كما تراه الجهة المستلمة (للاطلاع فقط)."""

    decision_id: uuid.UUID
    title: str
    committee_name: str
    classification: str
    start_date: date
    end_date: date
    approved_at: datetime | None


class GovReferralAttachmentOut(BaseModel):
    attachment_id: uuid.UUID
    file_name: str
    mime_type: str
    size_bytes: int
    uploaded_by_name: str | None = None
    created_at: datetime


class GovReferralOut(BaseModel):
    """الإحالة: القرار + من (الجهة + المُحيل) ← إلى (الجهة). my_side بالنسبة للمستخدم الحالي."""

    referral_id: uuid.UUID
    decision: GovDecisionBrief
    from_entity: GovEntityBrief
    to_entity: GovEntityBrief
    referrer: GovPersonBrief | None
    note: str | None
    my_side: Literal["incoming", "outgoing"]
    can_attach: bool
    attachments_count: int = 0
    created_at: datetime


class GovReferralDetailOut(GovReferralOut):
    attachments: list[GovReferralAttachmentOut]


class GovDecisionReferralPanel(BaseModel):
    """
    لوحة الإحالة داخل صفحة القرار: هل يقدر المستخدم يحيل، وإلى أين،
    والإحالات السابقة لهذا القرار (لطرف المُحيل فقط).
    """

    can_refer: bool
    targets: list[GovEntityBrief]
    referrals: list[GovReferralOut]
