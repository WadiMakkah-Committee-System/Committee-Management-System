"""
الهدف:
Pydantic Schemas لمحادثة المهمة (migration 0055 — طلب صاحب المشروع 2026-12-13).
نفس شكل محادثة إسناد القرارات في وحدة الحوكمة (GovReplyOut) عشان الواجهة تستخدم
نفس مكوّن المحادثة.
"""

import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field

#: حدود المحادثة (نفس محادثة إسناد القرارات).
REPLY_MAX_CHARS = 5000
REPLY_MAX_FILES = 5
REPLY_EDIT_WINDOW_MINUTES = 10


class TaskReplyPerson(BaseModel):
    """كاتب الرد: الاسم وصفته في المهمة الآن (رئيس اللجنة / أمين السر / المكلّف بالمهمة)."""

    user_id: uuid.UUID
    full_name: str
    role_label: str | None = None


class TaskReplyAttachmentOut(BaseModel):
    attachment_id: uuid.UUID
    file_name: str
    mime_type: str
    size_bytes: int
    uploaded_by_name: str | None
    created_at: datetime


class TaskReplyOut(BaseModel):
    """
    رد واحد. الرد المحذوف: body فارغ وبدون مرفقات (يظهر "تم حذف هذا الرد").
    author_side: outgoing = طرف اللجنة (الرئيس/الأمين)، incoming = المكلّف بالمهمة.
    """

    reply_id: uuid.UUID
    body: str | None
    author: TaskReplyPerson | None
    author_side: Literal["incoming", "outgoing"]
    attachments: list[TaskReplyAttachmentOut]
    is_edited: bool
    is_deleted: bool
    can_edit: bool
    editable_until: datetime | None
    created_at: datetime


class TaskThreadOut(BaseModel):
    """
    محادثة مكلّف واحد في المهمة (المحادثة مربوطة بالشخص — 2026-12-14).
    is_current: صاحبها هو المكلّف الحالي (المحادثة الوحيدة اللي تقبل ردودًا).
    """

    assignee: TaskReplyPerson
    is_current: bool
    reply_count: int
    last_reply_at: datetime | None


class TaskConversationOut(BaseModel):
    """
    محادثة مكلّف واحد في المهمة، كما يراها المستخدم الحالي.
    thread: المحادثة المعروضة. threads: كل المحادثات المتاحة له (الرئيس والأمين
    يرون محادثة كل مكلّف، والمكلّف يرى محادثته فقط).
    can_reply: المحادثة للمكلّف الحالي، والمهمة غير مكتملة، والمستخدم من أطرافها.
    read_only_reason: سبب القراءة فقط (اكتمال المهمة، أو محادثة مكلّف سابق).
    """

    thread: TaskThreadOut
    threads: list[TaskThreadOut]
    replies: list[TaskReplyOut]
    can_reply: bool
    read_only_reason: str | None = None
    max_chars: int = REPLY_MAX_CHARS
    max_files: int = REPLY_MAX_FILES
    edit_window_minutes: int = REPLY_EDIT_WINDOW_MINUTES


class TaskReplyEdit(BaseModel):
    """تعديل نص الرد (فارغ مسموح لو الرد فيه مرفق — تتحقق منه القاعدة)."""

    body: str | None = Field(default=None, max_length=REPLY_MAX_CHARS)
