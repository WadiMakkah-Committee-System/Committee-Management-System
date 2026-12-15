"""
الهدف:
أشكال البيانات (Pydantic) لإسناد القرارات وتعميمها (g0004).
Validation الشكل هنا فقط؛ قواعد العمل في decision_services.py والقاعدة نفسها.
مرجع المتطلبات: claude/decision_assignments_spec.md.
"""

import uuid
from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, Field, model_validator

from app.modules.governance.schemas import GovEntityBrief
from app.modules.governance.task_schemas import GovPersonBrief

AssignmentStatus = Literal["todo", "in_progress", "on_hold", "completed"]

#: حدود ثابتة (نفس قيود القاعدة في g0004).
NOTE_MAX = 2000
REPLY_MAX = 5000
MAX_FILES = 5
MAX_TARGETS = 20
MAX_DECISIONS = 50


# ------------------------------------------------------------ create


class GovNewDecisionIn(BaseModel):
    """قرار جديد يُكتب من نافذة الإسناد — ينحفظ قرارًا نهائيًا معتمدًا في لجنة المُسنِد."""

    title: str = Field(min_length=2, max_length=255)
    start_date: date | None = None
    end_date: date | None = None

    @model_validator(mode="after")
    def _clean(self) -> "GovNewDecisionIn":
        self.title = self.title.strip()
        if len(self.title) < 2:
            raise ValueError("اسم القرار قصير جدًا")
        if self.start_date and self.end_date and self.end_date < self.start_date:
            raise ValueError("تاريخ نهاية التنفيذ يجب أن يكون بعد تاريخ البداية أو يساويه")
        return self


class GovDecisionAssignCreate(BaseModel):
    """
    طلب "إسناد قرار" (DEC-ASG-FR-021): طريقتان.
    - mode="existing": decision_ids من قرارات لجنة المُسنِد المعتمدة (من اجتماع أو غيره).
    - mode="new": new_decision يُنشأ ويُعتمد أولًا ثم يُسند.
    to_entity_ids: جهة أو أكثر (كل قرار مع كل جهة = إسناد مستقل). المرفقات تُرسل
    مع نفس الطلب (multipart) وتظهر في كل الإسنادات الناتجة.
    """

    committee_id: uuid.UUID
    mode: Literal["existing", "new"]
    decision_ids: list[uuid.UUID] = Field(default_factory=list, max_length=MAX_DECISIONS)
    new_decision: GovNewDecisionIn | None = None
    to_entity_ids: list[uuid.UUID] = Field(min_length=1, max_length=MAX_TARGETS)
    note: str | None = Field(default=None, max_length=NOTE_MAX)

    @model_validator(mode="after")
    def _by_mode(self) -> "GovDecisionAssignCreate":
        self.note = (self.note or "").strip() or None
        self.decision_ids = list(dict.fromkeys(self.decision_ids))
        self.to_entity_ids = list(dict.fromkeys(self.to_entity_ids))
        if self.mode == "existing":
            if not self.decision_ids:
                raise ValueError("يُرجى اختيار قرار واحد على الأقل")
            if self.new_decision is not None:
                raise ValueError("القرار الجديد لا يُرسل مع اختيار قرارات موجودة")
        else:
            if self.new_decision is None:
                raise ValueError("يُرجى إدخال بيانات القرار الجديد")
            if self.decision_ids:
                raise ValueError("لا تُرسل قرارات موجودة مع القرار الجديد")
        return self


class GovDecisionShareCreate(BaseModel):
    """تعميم قرار (DEC-ASG-FR-030): أعضاء محددون، أو كل الأعضاء (all_members=True)."""

    decision_id: uuid.UUID
    all_members: bool = False
    user_ids: list[uuid.UUID] = Field(default_factory=list, max_length=500)

    @model_validator(mode="after")
    def _who(self) -> "GovDecisionShareCreate":
        self.user_ids = list(dict.fromkeys(self.user_ids))
        if not self.all_members and not self.user_ids:
            raise ValueError("يُرجى اختيار عضو واحد على الأقل أو جميع الأعضاء")
        return self


class GovStatusUpdate(BaseModel):
    status: AssignmentStatus


class GovReplyEdit(BaseModel):
    """تعديل نص الرد خلال 10 دقائق. body فارغ يُقبل فقط إذا كان مع الرد مرفق."""

    body: str | None = Field(default=None, max_length=REPLY_MAX)

    @model_validator(mode="after")
    def _clean(self) -> "GovReplyEdit":
        self.body = (self.body or "").strip() or None
        return self


# ------------------------------------------------------------ read


class GovDecisionBrief(BaseModel):
    """ملخص القرار كما يظهر في الإسناد (للطرفين)."""

    decision_id: uuid.UUID
    title: str
    committee_id: uuid.UUID
    committee_name: str
    classification: str
    start_date: date | None
    end_date: date | None
    meeting_id: uuid.UUID | None
    meeting_title: str | None = None
    approved_at: datetime | None


class GovAttachmentOut(BaseModel):
    attachment_id: uuid.UUID
    file_name: str
    mime_type: str
    size_bytes: int
    uploaded_by_name: str | None = None
    created_at: datetime


class GovDecisionAssignmentOut(BaseModel):
    """إسناد واحد في القوائم. my_side بالنسبة للمستخدم الحالي."""

    assignment_id: uuid.UUID
    decision: GovDecisionBrief
    from_entity: GovEntityBrief
    to_entity: GovEntityBrief
    sender: GovPersonBrief | None
    sender_role: str | None = None  # صفته في لجنته وقت الإرسال، مثل "أمين السر"
    responsible: GovPersonBrief | None
    note: str | None
    status: AssignmentStatus
    my_side: Literal["incoming", "outgoing"]
    can_respond: bool
    can_reply: bool
    replies_count: int = 0
    attachments_count: int = 0
    completed_at: datetime | None
    created_at: datetime


class GovReplyOut(BaseModel):
    """رد في المحادثة. المحذوف يرجع بدون نص ولا مرفقات (is_deleted=True)."""

    reply_id: uuid.UUID
    body: str | None
    author: GovPersonBrief | None
    author_side: Literal["incoming", "outgoing"]
    attachments: list[GovAttachmentOut]
    is_edited: bool
    is_deleted: bool
    can_edit: bool
    editable_until: datetime | None
    created_at: datetime


class GovEventOut(BaseModel):
    event_type: str
    actor_name: str | None
    details: dict
    created_at: datetime


class GovDecisionDocumentOut(BaseModel):
    """مرفق القرار نفسه (من النواة) — يُنزَّل عبر مسار الإسناد بعد فحص الرؤية."""

    document_id: uuid.UUID
    file_name: str
    mime_type: str
    size_bytes: int


class GovDecisionAssignmentDetailOut(GovDecisionAssignmentOut):
    attachments: list[GovAttachmentOut]
    decision_documents: list[GovDecisionDocumentOut]
    replies: list[GovReplyOut]
    events: list[GovEventOut]


class GovAssignResult(BaseModel):
    """نتيجة "إسناد قرار": الإسنادات اللي انعملت، وعدد المكرر اللي انتخطى (FR-025)."""

    created: list[GovDecisionAssignmentOut]
    skipped: int
    new_decision_id: uuid.UUID | None = None


class GovShareOut(BaseModel):
    """قرار معمّم لي (يظهر في "الوارد" بوسم للاطلاع)."""

    share_id: uuid.UUID
    decision: GovDecisionBrief
    shared_by: GovPersonBrief | None
    created_at: datetime


class GovShareResult(BaseModel):
    shared: int
    skipped: int


# ------------------------------------------------------------ options and panels


class GovMemberOption(BaseModel):
    user_id: uuid.UUID
    full_name: str
    already_shared: bool = False


class GovAssignOption(BaseModel):
    """لجنة يقدر المستخدم يسند منها: الجهات المتاحة، وهل يقدر يكتب قرار جديد، وهل يقدر يعمّم."""

    committee_id: uuid.UUID
    committee_name: str
    targets: list[GovEntityBrief]
    can_create_new: bool
    can_share: bool


class GovMeetingDecisionItem(BaseModel):
    decision_id: uuid.UUID
    title: str
    status: str
    classification: str
    awaiting_approval: bool
    selectable: bool


class GovMeetingDecisionsGroup(BaseModel):
    """قرارات اجتماع واحد (خانة "قرارات الاجتماعات" ومنتقي الإسناد)."""

    meeting_id: uuid.UUID
    meeting_title: str
    scheduled_at: datetime
    committee_id: uuid.UUID
    committee_name: str
    decisions: list[GovMeetingDecisionItem]


class GovDecisionPanel(BaseModel):
    """
    لوحة صفحة القرار: زرا "إسناد قرار" و"تعميم قرار" ومعهم الإسنادات والتعميمات السابقة.
    فارغة تمامًا لمن ما يملك أي منهما — فما يظهر شيء في صفحة القرار.
    """

    decision_id: uuid.UUID | None = None
    decision_title: str | None = None
    committee_id: uuid.UUID | None = None
    can_assign: bool
    can_share: bool
    targets: list[GovEntityBrief]
    members: list[GovMemberOption]
    assignments: list[GovDecisionAssignmentOut]
    shared_with: list[GovMemberOption]
