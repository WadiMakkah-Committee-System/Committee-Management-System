"""
الهدف:
Pydantic Schemas الخاصة بوحدة "إدارة الاجتماعات" (Phase 2 — Backend APIs).
تحدّد شكل بيانات الاجتماعات وجدول الأعمال والمرفقات والردود لواجهات
FR-MEET-001 → FR-MEET-005 (SRS §3.1.1/3.1.2) + إدارة جدول الأعمال
(§3.1.3)، وتفصل شكل الـAPI عن نموذج قاعدة البيانات (ORM) في
app/models/meeting.py.

بدون تكامل Teams/AI فعلي في هذا الـPhase — لا حقول teams_join_url/summary
هنا، رغم أن mode='remote' يمهّد لتلك المرحلة (راجعي app/models/meeting.py).

تحديث 2026-09-01 (قرارات صاحبة المشروع):
- meeting_type (نص حر) → mode (عن بعد/حضوري، عبر MeetingMode) + location
  (إلزامي فقط للاجتماع الحضوري — راجعي رأس db/migrations/0020 للتفصيل
  الكامل، ومنطق التحقق التلازمي الفعلي بـapp/services/meeting_service.py).
- participant_ids حُذف من MeetingCreate/MeetingUpdate بالكامل — المشاركون
  الآن كل أعضاء اللجنة تلقائيًا (يُشتقّون بطبقة الخدمة، راجعي
  meeting_service.create_meeting)، بدون أي اختيار يدوي.
- مرفقات الاجتماع (MeetingAttachmentOut) — عبر document_links الموجود
  أصلًا (راجعي رأس db/migrations/0021)، تُرفع كـmultipart/form-data منفصلة
  بعد إنشاء الاجتماع (راجعي app/api/v1/meetings.py::upload_meeting_attachment).

تحديث 2026-09-05 (قرار موثّق مع لاما): scheduled_end_at إلزامي عند
الإنشاء (لا اجتماع بلا وقت نهاية معروف مسبقًا) — يقود التحويل التلقائي
لحالة الاجتماع (upcoming/ongoing/finished)، راجعي
meeting_service._maybe_transition_status.
"""

import uuid
from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.models.meeting import MeetingMode, MeetingStatus
from app.schemas.committee import CommitteeMemberUserOut

# نوعا مرفقات الاجتماع — يقابلان بالضبط قيمتَي linked_entity_type
# المستخدمتين بجدول document_links (راجعي meeting_service.py):
# 'meeting_presentation' و'meeting_attachment'.
MeetingAttachmentKind = Literal["presentation", "attachment"]
# نوع المرفق بالاستجابة — يضم مرفقات بنود جدول الأعمال (2026-11-01) التي
# تُرفع عبر مسار البند نفسه لا عبر POST /meetings/{id}/attachments.
MeetingAttachmentOutKind = Literal["presentation", "attachment", "agenda"]


class MeetingAgendaItemCreate(BaseModel):
    """بند جدول أعمال — يُرسَل ضمن قائمة عند إنشاء/تعديل الاجتماع، أو منفردًا لاحقًا."""

    title: str = Field(min_length=2, max_length=255)
    description: str | None = None
    sort_order: int = 0


class MeetingAgendaItemUpdate(BaseModel):
    """تعديل جزئي لبند موجود — كل الحقول اختيارية."""

    title: str | None = Field(default=None, min_length=2, max_length=255)
    description: str | None = None
    sort_order: int | None = None


class MeetingAgendaItemOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    agenda_item_id: uuid.UUID
    meeting_id: uuid.UUID
    title: str
    description: str | None
    sort_order: int
    created_at: datetime
    updated_at: datetime


def _blank_to_none(value: str | None) -> str | None:
    if value is None:
        return None
    trimmed = value.strip()
    return trimmed or None


class MeetingCreate(BaseModel):
    """
    بيانات إنشاء اجتماع جديد (FR-MEET-001) — حصريًا لرئيس اللجنة المرتبط
    بـcommittee_id (يُتحقَّق منه بطبقة الخدمة عبر committee.chair_user_id،
    وليس هنا). بنود الأجندة اختيارية عند الإنشاء — يمكن إضافتها لاحقًا
    عبر /agenda-items (FR-MEET §3.1.3).

    mode إلزامي دائمًا (قرار 2026-09-01)؛ location إلزامي فقط لو
    in_person، ويُفرَغ تلقائيًا لو remote (يُتحقَّق أدناه) — الاجتماع عن
    بُعد يُربط لاحقًا بـTeams (teams_join_url، محجوز غير مستخدَم بعد).

    scheduled_end_at إلزامي أيضًا (قرار موثّق مع لاما 2026-09-05) — لا
    يُسمح بإنشاء اجتماع بلا وقت نهاية معروف مسبقًا؛ يجب أن يكون بعد
    scheduled_at.

    لا يوجد participant_ids هنا (قرار موثّق مع لاما 2026-09-05): كل أعضاء
    اللجنة (بمن فيهم رئيسها) يُضافون تلقائيًا كمشاركين عند الإنشاء — بلا
    اختيار يدوي. راجعي meeting_service.create_meeting للتنفيذ الفعلي.
    """

    committee_id: uuid.UUID
    title: str = Field(min_length=2, max_length=255)
    description: str | None = None
    mode: MeetingMode
    location: str | None = Field(default=None, max_length=255)
    scheduled_at: datetime
    # إلزامي (قرار موثّق مع لاما 2026-09-05) — لا يُسمح بإنشاء اجتماع بلا
    # وقت نهاية معروف مسبقًا. راجعي db/migrations/0023 لسبب كون العمود
    # نفسه Nullable بقاعدة البيانات رغم الإلزام هنا (اجتماعات قديمة فقط).
    scheduled_end_at: datetime
    agenda_items: list[MeetingAgendaItemCreate] = Field(default_factory=list)

    @model_validator(mode="after")
    def _validate_location_matches_type(self) -> "MeetingCreate":
        self.location = _blank_to_none(self.location)
        if self.mode == MeetingMode.in_person and self.location is None:
            raise ValueError("مكان الاجتماع إلزامي للاجتماع الحضوري")
        if self.mode == MeetingMode.remote and self.location is not None:
            raise ValueError("لا يمكن تحديد مكان لاجتماع عن بُعد")
        return self

    @model_validator(mode="after")
    def _validate_end_after_start(self) -> "MeetingCreate":
        if self.scheduled_end_at <= self.scheduled_at:
            raise ValueError("وقت نهاية الاجتماع يجب أن يكون بعد وقت البداية")
        return self


class MeetingExtend(BaseModel):
    """
    جسم POST /meetings/{id}/extend — تمديد وقت نهاية الاجتماع قبل انعقاده أو
    أثناءه (طلب لاما 2026-11-01). new_end_at وقت كامل بالمنطقة الزمنية (ISO)؛
    قواعد "تمديد فقط/ضمن فترة اللجنة" مفروضة بطبقة الخدمة (extend_meeting).
    """

    new_end_at: datetime


class MeetingUpdate(BaseModel):
    """
    تعديل بيانات اجتماع قائم (FR-MEET-003) — قبل انعقاده فقط (يُفرض بطبقة
    الخدمة عبر status == upcoming، وليس هنا). كل الحقول اختيارية.

    mode/location: لا يوجد تحقق تلازمي هنا (نفس نمط chair_user_id
    بـCommitteeFormationRequestUpdate) — لو أُرسل أحدهما بدون الآخر، يُفرض
    التلازم بطبقة الخدمة مقابل الحالة الحالية المحفوظة بقاعدة البيانات
    (غير متاحة بمستوى Schema فقط). لهذا السبب أيضًا تستخدم طبقة الـAPI
    model_fields_set لتمييز "لم يُرسَل" عن "أُرسل بقيمة فارغة صراحة" لكلا
    الحقلين (نفس نمط category_explicitly_set بـdocument_service).
    """

    title: str | None = Field(default=None, min_length=2, max_length=255)
    description: str | None = None
    mode: MeetingMode | None = None
    location: str | None = Field(default=None, max_length=255)
    scheduled_at: datetime | None = None
    scheduled_end_at: datetime | None = None

    @model_validator(mode="after")
    def _normalize_location(self) -> "MeetingUpdate":
        # فقط لو أُرسل location فعلًا: الإسناد هنا يضيف الحقل لـmodel_fields_set
        # (Pydantic v2)، فكان كل PATCH يُعامل كأنه "مسح المكان" — تعديل عنوان
        # اجتماع حضوري وحده كان يُرفض بـ"مكان الاجتماع إلزامي"، والتبديل لعن
        # بُعد بدون location=None كان يمسح المكان ضمنيًا.
        if "location" in self.model_fields_set:
            self.location = _blank_to_none(self.location)
        return self


class MeetingOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    meeting_id: uuid.UUID
    committee_id: uuid.UUID
    title: str
    description: str | None
    mode: MeetingMode
    location: str | None
    scheduled_at: datetime
    scheduled_end_at: datetime | None
    status: MeetingStatus
    creator: CommitteeMemberUserOut
    participants: list[CommitteeMemberUserOut]
    agenda_items: list[MeetingAgendaItemOut]
    started_at: datetime | None
    ended_at: datetime | None
    #: تكامل Teams (migration 0041): هل للاجتماع اجتماع Teams مرتبط — الواجهة
    #: تعرض زر "انضمام عبر تيمز" بناءً عليه. الرابط نفسه لا يُعاد هنا عمدًا
    #: (يُطلب من GET /meetings/{id}/teams/join بعد فحص meetings.join).
    has_teams_meeting: bool
    created_at: datetime
    updated_at: datetime
    #: الضيوف المقبولون (0047 — حسابات ضيف مؤقتة). تُعبّأ بالراوت (ليست علاقة ORM).
    guests: list["MeetingGuestUserOut"] = []


class MeetingListItem(BaseModel):
    """
    عنصر قائمة الاجتماعات (GET /meetings) — الحقول المباشرة التي تعرضها
    شاشات القائمة/التقويم/لوحة التحكم/قائمة المحاضر فقط + عدد المشاركين.

    إعادة هيكلة 2026-10-24: كانت القائمة تُرجع MeetingOut كاملًا لكل
    اجتماع (المنشئ + كل المشاركين + كل البنود)، والواجهة لا تستخدم من ذلك
    إلا participants.length بشاشة الاجتماعات. التفاصيل الكاملة تبقى على
    GET /meetings/{meeting_id} (MeetingOut).

    ⚠️ توافق الواجهة: participants لم يعد موجودًا هنا — الواجهة تستخدم
    participant_count بدل participants.length (يُعدَّل بمرحلة الفرونت).
    """

    model_config = ConfigDict(from_attributes=True)

    meeting_id: uuid.UUID
    committee_id: uuid.UUID
    title: str
    description: str | None
    mode: MeetingMode
    location: str | None
    scheduled_at: datetime
    scheduled_end_at: datetime | None
    status: MeetingStatus
    started_at: datetime | None
    ended_at: datetime | None
    participant_count: int = 0
    created_at: datetime
    updated_at: datetime


class MeetingAttachmentOut(BaseModel):
    """
    ملف مرتبط باجتماع (عرض تقديمي أو مرفق عام) — تجميعة من Document +
    document_links (راجعي meeting_service.list_attachments). document_id
    هو نفسه معرّف الوثيقة بوحدة "إدارة الوثائق" (documents.py) — يمكن
    استخدامه مباشرة مع GET /documents/{document_id}/download.
    """

    document_id: uuid.UUID
    kind: MeetingAttachmentOutKind
    # البند المرتبط (kind='agenda' فقط) — None لمرفقات الاجتماع العامة/العرض.
    agenda_item_id: uuid.UUID | None = None
    title: str
    file_name: str
    mime_type: str
    file_size_bytes: int
    uploaded_by: CommitteeMemberUserOut
    linked_at: datetime


class TeamsJoinOut(BaseModel):
    """استجابة GET /meetings/{id}/teams/join — رابط الانضمام لاجتماع Teams
    (للمشاركين أصحاب meetings.join فقط — يُفحص بطبقة الخدمة)."""

    join_url: str


class TeamsCallTokenOut(BaseModel):
    """استجابة POST /meetings/{id}/teams/call-token (تجربة الانضمام المدمج):
    token لـ@azure/communication-calling، join_url رابط اجتماع Teams،
    display_name الاسم الظاهر للمشارك داخل الاجتماع."""

    token: str
    expires_on: datetime
    join_url: str
    display_name: str
    # "teams_user": دخل بحساب Microsoft حق الشركة، "guest": ضيف بهوية ACS مؤقتة.
    identity: Literal["teams_user", "guest"]


class MeetingAttachmentPermissionsOut(BaseModel):
    """GET /meetings/{id}/attachments/permissions — هل يقدر المستخدم يضيف/يحذف مرفقات هالاجتماع."""

    can_add: bool
    can_delete: bool


class SchedulableCommitteesOut(BaseModel):
    """GET /meetings/schedulable-committees — اللجان التي يملك المستخدم فيها
    meetings.schedule عبر دور اللجنة تحديدًا (رئيس/عضو) — راجعي
    meeting_service.access.schedulable_committee_ids للتفاصيل الكاملة
    (إصلاح بلاغ لجين 2026-12: زر إنشاء اجتماع لا يظهر لأمين سر مُنح
    الصلاحية من شاشة الأدوار والصلاحيات)."""

    committee_ids: list[uuid.UUID]


class MeetingAttendanceSessionOut(BaseModel):
    """رد POST /meetings/{id}/attendance — معرّف الجلسة للنبضات والخروج."""

    attendance_id: uuid.UUID


class MeetingAttendanceHeartbeatOut(BaseModel):
    """active=False ⇒ الجلسة مقفلة/مو لك — الواجهة تبدأ جلسة جديدة."""

    active: bool


class MeetingAttendanceRowOut(BaseModel):
    """سطر جدول الحضور (قرار لاما 2026-11-03). last_left_at=None ⇒ لسا داخل الاجتماع."""

    user: CommitteeMemberUserOut
    first_joined_at: datetime
    last_left_at: datetime | None
    total_seconds: int
    sessions: int


class TranscriptSegmentIn(BaseModel):
    """جملة مكتملة من الترجمة النصية الحية (من جهاز رئيس اللجنة)."""

    client_key: str = Field(min_length=1, max_length=200)
    speaker_raw_id: str | None = Field(default=None, max_length=300)
    speaker_name: str = Field(default="", max_length=200)
    text: str = Field(min_length=1, max_length=4000)
    spoken_at: datetime
    language: str | None = Field(default=None, max_length=20)
    agenda_item_id: uuid.UUID | None = None


class TranscriptSegmentsIn(BaseModel):
    """POST /meetings/{id}/transcript/segments — دفعة جمل (حتى 200)."""

    segments: list[TranscriptSegmentIn] = Field(max_length=200)
    # Agora (قرار لاما 2026-11-04): True = كل عضو يرسل كلامه هو (المتحدث يُفرض
    # بالباك-إند = المرسل). False = جهاز الرئيس يرسل الكل (اجتماعات Teams القديمة).
    own_speech: bool = False


class TranscriptSegmentsSavedOut(BaseModel):
    saved: int


class CatchUpIn(BaseModel):
    """POST /meetings/{id}/catch-up — آخر كم دقيقة (1–30)."""

    minutes: int = Field(default=10, ge=1, le=30)


class CatchUpOut(BaseModel):
    """summary=None ⇒ ما فيه ترجمة نصية محفوظة بهالفترة."""

    summary: str | None
    segments: int


class SpeakerStatOut(BaseModel):
    user_id: uuid.UUID | None
    name: str
    estimated_seconds: int
    segments: int


class AgendaStatOut(BaseModel):
    agenda_item_id: uuid.UUID
    title: str
    actual_seconds: int
    planned_seconds: int | None


class MeetingInsightsOut(BaseModel):
    """GET /meetings/{id}/insights — إحصائيات الاجتماع (قرار لاما 2026-11-03)."""

    duration_seconds: int | None
    attended_members: int
    total_members: int
    speakers: list[SpeakerStatOut]
    agenda: list[AgendaStatOut]
    has_transcript: bool


class TeamsKnownGuestOut(BaseModel):
    """عنصر GET /meetings/{id}/teams/known-guests — ضيف دخل من المنصة (عضو مصرّح
    له)، يُقبل من قاعة الانتظار تلقائيًا. acs_user_id يطابق معرّف المنتظر بـACS."""

    acs_user_id: str
    user_id: str
    display_name: str


class TeamsCallTokenIn(BaseModel):
    """جسم اختياري لـPOST /meetings/{id}/teams/call-token: microsoft_token توكن
    Microsoft Entra (بعد تسجيل الدخول بحساب الشركة) — غيابه يعني الدخول كضيف."""

    microsoft_token: str | None = Field(default=None, max_length=20000)
    # معرّف حساب Microsoft (من MSAL بالواجهة) — لازم يطابق الحساب المربوط بالمستخدم.
    microsoft_object_id: str | None = Field(default=None, max_length=64)


class TeamsRecordingOut(BaseModel):
    """عنصر قائمة GET /meetings/{id}/teams/recordings — تسجيل Teams واحد.
    المحتوى يُطلب من .../teams/recordings/{recording_id}/content."""

    recording_id: str
    created_at: datetime | None


class MeetingCreateWithAttachmentsOut(BaseModel):
    """
    استجابة POST /meetings/with-attachments (2026-11-01): الاجتماع المنشأ +
    أسماء الملفات التي تعذّر رفعها (الاجتماع وبقية الملفات تبقى، والإيميل
    يُرسل بما نجح فقط).
    """

    meeting: MeetingOut
    failed_files: list[str] = Field(default_factory=list)


# ============================== Agora + التسجيل على دفعات (قرار لاما 2026-11-04) ==============================


class AgoraJoinOut(BaseModel):
    """POST /meetings/{id}/agora/join — جاهز لـclient.join(app_id, channel, token, account)."""

    app_id: str
    channel: str
    token: str
    account: str
    expires_at: int


class RecordingSessionStartIn(BaseModel):
    """POST /meetings/{id}/recording-sessions — صيغة MediaRecorder بالمتصفح (مثل audio/webm;codecs=opus)."""

    mime_type: str = Field(min_length=1, max_length=100)


class RecordingStateOut(BaseModel):
    """حالة التسجيل (مؤشر "جاري التسجيل" عند كل الحضور)."""

    active: bool
    session_id: str | None = None
    started_by: str | None = None
    started_by_name: str | None = None
    started_at: str | None = None


class RecordingChunkOut(BaseModel):
    """نتيجة رفع قطعة: آخر رقم محفوظ (الواجهة تكمل من بعده)."""

    last_seq: int


class RecordingSessionStopOut(BaseModel):
    """نتيجة الإيقاف: هل انحفظ تسجيل (recording_id) أو ما وصل صوت (error_message)."""

    status: str
    recording_id: uuid.UUID | None
    error_message: str | None


# ============================== ضيوف الاجتماع (migration 0047) ==============================


class MeetingGuestUserOut(BaseModel):
    """ضيف مقبول — نفس شكل CommitteeMemberUserOut للواجهة، والبريد فارغ عمدًا
    (بريد حساب الضيف داخلي لا معنى له)."""

    user_id: uuid.UUID
    first_name: str
    middle_name: str = ""
    last_name: str = ""
    email: str = ""
    is_guest: bool = True


class GuestLinkOut(BaseModel):
    token: str


class PublicMeetingInviteOut(BaseModel):
    title: str
    committee_name: str | None
    scheduled_at: datetime
    scheduled_end_at: datetime | None
    status: MeetingStatus
    #: هل يمكن طلب الدخول الآن (اجتماع عن بُعد لم ينتهِ بعد).
    is_open: bool


class GuestJoinRequestIn(BaseModel):
    display_name: str = Field(min_length=1, max_length=200)


class GuestJoinRequestCreatedOut(BaseModel):
    request_id: uuid.UUID
    #: رمز متابعة الطلب — يُعطى مرة واحدة فقط ولا يمكن استرجاعه.
    secret: str


class GuestRequestSecretIn(BaseModel):
    secret: str = Field(min_length=1, max_length=200)


class GuestRequestStatusOut(BaseModel):
    status: str
    meeting_id: uuid.UUID | None = None
    access_token: str | None = None
    refresh_token: str | None = None
    user: Any = None


class MeetingGuestRequestOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    request_id: uuid.UUID
    display_name: str
    status: str
    created_at: datetime


MeetingOut.model_rebuild()
