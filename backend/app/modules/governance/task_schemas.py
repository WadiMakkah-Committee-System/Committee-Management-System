"""
الهدف:
أشكال البيانات (Pydantic) لمهام الجهات — المرحلة 2.

Validation الشكل هنا فقط؛ قواعد العمل (المسار مسموح، الصلاحية) في task_services.py.
"""

import uuid
from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.modules.governance.schemas import GovEntityBrief

TaskStatus = Literal["todo", "in_progress", "on_hold", "completed"]
TaskPriority = Literal["low", "medium", "high"]


class GovTaskCreate(BaseModel):
    """
    إسناد مهمة لجهة. from_committee_id هو اللجنة المُسنِدة (يتحقق الخادم
    من عضوية المرسل وصلاحيته فيها — لا يُوثق بما يرسله المتصفح).
    """

    from_committee_id: uuid.UUID
    to_entity_id: uuid.UUID
    title: str = Field(min_length=2, max_length=255)
    description: str | None = Field(default=None, max_length=5000)
    priority: TaskPriority = "medium"
    start_date: date | None = None
    end_date: date | None = None

    @model_validator(mode="after")
    def _dates(self) -> "GovTaskCreate":
        self.title = self.title.strip()
        if len(self.title) < 2:
            raise ValueError("عنوان المهمة قصير جدًا")
        if self.start_date and self.end_date and self.end_date < self.start_date:
            raise ValueError("تاريخ النهاية قبل تاريخ البداية")
        return self


class GovTaskStatusUpdate(BaseModel):
    status: TaskStatus


class GovTaskReplyCreate(BaseModel):
    body: str = Field(min_length=1, max_length=5000)

    @model_validator(mode="after")
    def _not_blank(self) -> "GovTaskReplyCreate":
        self.body = self.body.strip()
        if not self.body:
            raise ValueError("نص الرد فارغ")
        return self


class GovTaskReplyEdit(BaseModel):
    """تعديل نص رد مهمة الجهة خلال TASK_REPLY_EDIT_WINDOW_MINUTES — نفس GovReplyEdit
    بالقرارات، إلا أن body هنا مطلوب دائمًا (لا ردود بمرفق فقط بمهام الجهات)."""

    body: str = Field(min_length=1, max_length=5000)

    @model_validator(mode="after")
    def _not_blank(self) -> "GovTaskReplyEdit":
        self.body = self.body.strip()
        if not self.body:
            raise ValueError("نص الرد فارغ")
        return self


class GovPersonBrief(BaseModel):
    user_id: uuid.UUID
    full_name: str


class GovTaskOut(BaseModel):
    """
    المهمة كما تُعرض: من (الجهة + اسم المرسل) → إلى (الجهة + اسم المسؤول).
    my_side: incoming/outgoing بالنسبة للمستخدم الحالي.
    can_respond: يقدر يغيّر الحالة ويرفع مرفقات. can_reply: يقدر يرد.
    """

    task_id: uuid.UUID
    title: str
    description: str | None
    priority: TaskPriority
    status: TaskStatus
    start_date: date | None
    end_date: date | None
    from_entity: GovEntityBrief
    to_entity: GovEntityBrief
    sender: GovPersonBrief | None
    responsible: GovPersonBrief | None
    my_side: Literal["incoming", "outgoing"]
    can_respond: bool
    can_reply: bool
    replies_count: int = 0
    completed_at: datetime | None
    created_at: datetime


class GovTaskAttachmentOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    attachment_id: uuid.UUID
    reply_id: uuid.UUID | None
    file_name: str
    mime_type: str
    size_bytes: int
    uploaded_by_name: str | None = None
    created_at: datetime


class GovTaskReplyOut(BaseModel):
    """رد في محادثة مهمة الجهة. المحذوف يرجع بدون نص (is_deleted=True)."""

    reply_id: uuid.UUID
    body: str | None
    author: GovPersonBrief | None
    author_side: Literal["incoming", "outgoing"]
    is_edited: bool = False
    is_deleted: bool = False
    can_edit: bool = False
    editable_until: datetime | None = None
    created_at: datetime


class GovTaskEventOut(BaseModel):
    event_type: str
    actor_name: str | None
    details: dict
    created_at: datetime


class GovTaskDetailOut(GovTaskOut):
    replies: list[GovTaskReplyOut]
    attachments: list[GovTaskAttachmentOut]
    events: list[GovTaskEventOut]


class GovAssignOption(BaseModel):
    """لجنة يقدر المستخدم يُسند منها + الجهات المسموحة لها."""

    committee_id: uuid.UUID
    committee_name: str
    targets: list[GovEntityBrief]


class GovEntityTaskBriefOut(BaseModel):
    """
    لقسم "مهام" بصفحة الوثائق > مرفقات اللجنة (طلب لجين 2026-12) — تُدمَج
    بالواجهة مع مهام النواة العادية لنفس اللجنة بقائمة واحدة، لا قسم جديد.
    المرفقات نفسها عبر GET /governance/tasks/{task_id} الموجودة أصلًا
    (نفس فلسفة إعادة استخدام نقاط المهام/القرارات القائمة بصفحة الوثائق).
    """

    task_id: uuid.UUID
    title: str
    status: TaskStatus
    created_at: datetime
