"""
الهدف:
Pydantic Schemas الخاصة بوحدة "طلبات تشكيل اللجان" (Committee Formation
Requests) — Phase 2 (Backend APIs). تحدّد شكل بيانات الطلبات والردود
لواجهات RF-COM-100 → RF-COM-700 (SRS)، وتفصل شكل الـ API عن نموذج قاعدة
البيانات (ORM) في app/models/committee_request.py و app/models/committee.py.

المسؤولية:
التحقق من صحة المدخلات (تواريخ، أعضاء مقترحون) وتحديد الحقول المُرجعة
للعميل حسب الحالة (مثال: rejection_reason لا معنى له إلا بعد الرفض).
"""

import uuid
from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.models.committee_request import CommitteeDurationType, CommitteeRequestStatus
from app.models.committee_request_step import CommitteeRequestStepAction


class CommitteeMemberUserOut(BaseModel):
    """شكل مختصر لبيانات مستخدم — عضو مقترح بطلب تشكيل، أو عضو معتمد بلجنة."""

    model_config = ConfigDict(from_attributes=True)

    user_id: uuid.UUID
    first_name: str
    middle_name: str
    last_name: str
    email: str
    # ضيف من خارج المنصة (migration 0047) — يظهر "ضيف خارجي" بالحضور والمحضر.
    is_guest: bool = False


class CommitteeRoleSummaryOut(BaseModel):
    """اسم/معرّف دور اللجنة (رئيس/عضو) فقط — بدون كامل RoleDetailOut."""

    model_config = ConfigDict(from_attributes=True)

    role_id: uuid.UUID
    name: str
    committee_role_slug: str | None


class ProposedMemberOut(CommitteeMemberUserOut):
    """
    نفس CommitteeMemberUserOut + المسمى الوظيفي والإدارة الحاليان لهذا
    المستخدم — تُستخدم حصرًا بحقل proposed_members بطلب تشكيل اللجنة
    (قرار موثّق مع المستخدمة 2026-09-13: يحتاج الأدمن/المكتب التنفيذي/
    الرئيس التنفيذي يشوفون هذي المعلومات بجنب كل عضو مقترح قبل اتخاذ
    القرار — بما أن رئيس اللجنة المقترح هو أحد proposed_members نفسه
    (قيد مفروض بـcreate_request)، لا حاجة لتوسيع chair/requester بنفس
    الحقلين).

    عمدًا فرع منفصل عن CommitteeMemberUserOut الأصلية (لا تُعدَّل هي
    نفسها) — تلك تُستخدم بأماكن أخرى (اللجنة المعتمدة نفسها بـCommitteeOut،
    DepartmentMemberElsewhereOut) لا تضمن استعلاماتها eager-load لعلاقة
    User.department (بعكس job_title الذي يحمل lazy="selectin" على مستوى
    الموديل أصلاً) — توسيعها هناك كان سيحتاج تدقيق ومراجعة كل استعلام
    يستخدمها لتفادي MissingGreenlet (Lazy Load بجلسة async).
    """

    job_title: str | None = None
    department: str | None = None

    @field_validator("job_title", mode="before")
    @classmethod
    def _flatten_job_title(cls, value: object) -> str | None:
        # يصل هنا ككائن JobTitle ORM (عبر from_attributes) عادة، أو
        # كسلسلة نصية جاهزة لو بُنيت القيمة يدويًا مستقبلًا.
        if value is None or isinstance(value, str):
            return value
        return getattr(value, "name", None)

    @field_validator("department", mode="before")
    @classmethod
    def _flatten_department(cls, value: object) -> str | None:
        if value is None or isinstance(value, str):
            return value
        return getattr(value, "name", None)


class CommitteeMemberRoleOut(BaseModel):
    """
    عضو اللجنة مع دوره داخلها تحديدًا (رئيس اللجنة/عضو اللجنة) — مراجعة
    لاما 2026-08-31 ("أدوار اللجان"). راجعي app/models/committee.py::
    CommitteeMember؛ من from_attributes تُقرأ user وcommittee_role من نفس
    الصف مباشرة.
    """

    model_config = ConfigDict(from_attributes=True)

    user: CommitteeMemberUserOut
    committee_role: CommitteeRoleSummaryOut


class CommitteeFormationRequestCreate(BaseModel):
    """
    بيانات إنشاء طلب تشكيل لجنة جديد (RF-COM-100/200) — يُنشأ دائمًا بحالة
    draft. عضو مقترح واحد على الأقل إلزامي (قرار تحقق منطقي بسيط: لا معنى
    للجنة بلا أعضاء)، وغير موثّق صراحة بـ SRS/BRS.
    """

    committee_name: str = Field(min_length=2, max_length=200)
    statement: str | None = None
    # دائمة/مؤقتة (الهجرة 0037) — الافتراضي مؤقتة للتوافق مع العملاء القدامى.
    duration_type: CommitteeDurationType = CommitteeDurationType.temporary
    # إلزاميان للمؤقتة، ويجب أن يكونا فارغين للدائمة — راجعي _period_matches_type.
    start_date: date | None = None
    end_date: date | None = None
    proposed_member_ids: list[uuid.UUID] = Field(min_length=1)
    # رئيس اللجنة — إلزامي دائمًا (حتى بحالة draft)، بنفس منطق proposed_member_ids
    # أعلاه (قرار موثّق 2026-08-27). التحقق من كونه فعلًا أحد proposed_member_ids
    # يتم أدناه (نفس الطلب) وبطبقة الخدمة أيضًا عند التعديل (قائمة الأعضاء
    # قد تتغيّر لاحقًا بينما الرئيس لا).
    chair_user_id: uuid.UUID
    # أمين سر اللجنة — اختياري بعكس chair_user_id الإلزامي (طلب
    # المدير 2026-11-08)، لو تحدّد يجب أن يكون أحد proposed_member_ids
    # نفس القيد المطبّق على chair_user_id أدناه.
    secretary_user_id: uuid.UUID | None = None
    # الإدارة التي يُرفع الطلب عن طريق مديرها (migration 0057) — لمن في أكثر من
    # إدارة. تُتجاهل لمن ينشئ الطلب مباشرة، ويتحقق منها الخادم.
    dep_id: uuid.UUID | None = None

    @field_validator("proposed_member_ids")
    @classmethod
    def _no_duplicate_members(cls, v: list[uuid.UUID]) -> list[uuid.UUID]:
        if len(set(v)) != len(v):
            raise ValueError("لا يمكن تكرار نفس العضو أكثر من مرة بقائمة الأعضاء المقترحين")
        return v

    @model_validator(mode="after")
    def _period_matches_type(self) -> "CommitteeFormationRequestCreate":
        """
        تحقق مبكر (الطبقة الفعلية بالخدمة: committee_service._resolve_period):
        المؤقتة تتطلب بداية ونهاية (النهاية بعد البداية)، والدائمة بلا تواريخ.
        """
        # قرار لاما 2026-11-16 (migration 0050): الدائمة صار لها بداية ونهاية
        # مثل المؤقتة (وتُمدَّد من داخل اللجنة) — التاريخان إلزاميان للنوعين.
        if self.start_date is None or self.end_date is None:
            raise ValueError("تاريخ البداية والنهاية مطلوبان")
        if self.end_date <= self.start_date:
            raise ValueError("تاريخ نهاية عمل اللجنة يجب أن يكون بعد تاريخ البداية")
        return self

    @field_validator("chair_user_id")
    @classmethod
    def _chair_must_be_a_proposed_member(cls, v: uuid.UUID, info) -> uuid.UUID:
        members = info.data.get("proposed_member_ids")
        if members is not None and v not in members:
            raise ValueError("رئيس اللجنة يجب أن يكون أحد الأعضاء المقترحين بالطلب")
        return v

    @field_validator("secretary_user_id")
    @classmethod
    def _secretary_must_be_a_proposed_member(cls, v: uuid.UUID | None, info) -> uuid.UUID | None:
        if v is None:
            return v
        members = info.data.get("proposed_member_ids")
        if members is not None and v not in members:
            raise ValueError("أمين سر اللجنة يجب أن يكون أحد الأعضاء المقترحين بالطلب")
        return v


class CommitteeFormationRequestUpdate(BaseModel):
    """
    بيانات تعديل طلب تشكيل لجنة قائم — نفس حقول الإنشاء، كلها اختيارية
    (تعديل جزئي). من يقدر يستدعيها ومتى محكوم بحالة الطلب (Business Rule
    في committee_service، وليس هنا).
    """

    committee_name: str | None = Field(default=None, min_length=2, max_length=200)
    statement: str | None = None
    # قابل للتغيير ما دام الطلب قابلًا للتعديل (قبل الاعتماد). عند التحويل
    # لدائمة تُمسح التواريخ تلقائيًا؛ وعند التحويل لمؤقتة يجب إرسال التاريخين
    # (لو لم يكونا محفوظين) — يُفرض بطبقة الخدمة (committee_service._resolve_period).
    duration_type: CommitteeDurationType | None = None
    start_date: date | None = None
    end_date: date | None = None
    proposed_member_ids: list[uuid.UUID] | None = Field(default=None, min_length=1)
    # اختياري بالتعديل الجزئي (نفس نمط بقية الحقول هنا) — لو أُرسل، يُتحقَّق
    # من كونه أحد الأعضاء المقترحين (سواء القائمة الجديدة إن أُرسلت، أو
    # القائمة الحالية المحفوظة، تُفرض بطبقة الخدمة لأنها تحتاج قراءة الطلب
    # الحالي من قاعدة البيانات، وهذا غير متاح هنا بمستوى Schema فقط).
    chair_user_id: uuid.UUID | None = None
    secretary_user_id: uuid.UUID | None = None
    # تغيير إدارة الطلب — لصاحبه وهو مسودة فقط.
    dep_id: uuid.UUID | None = None

    @field_validator("proposed_member_ids")
    @classmethod
    def _no_duplicate_members(cls, v: list[uuid.UUID] | None) -> list[uuid.UUID] | None:
        if v is not None and len(set(v)) != len(v):
            raise ValueError("لا يمكن تكرار نفس العضو أكثر من مرة بقائمة الأعضاء المقترحين")
        return v


class CommitteeRequestNote(BaseModel):
    """ملاحظة اختيارية عند إرسال الطلب للمرحلة التالية (قرار 2026-12-23)."""

    note: str | None = Field(default=None, max_length=1000)

    @field_validator("note", mode="before")
    @classmethod
    def _blank_is_none(cls, value: object) -> object:
        """نص فارغ أو مسافات = بلا ملاحظة."""
        return (value.strip() or None) if isinstance(value, str) else value


class CommitteeRejectRequest(BaseModel):
    """سبب الرفض — إلزامي عند رفض الرئيس التنفيذي لطلب التشكيل (RF-COM-600، نهائي)."""

    model_config = ConfigDict(str_strip_whitespace=True)

    rejection_reason: str = Field(min_length=3, max_length=1000)


class CommitteeReturnRequest(BaseModel):
    """
    سبب الإرجاع — إلزامي، تُستخدم لمسارين غير نهائيين (قرار موثّق
    2026-08-24): المكتب التنفيذي يرجع الطلب لمقدّمه، أو الرئيس التنفيذي
    يرجعه للمكتب التنفيذي.
    """

    model_config = ConfigDict(str_strip_whitespace=True)

    return_reason: str = Field(min_length=3, max_length=1000)


class RequestDepartmentOut(BaseModel):
    """إدارة الطلب (معرّف واسم فقط)."""

    model_config = ConfigDict(from_attributes=True)

    dep_id: uuid.UUID
    name: str


class CommitteeRequestStepOut(BaseModel):
    """خطوة في تسلسل الطلب: من، وبأي صفة، وماذا فعل، ومتى، وملاحظته."""

    model_config = ConfigDict(from_attributes=True)

    step_id: uuid.UUID
    action: CommitteeRequestStepAction
    actor: CommitteeMemberUserOut
    actor_role_name: str | None
    note: str | None
    created_at: datetime


class EligibleMemberOut(CommitteeMemberUserOut):
    """
    مرشح لعضوية اللجنة: ما تحتاجه شاشة الاختيار فقط (بلا اسم الدخول والأدوار
    وآخر دخول)، لأن القائمة صارت متاحة لأي دور يرفع طلبًا.
    """

    class _Named(BaseModel):
        model_config = ConfigDict(from_attributes=True)

        name: str

    job_title: _Named | None = None
    department: _Named | None = None


class CommitteeFormationRequestOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    request_id: uuid.UUID
    committee_name: str
    statement: str | None
    duration_type: CommitteeDurationType
    # None للجنة الدائمة.
    start_date: date | None
    end_date: date | None
    status: CommitteeRequestStatus
    requester: CommitteeMemberUserOut
    proposed_members: list[ProposedMemberOut]
    chair_user_id: uuid.UUID | None
    chair: CommitteeMemberUserOut | None
    secretary_user_id: uuid.UUID | None = None
    secretary: CommitteeMemberUserOut | None = None
    # اللجنة الناتجة عن اعتماد هذا الطلب — None قبل الاعتماد (Task #15،
    # للتنقّل المباشر من قائمة الطلبات لصفحة اللجنة نفسها عند approved).
    committee_id: uuid.UUID | None
    rejection_reason: str | None
    return_reason: str | None
    # آخر من رفع الطلب للرئيس التنفيذي ومتى (None = لم يُرفع بعد) — 2026-11-01.
    escalator: CommitteeMemberUserOut | None = None
    escalated_at: datetime | None = None
    # إدارة الطلب (None = طلب أنشأه الآدمن مباشرة)، والآدمن اللي وافق عليه.
    department: RequestDepartmentOut | None = None
    forwarder: CommitteeMemberUserOut | None = None
    forwarded_at: datetime | None = None
    # هل المستخدم الحالي آدمن إدارة الطلب (تعديل/إرسال/إرجاع وهو لديه)؟
    can_department_review: bool = False
    # التسلسل والملاحظات — None في القوائم، ولمقدّم طلب الإدارة دائمًا.
    steps: list[CommitteeRequestStepOut] | None = None
    created_at: datetime
    updated_at: datetime


class CommitteeOut(BaseModel):
    """اللجنة المعتمدة رسميًا — تُنشأ تلقائيًا عند موافقة الرئيس التنفيذي."""

    model_config = ConfigDict(from_attributes=True)

    committee_id: uuid.UUID
    name: str
    statement: str | None
    duration_type: CommitteeDurationType
    # None للجنة الدائمة.
    start_date: date | None
    end_date: date | None
    source_request_id: uuid.UUID
    members: list[CommitteeMemberUserOut]
    # مراجعة لاما 2026-08-31: نفس الأعضاء أعلاه، لكن مع دور كل واحد منهم
    # داخل هذه اللجنة تحديدًا (رئيس/عضو) — إضافي، لا يستبدل members.
    member_roles: list[CommitteeMemberRoleOut]
    chair_user_id: uuid.UUID | None
    chair: CommitteeMemberUserOut | None
    secretary_user_id: uuid.UUID | None = None
    secretary: CommitteeMemberUserOut | None = None
    created_at: datetime
    # محسوبة (لا تُخزَّن) — راجعي Committee.lifecycle_state_today
    # (app/models/committee.py)، جزء من "قاعدة فترة اللجنة" (طلب صاحبة
    # المشروع 2026-09-13): تمييز واضح نشطة/منتهية بالواجهة.
    lifecycle_state: Literal["upcoming", "ongoing", "ended"] = Field(
        validation_alias="lifecycle_state_today"
    )


class CommitteeUpdate(BaseModel):
    """
    تعديل فترة اللجنة (start_date/end_date فقط) — endpoint جديد كامل
    (طلب صاحبة المشروع 2026-09-13، عكس جزئي متعمَّد ومحدود النطاق لقرار
    0009_committee_formation_enforcement.sql الذي قفل كل بيانات اللجنة
    بعد الاعتماد بلا استثناء). الاسم/البيان/الرئيس/الأعضاء تبقى مقفلة
    تمامًا كما قرَّرت 0009 — فقط التاريخان هنا. راجعي
    app/services/committee_service.py::update_committee وdb/migrations/
    0032_committee_dates_update_grant.sql (الصلاحية) للتفاصيل الكاملة.
    """

    start_date: date | None = None
    end_date: date | None = None


class CommitteeMemberChangeIn(BaseModel):
    """
    إضافة عضو / تعيين رئيس أو أمين سر للجنة دائمة (migration 0050). user_id =
    None مسموح فقط لإلغاء تعيين أمين السر. reason اختياري يظهر بسجل التغييرات.
    """

    user_id: uuid.UUID | None = None
    reason: str | None = Field(default=None, max_length=1000)


class CommitteeMemberRemoveIn(BaseModel):
    """حذف عضو من لجنة دائمة — السبب اختياري ويظهر بسجل التغييرات."""

    reason: str | None = Field(default=None, max_length=1000)


class CommitteeExtendIn(BaseModel):
    """تمديد نهاية فترة اللجنة — النهاية الجديدة بعد الحالية (migration 0050)."""

    end_date: date
    reason: str | None = Field(default=None, max_length=1000)


class CommitteeCapabilitiesOut(BaseModel):
    """وش يقدر المستخدم الحالي يسوي على اللجنة (للواجهة فقط) — migration 0050."""

    can_add_members: bool
    can_remove_members: bool
    can_change_roles: bool
    can_extend: bool
    can_view_history: bool


class CommitteeChangeOut(BaseModel):
    """
    صف بسجل تغييرات اللجنة (migration 0050): من غيّر، وش تغيّر، ومتى.
    change_type: member_added / member_removed / chair_changed /
    secretary_changed / period_extended.
    """

    model_config = ConfigDict(from_attributes=True)

    change_id: uuid.UUID
    change_type: str
    subject_user: CommitteeMemberUserOut | None
    previous_user: CommitteeMemberUserOut | None
    details: dict
    reason: str | None
    changed_by_user: CommitteeMemberUserOut
    created_at: datetime


class DepartmentMemberElsewhereOut(BaseModel):
    """
    مراجعة لاما 2026-08-30 (الجولة الثالثة): سطر تعريفي خفيف — موظف من
    إدارة actor عضو بلجنة تابعة لإدارة ثانية (أو بدون إدارة معروفة).
    عمدًا بدون بقية تفاصيل اللجنة (لا أعضاء آخرين، لا تواريخ...) — هذا
    سطح "معرفة بس"، وليس وصول عرض كامل (ذاك محجوز لنطاق department على
    committees.view حين تكون إدارة actor هي القائدة الفعلية للجنة).
    """

    model_config = ConfigDict(from_attributes=True)

    member: CommitteeMemberUserOut
    committee_id: uuid.UUID
    committee_name: str
    department_name: str | None
