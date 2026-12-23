/**
 * الهدف: أنواع TypeScript المطابقة تمامًا لـ Pydantic Schemas في الباك-إند
 * (backend/app/schemas/user.py, department.py, role.py, audit_log.py) — مصدر
 * واحد للحقيقة حول شكل بيانات الـ API، لتفادي أي اختلاف بين الطرفين.
 */

export type UserStatus = 'active' | 'suspended'

/** أسماء الأدوار النظامية الخمسة الثابتة (is_system=true) — بقية الأدوار مخصَّصة وتُنشأ من الواجهة. */
export type SystemRoleName =
  | 'super_admin'
  | 'admin'
  | 'executive_president'
  | 'executive_office_manager'
  | 'executive_office_secretary'

export interface RoleSummary {
  role_id: string
  name: string
  description: string | null
  is_super_admin: boolean
}

/** 'system' لصلاحيات System Roles العادية، أو 'committee' لصلاحيات "أدوار اللجان" (راجعي db/migrations/0016). */
export type PermissionKind = 'system' | 'committee'

export interface Permission {
  permission_id: string
  code: string
  category: string
  label_ar: string
  sort_order: number
  is_enforced: boolean
  kind: PermissionKind
}

/** نطاقات الوصول المدعومة — راجعي db/migrations/0014 وbackend/app/models/role.py. */
/**
 * department_tree (migration 0048): "إدارته وما تحتها" — إدارة المستخدم وكل
 * الإدارات التابعة لها. department يبقى "إدارته فقط".
 */
export type PermissionScope = 'own' | 'department' | 'department_tree' | 'all'

/** صلاحية دور معيّن، مع نطاق الوصول الفعلي الممنوح لها (مراجعة لاما 2026-08-30). */
export interface RolePermission extends Permission {
  scope: PermissionScope
}

/** 'user' لدور نظامي عادي (يظهر عند إنشاء مستخدم)، أو 'committee' لـ"رئيس اللجنة"/"عضو اللجنة" (لا يظهر هناك إطلاقًا). */
export type RoleKind = 'user' | 'committee'

/** 'chair'/'member' لدوري اللجان الثابتين فقط، وnull لكل الأدوار النظامية. */
export type CommitteeRoleSlug = 'chair' | 'member' | 'secretary' | null

export interface Role {
  role_id: string
  name: string
  description: string | null
  is_system: boolean
  is_super_admin: boolean
  kind: RoleKind
  committee_role_slug: CommitteeRoleSlug
  created_at: string
  updated_at: string
  permissions: RolePermission[]
  permission_count: number
  user_count: number
}

/** شكل خفيف للدور (GET /roles/options) — للقوائم المنسدلة والفلاتر فقط، بدون
 * الصلاحيات والعدّادات (تحسين أداء 2026-10-28). */
export type RoleOption = Omit<Role, 'permissions' | 'permission_count' | 'user_count'>

export interface RoleCreatePayload {
  name: string
  description: string | null
  permission_codes: string[]
  /** {كود_الصلاحية: نطاقها} اختياري — أي كود غير مذكور يأخذ 'all' افتراضيًا. */
  permission_scopes?: Record<string, PermissionScope>
}

export interface RoleUpdatePayload {
  name?: string
  description?: string | null
  permission_codes?: string[]
  permission_scopes?: Record<string, PermissionScope>
}

export interface DepartmentManager {
  user_id: string
  first_name: string
  middle_name: string
  last_name: string
  email: string
}

export interface Department {
  dep_id: string
  name: string
  code: string | null
  description: string | null
  manager: DepartmentManager | null
  /** الإدارة الأم (migration 0048) — null = إدارة بالمستوى الأعلى. */
  parent_dep_id?: string | null
  created_at: string
  updated_at: string
}

export interface JobTitle {
  job_title_id: string
  name: string
  created_at: string
  updated_at: string
}

export interface JobTitleCreatePayload {
  name: string
}

export interface JobTitleUpdatePayload {
  name: string
}

export interface User {
  user_id: string
  first_name: string
  middle_name: string
  last_name: string
  username: string
  email: string
  /** الدور الحالي (Active Role) — كل الصلاحيات منه (تعدد الأدوار، migration 0046). */
  role: RoleSummary | null
  /**
   * كل أدوار المستخدم المسندة (بما فيها الحالي) — تعدد الأدوار، migration 0046.
   * null/غائب حين لا يحمّلها المسار بالباك-إند (مثل أعضاء الإدارة) — استخدمي
   * assignedRoles() من @/lib/utils بدل قراءة هذا الحقل مباشرة.
   */
  roles?: RoleSummary[] | null
  /** الإدارة الأساسية (migration 0052) — للعرض. بقية إداراته في assignments. */
  dep_id: string | null
  department: Department | null
  /**
   * تعيينات المستخدم (إدارة + دور) — migration 0052. null/غائب حين لا يحمّلها
   * المسار (مثل أعضاء الإدارة) — النموذج يجلب تفاصيل المستخدم وقتها.
   */
  assignments?: UserAssignment[] | null
  /** أسماء كل إداراته (الأساسية أولًا) — للعرض مجمّعة. غائب في المسارات القديمة. */
  department_names?: string[]
  job_title_id: string | null
  job_title: JobTitle | null
  status: UserStatus
  must_change_password: boolean
  last_login_at: string | null
  created_at: string
  updated_at: string
  /** حساب ضيف مؤقت من خارج المنصة (migration 0047) — يرى غرفة اجتماعه فقط. */
  is_guest?: boolean
  guest_meeting_id?: string | null
}

export interface UserDetail extends User {
  permissions: string[]
  /**
   * {كود_الصلاحية: نطاقها (own/department/all)} — مراجعة لاما 2026-08-31
   * (بلاغ خطأ): permissions وحدها (وجود/عدم) لا تكفي لإظهار/إخفاء
   * إجراءات مقيَّدة بنطاق بشكل صحيح (مثال: زر "إرجاع لمقدّم الطلب" بطلبات
   * تشكيل اللجان — نطاق department/all فقط). استخدمي scopeFor() من
   * @/lib/utils بدل قراءة هذا الحقل مباشرة.
   */
  permission_scopes: Record<string, PermissionScope>
  /**
   * مراجعة لاما 2026-09-01 (بلاغ خطأ): true لو يملك المستخدم صلاحية
   * committees.view ضمن دور أي لجنة هو عضو/رئيس فيها فعليًا (بغض النظر
   * عن permissions أعلاه، المشتقة من System Role فقط ولا تعكس عضوية
   * اللجنة). استخدميه لإظهار قسم "اللجان" بالقائمة الجانبية والسماح
   * بالوصول لمساره — وليس permissions.includes('committees.view') وحدها.
   */
  has_committee_membership_access: boolean
  /**
   * قرار توحيد سلوك القائمة الجانبية بين "اللجان" و"الاجتماعات"
   * (2026-09-01): true لو المستخدم عضو أو رئيس بأي لجنة معتمدة إطلاقًا —
   * بدون فحص أي كود صلاحية داخل دور عضويته (أبسط من الحقل أعلاه عمدًا).
   * استخدميه فقط لإظهار رابط/مسار "الاجتماعات" — القائمة الفعلية قد ترجع
   * فارغة رغم true هنا، إن لم تُمنح meetings.view بعد لدور اللجنة.
   */
  has_any_committee_membership: boolean
  /**
   * بلاغ لجين 2026-11-01: نفس فكرة has_committee_membership_access أعلاه
   * بالضبط (فحص دقيق لكود الصلاحية داخل دور اللجنة، وليس مجرد عضوية) —
   * لكن بكود "اللجنة" committee.documents.view بدل committees.view.
   * استخدميه لإظهار رابط "الوثائق" بالقائمة الجانبية والسماح بالوصول
   * لمساره لرئيس/عضو لجنة بدون documents.view/documents.search على
   * مستوى System Role.
   */
  has_committee_documents_view_access: boolean
  /**
   * تعدد الأدوار (migration 0046): {role_id: أكواد صلاحيات ذلك الدور} لكل
   * دور من أدوار المستخدم — يُعبَّأ فقط بـ/users/me ورد الدخول. يُستخدم
   * لاقتراح "التبديل لدور يفتح هذه الصفحة" (ProtectedRoute) — لا يمنح أي
   * صلاحية؛ الباك-إند يفحص الدور الحالي فقط. اختياري: جلسات محفوظة قبل الميزة.
   */
  roles_permissions?: Record<string, string[]>
  /**
   * الوحدات المفعلة على الخادم (المرحلة 0 — 2026-12-02) — تأتي مع /users/me
   * ورد الدخول. تُستخدم لإظهار فتحات الوحدات فقط (src/components/Slot.tsx)؛
   * لا تمنح أي صلاحية. اختياري: جلسات محفوظة قبل الميزة.
   */
  enabled_modules?: string[]
  /**
   * أعلام من الوحدات المفعلة (نقطة التوسعة users.profile.flags — 2026-12-06). للعرض فقط،
   * والحماية في الخادم. المعروفة حاليًا (من وحدة الحوكمة):
   * - decision_dates_optional: تاريخا القرار اختياريان في فورم القرار.
   * - decisions_secretary_can_issue: أمين السر يصدر القرار ويعتمده مثل الرئيس.
   * - decisions_inbox: جهة مستلمة للقرارات (أو وصله قرار مسند أو معمّم) — رابط "القرارات" يظهر له حتى بدون صلاحية عرضها.
   * - tasks_inbox: جهة مستلمة لمهام الجهات — رابط "المهام" يظهر له حتى بدون صلاحية عرضها.
   * - governance_member: هو أو لجنته أو إدارته جهة مفعّلة — يشوف تبويب "قرارات الاجتماعات".
   */
  feature_flags?: Record<string, boolean>
}

/** مرجع مختصر لإدارة — الإدارة الأم بصفحة التفاصيل. */
export interface DepartmentRef {
  dep_id: string
  name: string
  code: string | null
}

/** إدارة تابعة مع عدد أعضائها — قائمة التوابع بصفحة تفاصيل الإدارة الأم. */
export interface DepartmentChild extends Department {
  member_count: number
}

export interface DepartmentDetail extends Department {
  member_count: number
  members: User[]
  /** الإدارة الأم لو كانت هذه تابعة (migration 0048). */
  parent?: DepartmentRef | null
  /** الإدارات التابعة لو كانت هذه أمًّا (migration 0048). */
  children?: DepartmentChild[]
}

/** تعيين: دور نظامي على إدارة (migration 0052). */
export interface UserAssignment {
  role: RoleSummary
  department: { dep_id: string; name: string; parent_dep_id: string | null }
}

/** تعيين بالطلب — dep_id = null ⇒ دور بلا إدارة محددة (نطاقه على الإدارة الأساسية). */
export interface UserAssignmentInput {
  role_id: string
  dep_id: string | null
}

export interface UserCreatePayload {
  first_name: string
  middle_name: string
  last_name: string
  username: string
  email: string
  password: string
  /**
   * أدوار المستخدم (تعدد الأدوار، migration 0046) — دور واحد أو أكثر، أو []
   * بلا دور (مراجعة لاما 2026-08-30). أول دور = دوره الحالي عند أول دخول.
   */
  role_ids?: string[]
  /** الإدارة الأساسية — مع assignments: الافتراضي أول إدارة بالتعيينات. */
  dep_id: string | null
  job_title_id: string | null
  status: UserStatus
  /** تعدد الإدارات (migration 0052): لو أُرسلت تحلّ محل role_ids. أول تعيين = الدور الحالي. */
  assignments?: UserAssignmentInput[]
}

export interface UserUpdatePayload {
  first_name?: string
  middle_name?: string
  last_name?: string
  email?: string
  /**
   * استبدال أدوار المستخدم بالكامل (تعدد الأدوار، migration 0046): [] = إزالة
   * كل أدواره، غائب = بلا تغيير. دوره الحالي يبقى لو ما زال ضمنها، وإلا يصير
   * أول دور بالقائمة.
   */
  role_ids?: string[]
  dep_id?: string | null
  job_title_id?: string | null
  /** تعدد الإدارات (migration 0052): استبدال الأدوار والتعيينات بالكامل — غائب = بلا تغيير. */
  assignments?: UserAssignmentInput[]
}

export interface DepartmentCreatePayload {
  name: string
  code: string
  description: string | null
  manager_user_id: string
  /** أعضاء يُضافون للإدارة من نفس نموذج الإنشاء (اختياري) — المسؤول يُضاف تلقائيًا دائمًا. */
  member_user_ids?: string[]
  /** الإدارة الأم (اختياري، migration 0048) — غيابه/null = إدارة بالمستوى الأعلى. */
  parent_dep_id?: string | null
}

export interface DepartmentUpdatePayload {
  name?: string
  code?: string
  description?: string | null
  manager_user_id?: string
  /** غائب = بلا تغيير، null = فكّها من إدارتها الأم، معرّف = نقلها تحتها (migration 0048). */
  parent_dep_id?: string | null
}

export interface LoginPayload {
  username: string
  password: string
}

/** استجابة GET /auth/login-options — إعدادات الدخول بحساب Microsoft (عامة، ليست أسرارًا). */
export interface LoginOptions {
  microsoft_enabled: boolean
  microsoft_client_id: string | null
  microsoft_tenant_id: string | null
  /** نطاقات بريد الشركة: من يكتب بريدًا منها يُحوَّل لـMicrosoft تلقائيًا. */
  microsoft_domains: string[]
}

/** طريقة دخول الجلسة الحالية — microsoft تعني إن المتصفح فيه حساب Microsoft
 *  حق نفس المستخدم، فالاجتماعات تفتح بهويته بدون نافذة. */
export type AuthMethod = 'password' | 'microsoft'

export interface TokenResponse {
  access_token: string
  refresh_token: string
  token_type: string
  must_change_password: boolean
  /** رد تسجيل الدخول فقط: نفس شكل GET /users/me (يوفّر طلبًا متتابعًا بعد الدخول). */
  user?: UserDetail | null
}

export interface AuditLogEntry {
  log_id: string
  actor_name: string | null
  /** الصفة (الدور الحالي) اللي نُفّذت بها العملية — null للسجلات القديمة. */
  actor_role_name?: string | null
  action_type: string
  target_type: string
  target_id: string
  metadata: Record<string, unknown> | null
  created_at: string
}

export interface AuditLogPage {
  items: AuditLogEntry[]
  total: number
  limit: number
  offset: number
}

/** شكل خطأ موحّد قادم من FastAPI (HTTPException.detail) أو Pydantic (422). */
export interface ApiErrorShape {
  detail:
    | string
    | { msg: string; loc?: (string | number)[] }[]
}

/**
 * أنواع وحدة "طلبات تشكيل اللجان" — مطابقة تمامًا لـ
 * backend/app/schemas/committee.py وbackend/app/models/committee_request.py
 * (Phase 2، مصحَّحة بـ PR #15). راجعي project_memory:
 * phase2-committee-formation-requests.md لآلة الحالة الكاملة والقرارات
 * الموثّقة قبل أي تعديل على هذه الأنواع.
 */
export type CommitteeRequestStatus =
  | 'draft'
  /** لدى مدير الإدارة — لطلبات المستخدمين فقط (migration 0056). */
  | 'department_review'
  | 'submitted'
  | 'under_review'
  | 'returned'
  | 'pending_approval'
  | 'approved'
  | 'rejected'

export interface CommitteeMemberUser {
  user_id: string
  first_name: string
  middle_name: string
  last_name: string
  email: string
  /** ضيف من خارج المنصة (Meeting.guests — migration 0047). */
  is_guest?: boolean
}

/**
 * نفس CommitteeMemberUser + المسمى الوظيفي والإدارة الحاليان — تُستخدم
 * فقط بحقل proposed_members (راجعي ProposedMemberOut بالباك-إند). null
 * تعني بلا مسمى وظيفي/إدارة محدَّدين حاليًا لهذا المستخدم.
 */
export interface ProposedMember extends CommitteeMemberUser {
  job_title: string | null
  department: string | null
}

/**
 * نوع مدة اللجنة — مطابق لـ CommitteeDurationType بالباك-إند (الهجرة 0037):
 * مؤقتة بتاريخي بداية ونهاية، أو دائمة بلا تواريخ (تواريخها null).
 */
export type CommitteeDurationType = 'temporary' | 'permanent'

/** إدارة طلب التشكيل (RequestDepartmentOut بالباك-إند). */
export interface RequestDepartment {
  dep_id: string
  name: string
}

/** خطوة في تسلسل الطلب — تطابق CommitteeRequestStepOut بالباك-إند (migration 0057). */
export interface CommitteeRequestStep {
  step_id: string
  action:
    | 'sent_to_department'
    | 'sent_to_office'
    | 'returned_to_requester'
    | 'returned_to_department'
    | 'escalated'
    | 'returned_to_office'
    | 'approved'
    | 'rejected'
  actor: CommitteeMemberUser
  /** صفة الفاعل وقت الخطوة. */
  actor_role_name: string | null
  /** ملاحظة الإرسال (اختيارية) أو سبب الإرجاع/الرفض. */
  note: string | null
  created_at: string
}

export interface CommitteeFormationRequest {
  request_id: string
  committee_name: string
  statement: string | null
  duration_type: CommitteeDurationType
  /** null للجنة الدائمة. */
  start_date: string | null
  end_date: string | null
  status: CommitteeRequestStatus
  requester: CommitteeMemberUser
  proposed_members: ProposedMember[]
  chair_user_id: string | null
  chair: CommitteeMemberUser | null
  secretary_user_id: string | null
  secretary: CommitteeMemberUser | null
  /** معرّف اللجنة المعتمدة الناتجة عن هذا الطلب — null قبل الاعتماد (approved فقط). */
  committee_id: string | null
  rejection_reason: string | null
  return_reason: string | null
  /** آخر من رفع الطلب للرئيس التنفيذي من المكتب التنفيذي — null لو لم يُرفع بعد (2026-11-01). */
  escalator: CommitteeMemberUser | null
  escalated_at: string | null
  /** إدارة الطلب المرفوع عن طريق مدير الإدارة — null لطلب أنشأه الآدمن مباشرة. */
  department: RequestDepartment | null
  /** مدير الإدارة الذي أرسل الطلب للمكتب. */
  forwarder: CommitteeMemberUser | null
  forwarded_at: string | null
  /** هل المستخدم الحالي مدير إدارة هذا الطلب؟ (يحسبها الباك-إند). */
  can_department_review: boolean
  /** null في القوائم، ولمقدّم الطلب المرفوع عن طريق مدير الإدارة. */
  steps: CommitteeRequestStep[] | null
  created_at: string
  updated_at: string
}

export interface CommitteeFormationRequestCreatePayload {
  committee_name: string
  statement: string | null
  duration_type: CommitteeDurationType
  /** null للجنة الدائمة. */
  start_date: string | null
  end_date: string | null
  proposed_member_ids: string[]
  chair_user_id: string
  /** اختياري — null يعني بلا أمين سر محدَّد. */
  secretary_user_id: string | null
  /** لمن في أكثر من إدارة — يتجاهلها الباك-إند لطلب الآدمن المباشر. */
  dep_id?: string
}

export interface CommitteeFormationRequestUpdatePayload {
  dep_id?: string
  committee_name?: string
  statement?: string | null
  duration_type?: CommitteeDurationType
  start_date?: string | null
  end_date?: string | null
  proposed_member_ids?: string[]
  chair_user_id?: string
  secretary_user_id?: string | null
}

/** دور اللجنة (رئيس/عضو) — نسخة مختصرة تُستخدم داخل CommitteeMemberRole فقط. */
export interface CommitteeRoleSummary {
  role_id: string
  name: string
  committee_role_slug: CommitteeRoleSlug
}

/** عضو اللجنة مع دوره داخلها تحديدًا — مراجعة لاما 2026-08-31 ("أدوار اللجان"). */
export interface CommitteeMemberRole {
  user: CommitteeMemberUser
  committee_role: CommitteeRoleSummary
}

/** اللجنة المعتمدة رسميًا — سطح قراءة بسيط فقط (Phase 5 لاحقًا لإدارتها الكاملة). */
/** سجل تغييرات اللجنة (migration 0050) — من غيّر، وش تغيّر، ومتى. */
export type CommitteeChangeType =
  | 'member_added'
  | 'member_removed'
  | 'chair_changed'
  | 'secretary_changed'
  | 'period_extended'

export interface CommitteeChange {
  change_id: string
  change_type: CommitteeChangeType
  subject_user: CommitteeMemberUser | null
  previous_user: CommitteeMemberUser | null
  details: { previous_end_date?: string; new_end_date?: string; was_secretary?: boolean }
  reason: string | null
  changed_by_user: CommitteeMemberUser
  created_at: string
}

/** وش يقدر المستخدم الحالي يسوي على اللجنة — للواجهة فقط (الفحص الفعلي بالباك-إند). */
export interface CommitteeCapabilities {
  can_add_members: boolean
  can_remove_members: boolean
  can_change_roles: boolean
  can_extend: boolean
  can_view_history: boolean
}

export interface Committee {
  committee_id: string
  name: string
  statement: string | null
  duration_type: CommitteeDurationType
  /** null للجنة الدائمة. */
  start_date: string | null
  end_date: string | null
  source_request_id: string
  members: CommitteeMemberUser[]
  /** نفس الأعضاء أعلاه، لكن مع دور كل واحد منهم داخل هذه اللجنة تحديدًا. */
  member_roles: CommitteeMemberRole[]
  chair_user_id: string | null
  chair: CommitteeMemberUser | null
  secretary_user_id: string | null
  secretary: CommitteeMemberUser | null
  created_at: string
  /** الحالة الزمنية المحسوبة (upcoming/ongoing/ended) — راجعي Committee.lifecycle_state_today بالباك-إند. */
  lifecycle_state: 'upcoming' | 'ongoing' | 'ended'
}

/**
 * أنواع وحدة "إدارة الوثائق" — مطابقة تمامًا لـ
 * backend/app/schemas/document.py وbackend/app/models/document.py.
 * الرفع نفسه (POST /documents) لا يمر بـ JSON بل multipart/form-data —
 * لهذا لا يوجد DocumentCreatePayload هنا (يُبنى FormData مباشرة في
 * DocumentFormModal)، بعكس DocumentUpdatePayload (تعديل Metadata فقط،
 * JSON عادي — لا يوجد استبدال للملف نفسه في هذه المرحلة).
 */
export type DocumentCategoryScope = 'global' | 'department'

export type DocumentStatus = 'active' | 'archived'

/**
 * "قسم" الوثيقة لعنصر التحكم المُقسَّم بأعلى صفحة "الوثائق" (الكل/عامة/
 * إدارتي/لجاني/شورك معي) — مطابق تمامًا لـDocumentScopeFilter بالباك-إند
 * (backend/app/services/document_service.py) — راجعي GET /documents?scope=.
 */
export type DocumentScopeFilter = 'public' | 'department' | 'committee' | 'shared'

export interface DocumentCategory {
  category_id: string
  name: string
  scope: DocumentCategoryScope
  department_id: string | null
  created_at: string
  updated_at: string
}

export interface DocumentCategoryCreatePayload {
  name: string
  scope: DocumentCategoryScope
  department_id: string | null
}

export interface DocumentCategoryUpdatePayload {
  name: string
}

export interface DocumentUploaderSummary {
  user_id: string
  first_name: string
  middle_name: string
  last_name: string
}

export interface DocumentVisibleDepartment {
  dep_id: string
  name: string
}

export interface DocumentVisibleCommittee {
  committee_id: string
  name: string
  /** قادمة/جارية/منتهية — محسوبة بالباك-إند من start_date/end_date وقت الاستعلام. */
  lifecycle_state: 'upcoming' | 'ongoing' | 'ended'
}

export interface DocumentVisibleUser {
  user_id: string
  first_name: string
  middle_name: string
  last_name: string
}

export interface Document {
  document_id: string
  title: string
  description: string | null
  file_name: string
  mime_type: string
  file_size_bytes: number
  category: DocumentCategory | null
  status: DocumentStatus
  is_public: boolean
  uploader: DocumentUploaderSummary
  visible_departments: DocumentVisibleDepartment[]
  visible_committees: DocumentVisibleCommittee[]
  visible_users: DocumentVisibleUser[]
  created_at: string
  updated_at: string
}

/**
 * الإدارات واللجان اللي يحق للمستخدم الحالي إتاحة وثيقة لها عند الرفع
 * (مبدأ أقل صلاحية ممكنة) — راجعي GET /documents/publish-targets
 * وbackend/app/services/document_service.py::get_publish_targets.
 */
export interface DocumentPublishTargets {
  departments: DocumentVisibleDepartment[]
  committees: DocumentVisibleCommittee[]
}

/** كل الحقول اختيارية: الحقل المتروك undefined لا يُرسَل ولا يُعدَّل. */
export interface DocumentUpdatePayload {
  title?: string
  description?: string | null
  category_id?: string | null
  is_public?: boolean
  department_ids?: string[]
  committee_ids?: string[]
  user_ids?: string[]
}

/**
 * وثيقة استُخدمت فعليًا لبناء إجابة الشات الذكي — تُستخدم بالواجهة كرابط
 * ينقل المستخدم لصفحة تلك الوثيقة مباشرة. راجعي backend
 * app/schemas/document.py::DocumentChatSourceOut.
 */
export interface DocumentChatSource {
  document_id: string
  title: string
}

/**
 * رد الشات الذكي داخل الوثائق — نفس الشكل لشات وثيقة واحدة (POST
 * /documents/{document_id}/ask) وشات كل الوثائق (POST /documents/ask).
 * راجعي backend app/schemas/document.py::DocumentChatResponse.
 * conversation_id: معرّف المحادثة (جديدة أو مستمرة) — يُرسَل بالسؤال
 * التالي بنفس المحادثة عبر DocumentChatRequest.conversation_id.
 */
export interface DocumentChatResponse {
  answer: string
  sources: DocumentChatSource[]
  conversation_id: string
}

/**
 * محادثة "البحث الذكي" محفوظة بدون رسائلها — عنصر قائمة الـSidebar.
 * document_id: null يعني محادثة الشات العام (كل الوثائق)، وإلا محادثة
 * وثيقة محددة. راجعي backend app/schemas/document.py::DocumentChatConversationOut.
 */
export interface DocumentChatConversation {
  conversation_id: string
  document_id: string | null
  title: string | null
  created_at: string
  updated_at: string
}

/**
 * رسالة واحدة ضمن محادثة محفوظة. راجعي backend
 * app/schemas/document.py::DocumentChatMessageOut.
 */
export interface DocumentChatMessage {
  message_id: string
  role: 'user' | 'assistant'
  content: string
  sources: DocumentChatSource[] | null
  created_at: string
}

/**
 * نفس DocumentChatConversation + كامل رسائلها — عند فتح محادثة محدَّدة من
 * الـSidebar. راجعي backend app/schemas/document.py::DocumentChatConversationDetailOut.
 */
export interface DocumentChatConversationDetail extends DocumentChatConversation {
  messages: DocumentChatMessage[]
}

/**
 * سطر تعريفي خفيف — موظف من إدارة المستخدم الحالي عضو بلجنة رئيسها من
 * إدارة ثانية (أو بدون إدارة معروفة). مراجعة لاما 2026-08-30 (الجولة
 * الثالثة). عمدًا بدون بقية تفاصيل اللجنة — راجعي
 * backend/app/schemas/committee.py::DepartmentMemberElsewhereOut.
 */
export interface DepartmentMemberElsewhere {
  member: CommitteeMemberUser
  committee_id: string
  committee_name: string
  department_name: string | null
}

/**
 * أنواع وحدة "إدارة الاجتماعات" — مطابقة تمامًا لـ
 * backend/app/schemas/meeting.py وbackend/app/models/meeting.py.
 * الاجتماعات عن بعد (mode='remote') تُعقد عبر Microsoft Teams (migration
 * 0041) — الواجهة لا تعرض فيديو بنفسها: تطلب رابط الانضمام (TeamsJoinResponse)
 * وتفتحه بتيمز. أُزيل تكامل Agora السابق بالكامل 2026-11-02.
 *
 * تحديث 2026-09-01 (قرارات صاحبة المشروع):
 * - meeting_type (نص حر) → mode (عن بعد/حضوري، ENUM حقيقي) + location.
 * - لا يوجد حقل مشاركين بالإنشاء/التعديل — يُشتقّون تلقائيًا من عضوية
 *   اللجنة بالكامل بطبقة الخدمة (Meeting.participants أدناه حقل قراءة
 *   فقط بالنتيجة، وليس بالـPayload).
 * - مرفقات الاجتماع (عرض تقديمي + مرفقات عامة) عبر document_links —
 *   أنواعها بأسفل هذا القسم (MeetingAttachmentKind/MeetingAttachment).
 *
 * تحديث 2026-09-05 (قرار موثّق مع لاما): scheduled_end_at إلزامي عند
 * الإنشاء — راجعي MeetingCreatePayload.
 */
export type MeetingStatus = 'upcoming' | 'ongoing' | 'finished' | 'recorded'
export type MeetingMode = 'remote' | 'in_person'

export interface MeetingAgendaItem {
  agenda_item_id: string
  meeting_id: string
  title: string
  description: string | null
  sort_order: number
  created_at: string
  updated_at: string
}

export interface MeetingAgendaItemCreatePayload {
  title: string
  description?: string | null
  sort_order?: number
}

export interface MeetingAgendaItemUpdatePayload {
  title?: string
  description?: string | null
  sort_order?: number
}

export interface Meeting {
  meeting_id: string
  committee_id: string
  title: string
  description: string | null
  mode: MeetingMode
  location: string | null
  scheduled_at: string
  /** وقت النهاية المخطَّط عند الجدولة — null فقط للاجتماعات القديمة قبل هذا الحقل (migration 0023). */
  scheduled_end_at: string | null
  status: MeetingStatus
  /** أول وقت طُلب فيه رابط الانضمام لتيمز — null لو ما بدأ الاجتماع بعد. معلوماتي فقط، لا يغيّر status. */
  started_at: string | null
  /** للبيانات القديمة فقط (آخر مغادرة بغرفة Agora السابقة) — لم يعد يُحدَّث. */
  ended_at: string | null
  /** هل للاجتماع اجتماع Microsoft Teams مرتبط (migration 0041) — يحدد ظهور زر "الانضمام عبر تيمز".
   * الرابط نفسه لا يأتي هنا: يُطلب من getTeamsJoinUrl بعد فحص الصلاحية بالباك-إند. */
  has_teams_meeting: boolean
  creator: CommitteeMemberUser
  participants: CommitteeMemberUser[]
  agenda_items: MeetingAgendaItem[]
  created_at: string
  updated_at: string
  /** الضيوف المقبولون من خارج المنصة (migration 0047) — غائب بالردود القديمة. */
  guests?: CommitteeMemberUser[]
}

/**
 * عنصر قائمة الاجتماعات (GET /meetings) — يقابل MeetingListItem بالباك-إند
 * (إعادة هيكلة 2026-10-24). نفس حقول Meeting بدون التفاصيل الثقيلة
 * (creator/participants/agenda_items) التي كانت تُحمَّل لكل اجتماع بالقائمة
 * رغم أن القائمة لا تعرض منها إلا عدد المشاركين — صار participant_count.
 * التفاصيل الكاملة تبقى من GET /meetings/{id} (Meeting).
 */
export type MeetingListItem = Omit<Meeting, 'creator' | 'participants' | 'agenda_items' | 'has_teams_meeting'> & {
  participant_count: number
}

export interface MeetingCreatePayload {
  committee_id: string
  title: string
  description?: string | null
  mode: MeetingMode
  /** إلزامي لو in_person، ويجب تركه undefined/null لو remote — راجعي MeetingFormModal. */
  location?: string | null
  scheduled_at: string
  /** إلزامي — لا يمكن إنشاء اجتماع بلا وقت نهاية معروف (قرار 2026-09-05). يجب أن يكون بعد scheduled_at. */
  scheduled_end_at: string
  agenda_items?: MeetingAgendaItemCreatePayload[]
}

/** استجابة GET /meetings/{id}/teams/join — رابط الانضمام لاجتماع Teams (للمشاركين فقط). */
/** استجابة POST /meetings/{id}/teams/call-token (تجربة الانضمام المدمج عبر
 * Azure Communication Services) — تُمرَّر لـ@azure/communication-calling. */
export interface TeamsCallTokenResponse {
  token: string
  expires_on: string
  join_url: string
  display_name: string
  /** teams_user: دخل بحساب Microsoft حق الشركة (باسمه وبدون Lobby)، guest: ضيف. */
  identity: 'teams_user' | 'guest'
}

/** GET /meetings/{id}/insights — إحصائيات الاجتماع (قرار لاما 2026-11-03). */
export interface MeetingInsights {
  duration_seconds: number | null
  attended_members: number
  total_members: number
  /** مدة الكلام تقديرية من عدد كلمات الترجمة النصية. */
  speakers: { user_id: string | null; name: string; estimated_seconds: number; segments: number }[]
  agenda: { agenda_item_id: string; title: string; actual_seconds: number; planned_seconds: number | null }[]
  has_transcript: boolean
}

/** سطر جدول الحضور التلقائي (GET /meetings/{id}/attendance). last_left_at=null ⇒ لسا داخل. */
export interface MeetingAttendanceRow {
  user: CommitteeMemberUser
  first_joined_at: string
  last_left_at: string | null
  total_seconds: number
  sessions: number
}

/** عنصر GET /meetings/{id}/teams/known-guests — ضيف دخل من المنصة (عضو مصرّح له). */
export interface TeamsKnownGuest {
  acs_user_id: string
  user_id: string
  display_name: string
}

export interface TeamsJoinResponse {
  join_url: string
}

/** عنصر GET /meetings/{id}/teams/recordings — تسجيل Teams واحد (المحتوى يُجلب بـfetchTeamsRecordingBlob). */
export interface TeamsRecording {
  recording_id: string
  created_at: string | null
}

export interface MeetingUpdatePayload {
  title?: string
  description?: string | null
  mode?: MeetingMode
  location?: string | null
  scheduled_at?: string
  scheduled_end_at?: string
}

/** قسما مرفقات الاجتماع — يقابلان linked_entity_type بجدول document_links بالباك-إند. */
export type MeetingAttachmentKind = 'presentation' | 'attachment'

export interface MeetingAttachment {
  document_id: string
  /** 'agenda' = مرفق بند جدول أعمال (2026-11-01) — يُرفع عبر مسار البند لا مسار الاجتماع. */
  kind: MeetingAttachmentKind | 'agenda'
  /** البند المرتبط (kind='agenda' فقط). */
  agenda_item_id?: string | null
  title: string
  file_name: string
  mime_type: string
  file_size_bytes: number
  uploaded_by: CommitteeMemberUser
  linked_at: string
}

/**
 * محادثة الاجتماع + القناة اللحظية (WebSocket) — راجعي رأس
 * db/migrations/0026_meeting_realtime.sql وhooks/useMeetingRealtime.ts
 * للتصميم الكامل (قرار موثّق مع لاما 2026-09-06: WebSocket حقيقي بدل
 * Polling لهذه القناة تحديدًا).
 */
export interface MeetingChatMessage {
  message_id: string
  meeting_id: string
  body: string
  sender: CommitteeMemberUser
  created_at: string
}

/** أحداث البث القادمة عبر WebSocket من meeting_live_socket بالباك-إند — كلها عابرة (غير مخزَّنة) عدا chat.message. */
export type MeetingRealtimeEvent =
  | { type: 'chat.message'; message: MeetingChatMessage }
  | { type: 'hand.raised'; user_id: string; full_name: string }
  | { type: 'hand.lowered'; user_id: string }
  | { type: 'agenda.discussing'; agenda_item_id: string; title: string }
  | { type: 'presence.joined'; user_id: string; full_name: string }
  | { type: 'presence.left'; user_id: string; full_name: string }
  | { type: 'minutes.editing'; user_id: string; full_name: string; section_id: string }
  | { type: 'minutes.updated'; user_id: string; full_name: string; sections: MinutesSection[] }

/**
 * التسجيل الصوتي + المسودة بالذكاء الاصطناعي (Gemini) — راجعي رأس
 * db/migrations/0025_meeting_recordings_and_drafts.sql وapp/schemas/
 * meeting_draft.py بالباك-إند. يتطلبان meetings.record_audio /
 * meetings.draft.summarize / meetings.draft.view — لذلك MeetingDetailPage.tsx
 * (قسم "التسجيل والمسودة") يتعامل مع 403 كحالة "لا صلاحية" عادية، لا كخطأ.
 */
export type MeetingDraftStatus = 'pending' | 'processing' | 'completed' | 'failed'

export interface MeetingRecording {
  recording_id: string
  file_name: string
  mime_type: string
  file_size_bytes: number
  duration_seconds: number | null
  recorded_by: CommitteeMemberUser
  recorded_at: string
}

export interface MeetingDraftTranscriptSegment {
  speaker: string
  start_time: string
  text: string
}

export interface MeetingDraftDecisionItem {
  text: string
  proposed_by: string | null
  approved: boolean | null
}

export interface MeetingDraftActionItem {
  text: string
  assignee: string | null
  due_date: string | null
}

export interface MeetingDraftRecommendationItem {
  text: string
  proposed_by: string | null
}

export interface MeetingDraftOpenItem {
  text: string
  raised_by: string | null
}

export type MeetingDraftComplianceSeverity = 'مرتفع' | 'متوسط' | 'منخفض'

export interface MeetingDraftComplianceNote {
  text: string
  severity: MeetingDraftComplianceSeverity | string | null
}

export type MeetingExtractedItemSource = 'ai' | 'manual'
export type MeetingExtractedItemStatus = 'pending' | 'assigned_task' | 'assigned_decision'

export interface MeetingExtractedItem {
  item_id: string
  meeting_id: string
  text: string
  source: MeetingExtractedItemSource
  status: MeetingExtractedItemStatus
  linked_task_id: string | null
  linked_decision_id: string | null
  created_by: CommitteeMemberUser
  created_at: string
  updated_at: string
}

/**
 * وحدة "المحاضر" (SRS §7) — راجعي رأس backend/app/services/
 * meeting_minutes_service.py للتصميم الكامل (آلة الحالة، القوالب
 * الثابتة). التحرير التعاوني اللحظي عبر نفس WebSocket المستخدَم للمحادثة
 * (useMeetingRealtime.ts) — أحداث minutes.editing/minutes.updated.
 */
export type MeetingMinutesStage = 'none' | 'preparing' | 'review' | 'approval' | 'signature' | 'completed'
export type MeetingMinutesReviewStatus = 'pending' | 'approved' | 'returned'
export type MinutesTemplateId = 'executive' | 'formal' | 'detailed' | 'general'

/** نوع القسم: "text" للقوالب القديمة (title/body فقط)، والباقي أقسام "القالب
 * العام" المُهيكلة — محتواها في data (راجعي features/meetings/minutes-general/types.ts
 * وbackend/app/services/minutes_general/sections.py). */
export type MinutesSectionKind =
  | 'text'
  | 'header'
  | 'title'
  | 'rich'
  | 'members_table'
  | 'guests_table'
  | 'agenda_table'
  | 'topic'
  | 'closing'
  | 'signatures'
  | 'meta'

export interface MinutesSection {
  id: string
  title: string
  body: string
  order: number
  /** غير موجود بالمحاضر القديمة ⇒ "text". */
  kind?: MinutesSectionKind
  data?: Record<string, unknown> | null
  /** رقم مراجعة القسم (القالب العام) — يُرسل مع التعديل، والقديم يُرفض بـ409. */
  rev?: number
}

export interface MinutesTemplate {
  id: MinutesTemplateId
  name: string
  description: string
  sections: string[]
}

export interface MinutesReviewer {
  reviewer_id: string
  user: CommitteeMemberUser
  status: MeetingMinutesReviewStatus
  comment: string | null
  reviewed_at: string | null
}

export interface MinutesSignature {
  signature_id: string
  user: CommitteeMemberUser
  signed: boolean
  signed_at: string | null
}

export interface MeetingMinutes {
  minutes_id: string
  meeting_id: string
  template_id: MinutesTemplateId | null
  /** اسم القالب المختار جاهزًا من الباك-إند (FR-MIN-003) — متاح لكل من
   * يملك صلاحية عرض المحضر (بمن فيهم الأعضاء)، بخلاف قائمة القوالب
   * الكاملة (minutes/templates) المحمية برئيس اللجنة فقط. null إذا لم
   * يُختر قالب بعد. */
  template_name: string | null
  stage: MeetingMinutesStage
  owner: CommitteeMemberUser | null
  sections: MinutesSection[]
  reviewers: MinutesReviewer[]
  signatures: MinutesSignature[]
  sent_to_review_at: string | null
  approved_at: string | null
  sent_for_signature_at: string | null
  completed_at: string | null
  created_at: string
  updated_at: string
}

export interface MinutesSummary {
  meeting_id: string
  forbidden: boolean
  not_finished_yet: boolean
  stage: MeetingMinutesStage | null
  owner_name: string | null
  reviewers_total: number
  reviewers_approved: number
  approved_at: string | null
  signatures_total: number
  signatures_signed: number
}

/**
 * نسخة خفيفة من Meeting/Committee — حصرًا الحقول التي تستخدمها فعليًا
 * صفحة المحضر (MeetingMinutesPage.tsx)، تقابل MinutesDetailMeetingOut/
 * MinutesDetailCommitteeOut بالباك-إند. راجعي MeetingMinutesDetail أدناه.
 */
export interface MinutesDetailMeeting {
  meeting_id: string
  committee_id: string
  title: string
  description: string | null
  mode: MeetingMode
  location: string | null
  scheduled_at: string
  scheduled_end_at: string | null
  status: MeetingStatus
  participants: CommitteeMemberUser[]
  /** الضيوف المقبولون (migration 0047) — "ضيف خارجي" بقسم الحضور. */
  guests?: CommitteeMemberUser[]
  agenda_items: MeetingAgendaItem[]
  started_at: string | null
  ended_at: string | null
  created_at: string
  updated_at: string
}

export interface MinutesDetailCommittee {
  committee_id: string
  name: string
  chair_user_id: string | null
}

/**
 * استجابة GET /{meeting_id}/minutes/detail — إصلاح أداء (التوصية الثانية
 * بتقرير أداء لاما 2026-09-14): توحّد بيانات الاجتماع واللجنة والمحضر
 * والقوالب والبنود المستخرجة بنداء HTTP واحد بدل 5 طلبات منفصلة كانت
 * MeetingMinutesPage.tsx تطلقها (راجعي useMeetingMinutesDetail
 * بـhooks/useMeetingMinutes.ts).
 */
export interface MeetingMinutesDetail {
  meeting: MinutesDetailMeeting
  committee: MinutesDetailCommittee
  minutes: MeetingMinutes
  templates: MinutesTemplate[]
  extracted_items: MeetingExtractedItem[]
  /** إضافة 2026-09-15 (بلاغ لجين) — محسوبة فعليًا بالباك-إند عبر
   * _has_access (تشمل صلاحية الدور داخل هذي اللجنة تحديدًا، لا رئاسة
   * اللجنة فقط) — راجعي docstring can_edit بـschemas/meeting_minutes.py. */
  can_edit: boolean
  /** إضافة 2026-11-17 (المراجعة اختيارية) — هل يقدر المستخدم يسجّل مراجعة:
   * صلاحية minutes.review + عضوية اللجنة، محسوبة بالباك-إند بنفس قاعدة
   * submit_review (_can_review). */
  can_review: boolean
}

/** مصدر المسودة (migration 0041): تسجيل صوتي مرفوع، أو تفريغ Microsoft Teams الرسمي. */
export type MeetingDraftSource = 'audio_upload' | 'teams_transcript'

export interface MeetingDraft {
  draft_id: string
  meeting_id: string
  status: MeetingDraftStatus
  source: MeetingDraftSource
  error_message: string | null
  full_transcript: MeetingDraftTranscriptSegment[] | null
  summary: string | null
  /** هل يملك المستخدم الحالي صلاحية عرض full_transcript/summary أعلاه —
   * تحديث 2026-09-16 (تفصيل صلاحيات عرض المسودة): القيمة null بالحقل
   * المقابل قد تعني "لا توجد بيانات" أو "لا تملك الصلاحية" — ميّزي بينهما
   * عبر هاتين القيمتين، لا بفحص null وحده. راجعي backend/app/api/v1/
   * meetings.py::_draft_out. */
  can_view_transcript: boolean
  can_view_summary: boolean
  decisions: MeetingDraftDecisionItem[] | null
  action_items: MeetingDraftActionItem[] | null
  key_points: string[] | null
  recommendations: MeetingDraftRecommendationItem[] | null
  open_items: MeetingDraftOpenItem[] | null
  compliance_notes: MeetingDraftComplianceNote[] | null
  generated_by: CommitteeMemberUser
  generated_at: string | null
  created_at: string
  updated_at: string
}

/**
 * أنواع وحدة "إدارة القرارات" — القرارات المستقلة فقط (بدون قرارات
 * مستخرجة من اجتماع بالذكاء الاصطناعي — تُبنى لاحقًا). مطابقة تمامًا
 * لـbackend/app/schemas/decision.py وapp/models/decision.py. راجعي رأس
 * db/migrations/0021_decisions_schema.sql لكل الاجتهادات الموثّقة.
 *
 * تحديث 2026-09-07 (قرار صريح: "الي يحدد بيانات التصويت رئيس اللجنة بس
 * والأعضاء يقررون"): خيارات التصويت لم تعد ثابتة (موافق/غير موافق) —
 * رئيسة اللجنة تكتبها بنفسها عند فتح التصويت، والعضو يصوّت لـoption_id
 * محدَّد بدل قيمة ثابتة. راجعي رأس db/migrations/0025_decision_vote_options.sql.
 *
 * تحديث 2026-11-03: رجعت الخيارات ثابتة (موافق / غير موافق / ممتنع) ويُنشئها
 * الباك-إند — التصويت لا يزال لـoption_id، فبنية البيانات لم تتغيّر.
 */
export type DecisionClassification = 'final' | 'voting'
export type DecisionStatus = 'pending' | 'voting' | 'approved' | 'rejected'

export interface DecisionVoteOption {
  option_id: string
  label: string
  is_approving: boolean
  /** خيار "ممتنع" الثابت — يضيفه الباك-إند تلقائيًا لكل تصويت، وليس من كتابة رئيسة اللجنة. */
  is_abstain: boolean
  sort_order: number
}

export interface DecisionVote {
  voter: CommitteeMemberUser
  option: DecisionVoteOption
  /** سبب الامتناع — يصل فقط لرئيسة اللجنة أو صاحب الصوت نفسه، وإلا null دائمًا. */
  reason: string | null
  voted_at: string
}

export interface Decision {
  decision_id: string
  committee_id: string
  /** الاجتماع المصدر — فقط للقرارات المُنشأة من داخل غرفة الاجتماع (لوحة "القرارات"). null للقرارات المستقلة. */
  meeting_id: string | null
  title: string
  classification: DecisionClassification
  status: DecisionStatus
  /** فارغان ممكن منذ 0054 (التاريخ اختياري مع وحدة الحوكمة — feature_flags.decision_dates_optional). */
  start_date: string | null
  end_date: string | null
  voting_opened_at: string | null
  voting_deadline: string | null
  voting_closed_at: string | null
  rejection_reason: string | null
  creator: CommitteeMemberUser
  assignees: CommitteeMemberUser[]
  vote_options: DecisionVoteOption[]
  votes: DecisionVote[]
  /** من لم يصوّت بعد — لرئيسة اللجنة فقط، وإلا [] دائمًا. */
  non_voters: CommitteeMemberUser[]
  created_at: string
  updated_at: string
}

export interface DecisionCreatePayload {
  committee_id: string
  /** مُرسَل فقط عند الإنشاء من لوحة "القرارات" داخل غرفة الاجتماع — راجعي DecisionsPanel.tsx. */
  meeting_id?: string | null
  title: string
  classification: DecisionClassification
  start_date: string | null
  end_date: string | null
}

export interface DecisionUpdatePayload {
  title?: string
  classification?: DecisionClassification
  /** null = مسح التاريخ (يقبله الخادم فقط إذا كان التاريخ اختياريًا). */
  start_date?: string | null
  end_date?: string | null
}

/** فتح التصويت — options إلزامية (خياران على الأقل)، تكتبها رئيسة اللجنة بالكامل. */
/**
 * تحديث 2026-11-03: خيارات التصويت ثابتة (موافق / غير موافق / ممتنع) يُنشئها
 * الباك-إند بنفسه — لا تُرسل من الواجهة. راجعي features/decisions/FixedVoteOptions.tsx.
 */
export interface DecisionOpenVotingPayload {
  voting_deadline?: string | null
}

/** مرفق اختياري بقرار — بنفس نمط MeetingAttachment تمامًا، بلا kind (نوع واحد فقط). */
export interface DecisionAttachment {
  document_id: string
  title: string
  file_name: string
  mime_type: string
  file_size_bytes: number
  uploaded_by: CommitteeMemberUser
  linked_at: string
}

/**
 * أنواع وحدة "إدارة المهام" — إنشاء مباشر من واجهة المهام فقط (بدون مهام
 * مستخرجة من اجتماع بالذكاء الاصطناعي — تُبنى لاحقًا)، مسؤول واحد فقط لكل
 * مهمة (قرار صاحبة المشروع 2026-09-06). مطابقة تمامًا لـ
 * backend/app/schemas/task.py وapp/models/task.py. راجعي رأس
 * db/migrations/0024_tasks_schema.sql لكل الاجتهادات الموثّقة.
 */
export type TaskStatus = 'todo' | 'in_progress' | 'on_hold' | 'completed'

export type TaskPriority = 'low' | 'medium' | 'high'

export interface TaskAssignmentHistoryEntry {
  history_id: string
  from_user: CommitteeMemberUser | null
  to_user: CommitteeMemberUser
  changer: CommitteeMemberUser
  changed_at: string
}

export interface Task {
  task_id: string
  committee_id: string
  title: string
  status: TaskStatus
  priority: TaskPriority
  start_date: string
  end_date: string
  /** عدد الأيام قبل end_date لإرسال تذكير للمسؤول عن المهمة — افتراضي 1. */
  reminder_offset_days: number
  assignee: CommitteeMemberUser
  creator: CommitteeMemberUser
  assignment_history: TaskAssignmentHistoryEntry[]
  created_at: string
  updated_at: string
}

export interface TaskCreatePayload {
  committee_id: string
  title: string
  start_date: string
  end_date: string
  assignee_user_id: string
  priority?: TaskPriority
  reminder_offset_days?: number
}

export interface TaskUpdatePayload {
  title?: string
  start_date?: string
  end_date?: string
  priority?: TaskPriority
  reminder_offset_days?: number
}

export interface TaskStatusUpdatePayload {
  status: TaskStatus
}

export interface TaskReassignPayload {
  assignee_user_id: string
}

/** مرفق اختياري بمهمة — رئيسة اللجنة عند الإنشاء، أو المسؤول لاحقًا (يرفع/يعدّل/يحذف). */
export interface TaskAttachment {
  document_id: string
  title: string
  file_name: string
  mime_type: string
  file_size_bytes: number
  uploaded_by: CommitteeMemberUser
  linked_at: string
}

/** مرفق رد بمحادثة المهمة — مطابق لـ TaskReplyAttachmentOut (schemas/task_reply.py). */
export interface TaskReplyAttachment {
  attachment_id: string
  file_name: string
  mime_type: string
  size_bytes: number
  uploaded_by_name: string | null
  created_at: string
}

/** كاتب الرد وصفته الحالية بالمهمة (null لو ما عاد مشاركًا، مثل مكلّف سابق). */
export interface TaskReplyPerson {
  user_id: string
  full_name: string
  role_label: string | null
}

/**
 * رد بمحادثة المهمة (migration 0055 — 2026-12-13). المحذوف: body = null وبدون مرفقات.
 * author_side: outgoing = طرف اللجنة (الرئيس/أمين السر)، incoming = المكلّف بالمهمة.
 */
export interface TaskReply {
  reply_id: string
  body: string | null
  author: TaskReplyPerson | null
  author_side: 'incoming' | 'outgoing'
  attachments: TaskReplyAttachment[]
  is_edited: boolean
  is_deleted: boolean
  can_edit: boolean
  editable_until: string | null
  created_at: string
}

/** محادثة مكلّف واحد في المهمة (المحادثة مربوطة بالشخص — 2026-12-14). */
export interface TaskThread {
  assignee: TaskReplyPerson
  is_current: boolean
  reply_count: number
  last_reply_at: string | null
}

/**
 * محادثة مكلّف واحد كما يراها المستخدم — مطابق لـ TaskConversationOut.
 * threads: المحادثات المتاحة له (الرئيس والأمين: كل المكلّفين، والمكلّف: محادثته فقط).
 */
export interface TaskConversation {
  thread: TaskThread
  threads: TaskThread[]
  replies: TaskReply[]
  can_reply: boolean
  read_only_reason: string | null
  max_chars: number
  max_files: number
  edit_window_minutes: number
}

/** سطر واحد بمسار المهمة الموحَّد (إعادة إسناد + تغييرات حالة/أولوية/بيانات) — مطابق لـ TaskActivityEntry بالباك-إند. */
export interface TaskActivityEntry {
  entry_type: 'reassigned' | 'status_changed' | 'priority_changed' | 'details_updated'
  label: string
  actor: CommitteeMemberUser | null
  occurred_at: string
}

/**
 * أنواع وحدة "الإشعارات" داخل النظام — مطابقة تمامًا لـ
 * backend/app/schemas/notification.py وapp/models/notification.py. راجعي
 * رأس db/migrations/0027_notifications_schema.sql لكل الاجتهادات
 * الموثّقة (event_type نصي حر، related_entity_type/id بدون FK فعلي).
 */
export type NotificationEntityType = 'task' | 'committee_request' | 'committee' | 'decision' | 'meeting' | 'ticket'

export interface Notification {
  notification_id: string
  event_type: string
  title: string
  body: string | null
  related_entity_type: NotificationEntityType | null
  related_entity_id: string | null
  is_read: boolean
  read_at: string | null
  created_at: string
}

export interface NotificationPage {
  items: Notification[]
  total: number
  limit: number
  offset: number
}

export interface UnreadCount {
  unread_count: number
}

/**
 * أنواع وحدة "لوحة التحكم" — مطابقة تمامًا لـ backend/app/schemas/dashboard.py.
 * راجعي رأس app/services/dashboard_service.py: كل عدّاد (`*_count`) يعكس
 * الإجمالي الفعلي، وليس طول قائمة `*_preview` (تُقتصر على عدد قليل للعرض
 * السريع فقط). "التقارير" (حالة استخدام رابعة بالـSRS) مؤجَّلة عمدًا —
 * قرار صريح من صاحبة المشروع 2026-09-08.
 */
export interface DashboardCommitteeItem {
  committee_id: string
  name: string
}

export interface DashboardMeetingItem {
  meeting_id: string
  title: string
  scheduled_at: string
  mode: MeetingMode
  committee_name: string
}

export interface DashboardDecisionItem {
  decision_id: string
  title: string
  committee_name: string
  voting_deadline: string | null
}

export interface DashboardTaskItem {
  task_id: string
  title: string
  status: TaskStatus
  end_date: string
  committee_name: string
}

export interface DashboardDocumentItem {
  document_id: string
  title: string
  created_at: string
}

export interface DashboardSummary {
  committees_count: number
  committees_preview: DashboardCommitteeItem[]
  upcoming_meetings_count: number
  upcoming_meetings_preview: DashboardMeetingItem[]
  pending_votes_count: number
  pending_votes_preview: DashboardDecisionItem[]
  open_tasks_count: number
  open_tasks_preview: DashboardTaskItem[]
  documents_count: number
  recent_documents_preview: DashboardDocumentItem[]
}

// ============================== مرفقات اللجنة (الوثائق) ==============================
// تصنيف "مرفقات اللجنة" بصفحة الوثائق (2026-11-01) — كل مستوى نوعه الخفيف الخاص
// (راجعي backend/app/schemas/committee_attachments.py).

export interface CommitteeAttachmentsCommittee {
  committee_id: string
  name: string
  end_date: string | null
  is_ended: boolean
}

export interface CommitteeAttachmentsMeeting {
  meeting_id: string
  title: string
  scheduled_at: string
}

export interface CommitteeAttachmentsTask {
  task_id: string
  title: string
  status: TaskStatus
  created_at: string
}

export interface CommitteeAttachmentsDecision {
  decision_id: string
  title: string
  status: DecisionStatus
  created_at: string
}

export interface CommitteeAttachmentsBundleFile extends MeetingAttachment {
  agenda_item_title: string | null
}

export interface CommitteeAttachmentsMeetingBundle {
  meeting_id: string
  title: string
  can_view_attachments: boolean
  attachments: CommitteeAttachmentsBundleFile[]
  can_view_minutes: boolean
  minutes_available: boolean
  minutes_stage: MeetingMinutesStage | null
}

// ============================== ضيوف الاجتماع (migration 0047) ==============================

export interface PublicMeetingInvite {
  title: string
  committee_name: string | null
  scheduled_at: string
  scheduled_end_at: string | null
  status: MeetingStatus
  is_open: boolean
}

export interface GuestJoinRequestCreated {
  request_id: string
  secret: string
}

export type GuestRequestStatus = 'pending' | 'admitted' | 'rejected' | 'cancelled'

export interface GuestRequestStatusResponse {
  status: GuestRequestStatus
  meeting_id: string | null
  access_token: string | null
  refresh_token: string | null
  user: UserDetail | null
}

export interface MeetingGuestRequest {
  request_id: string
  display_name: string
  status: GuestRequestStatus
  created_at: string
}
