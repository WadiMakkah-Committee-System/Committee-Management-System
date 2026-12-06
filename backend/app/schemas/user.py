"""
الهدف:
Pydantic Schemas الخاصة بالمستخدمين (Users) — تحدّد شكل بيانات الطلبات
والردود لواجهات إدارة المستخدمين (FR-UM-001 → FR-UM-006, FR-UM-011 →
FR-UM-022).

المسؤولية:
- التحقق من صحة المدخلات عند الإنشاء/التعديل، بما فيها سياسة كلمة المرور.
- ضمان عدم إرجاع password_hash أبدًا للعميل (UserOut لا يحتوي هذا الحقل).
- منع العميل من تمرير role أو dep_id بشكل يتجاوز صلاحياته — التحقق الفعلي
  من الصلاحية يتم في طبقة RBAC (core/dependencies.py) وخدمة المستخدمين،
  وليس هنا؛ هذا الملف مسؤول فقط عن شكل البيانات (Data Shape).
"""

import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator

from app.core.security import validate_password_policy
from app.models.user import UserStatus
from app.schemas.department import DepartmentOut
from app.schemas.job_title import JobTitleOut
from app.schemas.role import RoleSummaryOut


class UserAssignmentIn(BaseModel):
    """
    تعيين واحد (migration 0052): دور نظامي على إدارة. dep_id = None ⇒ دور
    بلا إدارة محددة (نطاقه على الإدارة الأساسية).
    """

    role_id: uuid.UUID
    dep_id: uuid.UUID | None = None


class AssignmentDepartmentOut(BaseModel):
    """الإدارة داخل التعيين — أعمدتها فقط (بلا مديرها)."""

    model_config = ConfigDict(from_attributes=True)

    dep_id: uuid.UUID
    name: str
    parent_dep_id: uuid.UUID | None = None


class UserAssignmentOut(BaseModel):
    """تعيين للعرض: الإدارة والدور بأسمائهما."""

    model_config = ConfigDict(from_attributes=True)

    role: RoleSummaryOut
    department: AssignmentDepartmentOut


class UserCreate(BaseModel):
    first_name: str = Field(min_length=1, max_length=100)
    middle_name: str = Field(min_length=1, max_length=100)
    last_name: str = Field(min_length=1, max_length=100)
    username: str = Field(min_length=3, max_length=50)
    email: EmailStr
    password: str = Field(min_length=8, max_length=128)
    # اختياري (مراجعة لاما 2026-08-30 — "لا تجعل حقل الدور إجباريًا عند
    # إضافة مستخدم"): مستخدم بلا دور يُنشأ بنجاح؛ راجعي user_service.create_user.
    # تعدد الأدوار (migration 0046): role_ids = كل أدوار المستخدم، وrole_id
    # (اختياري) = دوره الحالي عند أول دخول (لازم يكون ضمن role_ids). role_id
    # وحده = دور واحد (الطريقة القديمة — رفع ملف المستخدمين وعملاء قديمة).
    role_id: uuid.UUID | None = None
    role_ids: list[uuid.UUID] | None = Field(default=None, max_length=20)
    dep_id: uuid.UUID | None = None
    job_title_id: uuid.UUID | None = None
    status: UserStatus = UserStatus.active
    # تعدد الإدارات (migration 0052): لو أُرسلت تحلّ محل role_ids/role_id،
    # وdep_id يصير "الإدارة الأساسية" (الافتراضي: أول إدارة بالتعيينات).
    assignments: list[UserAssignmentIn] | None = Field(default=None, max_length=50)

    @field_validator("password")
    @classmethod
    def _check_password_policy(cls, v: str) -> str:
        # FR-UM-015: 8 أحرف فأكثر + حرف كبير + حرف صغير + رقم
        if not validate_password_policy(v):
            raise ValueError(
                "كلمة المرور يجب أن تحتوي على 8 أحرف على الأقل، "
                "حرف كبير وحرف صغير ورقم واحد على الأقل"
            )
        return v


class UserUpdate(BaseModel):
    first_name: str | None = Field(default=None, min_length=1, max_length=100)
    middle_name: str | None = Field(default=None, min_length=1, max_length=100)
    last_name: str | None = Field(default=None, min_length=1, max_length=100)
    email: EmailStr | None = None
    role_id: uuid.UUID | None = None
    # تعدد الأدوار (migration 0046): None = بلا تغيير، [] = إزالة كل الأدوار،
    # قائمة = استبدال الأدوار بالكامل — راجعي user_service.update_user.
    role_ids: list[uuid.UUID] | None = Field(default=None, max_length=20)
    dep_id: uuid.UUID | None = None
    job_title_id: uuid.UUID | None = None
    # تعدد الإدارات (migration 0052): None = بلا تغيير، قائمة = استبدال
    # الأدوار والتعيينات بالكامل — راجعي user_service.update_user.
    assignments: list[UserAssignmentIn] | None = Field(default=None, max_length=50)


class ActiveRoleSwitch(BaseModel):
    """POST /users/me/active-role — الدور المطلوب من بين أدوار المستخدم المسندة."""

    role_id: uuid.UUID


class UserOut(BaseModel):
    """
    شكل بيانات المستخدم المُرجَعة للعميل — تتضمّن بيانات إدارته كاملة
    (اسم + وصف) مضمَّنة مباشرة (department)، وليس مجرد dep_id، لتجنّب
    الحاجة لطلب منفصل لصفحة الإدارات فقط لمعرفة اسمها (قرار موثّق: بيانات
    الإدارة تظهر كجزء من بيانات المستخدم نفسه).
    """

    model_config = ConfigDict(from_attributes=True)

    user_id: uuid.UUID
    first_name: str
    middle_name: str
    last_name: str
    username: str
    email: str
    # اختياري (مراجعة لاما 2026-08-30): مستخدم بدون دور مُعيَّن بعد.
    # تعدد الأدوار (migration 0046): هذا هو "الدور الحالي" — كل الصلاحيات منه.
    role: RoleSummaryOut | None = None
    # كل أدوار المستخدم المسندة (بما فيها الحالي) بترتيب الإسناد. null حين
    # لا يحمّلها المسار (مثل قائمة أعضاء الإدارة) — بدل استعلام إضافي خفي.
    # راجعي User.roles.
    roles: list[RoleSummaryOut] | None = None
    # الإدارة الأساسية (migration 0052) — للعرض. بقية إداراته في assignments.
    dep_id: uuid.UUID | None
    department: DepartmentOut | None = None
    # تعيينات (إدارة + دور) — null حين لا يحمّلها المسار (راجعي User.assignments).
    assignments: list[UserAssignmentOut] | None = None
    # أسماء كل إداراته (الأساسية أولًا) — للعرض: "الإدارة القانونية، مكتب الرئيس…"
    department_names: list[str] = []
    job_title_id: uuid.UUID | None
    job_title: JobTitleOut | None = None
    status: UserStatus
    must_change_password: bool
    last_login_at: datetime | None
    created_at: datetime
    updated_at: datetime
    # حساب ضيف مؤقت (migration 0047) — الواجهة تعرض له غرفة اجتماعه فقط.
    is_guest: bool = False
    guest_meeting_id: uuid.UUID | None = None


class UserDetailOut(UserOut):
    """
    تفاصيل عضو مفصّلة — تُستخدم في نافذة/صفحة تفاصيل العضو، وتضيف قائمة
    الصلاحيات الفعلية المرتبطة بدوره (محسوبة من role_permissions).
    """

    permissions: list[str] = Field(default_factory=list)
    # مراجعة لاما 2026-08-31 (بلاغ خطأ): {كود_الصلاحية: نطاقها} — الواجهة
    # الأمامية كانت تقرر عرض/إخفاء إجراءات مثل "إرجاع لمقدّم الطلب" بالاعتماد
    # فقط على وجود كود الصلاحية بقائمة permissions (وجود/عدم)، بلا أي فحص
    # نطاق — فكان الادمن يرى إجراءات المكتب التنفيذي (نطاق department/all)
    # على طلبه هو نفسه، رغم أن الباك-إند يملك أصلًا فحص نطاق صريح يرفضها لو
    # حاول فعليًا (committee_service.return_to_admin_request/update_request).
    # بإضافة هذا الحقل، تقدر الواجهة تطابق نفس فحص الباك-إند بالضبط بدل
    # التخمين من isOwner أو من وجود الصلاحية فقط.
    permission_scopes: dict[str, str] = Field(default_factory=dict)
    # بلاغ لاما 2026-09-01: عضو لجنة (عبر عضوية اللجنة نفسها، لا عبر
    # System Role) قد يملك وصولًا فعليًا لقسم "اللجان" رغم أن permissions
    # أعلاه (المشتقة من System Role فقط) لا تحوي committees.view إطلاقًا —
    # صلاحيات دور اللجنة سياقية (لجنة بعينها) ولا يمكن تسطيحها ضمن
    # permissions العامة بلا تضليل. هذا الحقل تحديدًا يجيب فقط "هل يملك
    # committees.view ضمن دور أي لجنة هو عضو/رئيس فيها؟" (راجعي
    # committee_service.user_has_committee_role_view_access) — تستخدمه
    # الواجهة الأمامية حصرًا لإظهار قسم "اللجان" بالقائمة الجانبية والسماح
    # بالوصول لمساره، بدل الاعتماد فقط على permissions العامة.
    has_committee_membership_access: bool = False
    # قرار توحيد سلوك القائمة الجانبية بين "اللجان" و"الاجتماعات"
    # (2026-09-01): حقل مستقل ومتعمَّد التبسيط عن الحقل أعلاه — يجيب فقط
    # "هل هو عضو أو رئيس بأي لجنة معتمدة إطلاقًا؟" (وجود صف بـ
    # committee_members)، بدون فحص أي كود صلاحية داخل دور عضويته (راجعي
    # committee_service.user_has_any_committee_membership). السبب: على
    # عكس committees.py، meeting_service.list_meetings/get_meeting
    # يتحققان فعليًا من meetings.view الحقيقي داخل دور اللجنة عند طلب أي
    # بيانات فعلية — فهذا الحقل هنا لإظهار رابط/مسار "الاجتماعات" بالواجهة
    # فقط، وليس ضمانًا بأن القائمة لن تكون فارغة.
    has_any_committee_membership: bool = False
    # بلاغ لجين 2026-11-01: نفس فكرة has_committee_membership_access أعلاه
    # بالضبط، لكن بكود صلاحية "اللجنة" committee.documents.view بدل
    # committees.view — تستخدمه الواجهة الأمامية حصرًا لإظهار رابط
    # "الوثائق" بالقائمة الجانبية والسماح بالوصول لمساره/عناصره لرئيس أو
    # عضو لجنة بدون documents.view/documents.search على مستوى System Role
    # (راجعي committee_service.user_has_committee_role_documents_view_access
    # وapp/api/v1/documents.py::_require_documents_view_access).
    has_committee_documents_view_access: bool = False
    # تعدد الأدوار (migration 0046): {role_id: [أكواد صلاحيات الدور]} لكل دور
    # من أدوار المستخدم المسندة — يُعبَّأ فقط بـ/users/me وتسجيل الدخول.
    # تستخدمه الواجهة لتعرف أي دور من أدواره يفتح صفحة/إشعارًا لا يفتحه
    # دوره الحالي، فتعرض زر "التبديل لذلك الدور". لا يمنح أي صلاحية — كل
    # الفحوصات الفعلية بالباك-إند على الدور الحالي فقط.
    roles_permissions: dict[str, list[str]] = Field(default_factory=dict)
    # الوحدات المفعلة على هذا الخادم (المرحلة 0 — 2026-12-02): تُرسل مع
    # /users/me وتسجيل الدخول بدل مسار مستقل، فلا يضيف ذلك أي طلب شبكة.
    # الواجهة تستخدمها لإظهار فتحات الوحدة فقط؛ الحماية الفعلية بالباك-إند.
    enabled_modules: list[str] = Field(default_factory=list)
    # أعلام من الوحدات المفعلة (نقطة التوسعة users.profile.flags — 2026-12-06)،
    # مثل decision_dates_optional وdecisions_inbox. للعرض فقط.
    feature_flags: dict[str, bool] = Field(default_factory=dict)


# app.schemas.department.DepartmentDetailOut يشير إلى "UserOut" كـ Forward
# Reference (لتفادي Circular Import بين الملفين) — يُحل هنا بعد أن يصبح
# UserOut معرَّفًا فعليًا في هذا الموديول.
from app.schemas.department import DepartmentDetailOut  # noqa: E402

DepartmentDetailOut.model_rebuild(_types_namespace={"UserOut": UserOut})


class ChangePasswordRequest(BaseModel):
    current_password: str
    new_password: str = Field(min_length=8, max_length=128)

    @field_validator("new_password")
    @classmethod
    def _check_password_policy(cls, v: str) -> str:
        if not validate_password_policy(v):
            raise ValueError(
                "كلمة المرور يجب أن تحتوي على 8 أحرف على الأقل، "
                "حرف كبير وحرف صغير ورقم واحد على الأقل"
            )
        return v
