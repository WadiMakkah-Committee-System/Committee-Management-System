import type { ApiErrorShape, Department, PermissionScope, RoleSummary, SystemRoleName, UserDetail } from '@/types'

/**
 * ترتيب اتساع نطاقات الوصول من الأوسع للأضيق — يطابق تمامًا
 * _SCOPE_BREADTH_ORDER في backend/app/models/role.py.
 */
const SCOPE_BREADTH_ORDER: readonly PermissionScope[] = ['all', 'department_tree', 'department', 'own']

/**
 * أوسع نطاق يملكه المستخدم بين عدّة أكواد صلاحية بديلة — يطابق تمامًا
 * User.scope_for() بالباك-إند (نفس منطق require_permission: يكفي امتلاك
 * واحدة منها). تُرجع null لو لا يملك أي كود منها إطلاقًا.
 *
 * مراجعة لاما 2026-08-31 (بلاغ خطأ): قبل هذه الدالة، كانت شاشات مثل صفحة
 * تفاصيل طلب تشكيل اللجنة تقرر إظهار إجراءات مقيَّدة بنطاق (كـ"إرجاع
 * لمقدّم الطلب") بالاعتماد فقط على permissions.includes(code) — وجود
 * الكود لا يعني أن نطاقه واسع بما يكفي، فكان الادمن (نطاق own على
 * committees.request.update ليقدر يعدّل مسودته) يرى إجراءات المكتب
 * التنفيذي (نطاق department/all) على طلبه هو نفسه. استخدمي هذه الدالة
 * دائمًا بدل permissions.includes() لأي إجراء يفرّق الباك-إند فيه بين
 * النطاقات فعليًا (راجعي دائمًا committee_service.py لتأكيد أن هناك فحص
 * نطاق فعلي مطابق قبل الاعتماد عليها بالواجهة).
 */
export function scopeFor(
  user: Pick<UserDetail, 'permission_scopes'> | null | undefined,
  ...codes: string[]
): PermissionScope | null {
  if (!user) return null
  const owned = new Set(
    codes.map((c) => user.permission_scopes[c]).filter((s): s is PermissionScope => !!s),
  )
  for (const candidate of SCOPE_BREADTH_ORDER) {
    if (owned.has(candidate)) return candidate
  }
  return null
}

/** دمج أسماء classes بشرط تجاهل القيم الفارغة/false — بديل خفيف عن clsx للاستخدام الداخلي. */
export function cn(...classes: (string | false | null | undefined)[]): string {
  return classes.filter(Boolean).join(' ')
}

/**
 * أسماء الأدوار النظامية الخمسة بالعربية — للأدوار المخصَّصة (غير النظامية)
 * الاسم نفسه عربي أصلًا (يُدخله Super Admin عند الإنشاء)، فلا حاجة لترجمته.
 * استخدمي roleLabel() دائمًا بدل الوصول المباشر لهذا الكائن.
 */
const SYSTEM_ROLE_LABELS: Record<SystemRoleName, string> = {
  super_admin: 'سوبر أدمن',
  admin: 'مسؤول إدارة',
  executive_president: 'رئيس تنفيذي',
  executive_office_manager: 'مدير المكتب التنفيذي',
  executive_office_secretary: 'سكرتير المكتب التنفيذي',
}

/**
 * الهدف: كل أدوار المستخدم المسندة (تعدد الأدوار — migration 0046) بشكل آمن.
 *
 * المدخلات: user بحقلي role (الحالي) وroles (كل المسندة، قد يغيب أو يكون null
 * حين لا يحمّله المسار بالباك-إند، أو بجلسة محفوظة قبل الميزة).
 *
 * المخرجات: roles لو موجودة، وإلا [role] الحالي فقط (أو [] بلا دور) — بحيث
 * لا تحتاج أي شاشة تفحص الحالتين بنفسها.
 */
export function assignedRoles(user: { role: RoleSummary | null; roles?: RoleSummary[] | null }): RoleSummary[] {
  if (user.roles && user.roles.length > 0) return user.roles
  return user.role ? [user.role] : []
}

/**
 * الهدف:
 * أدوار المستخدم *الأخرى* (غير الحالي) اللي تفتح صفحة لا يفتحها دوره الحالي
 * — لعرض "هذه الصفحة تتبع دور «...» — بدّل إليه" بدل تحويله بصمت (تعدد
 * الأدوار، migration 0046).
 *
 * المدخلات: user (بـroles_permissions من /users/me)، وشرط الصفحة نفسه
 * المستخدم بـProtectedRoute: anyPermission (يكفي واحد) أو superAdminOnly.
 *
 * المخرجات: الأدوار المرشحة بترتيبها — [] لو لا يوجد دور آخر يفتحها.
 *
 * ملاحظة أمنية: اقتراح عرض فقط — التبديل نفسه والصلاحيات كلها تُفحص بالباك-إند.
 */
export function otherRolesGrantingAccess(
  user: Pick<UserDetail, 'role' | 'roles' | 'roles_permissions'>,
  requirement: { anyPermission?: string[]; superAdminOnly?: boolean },
): RoleSummary[] {
  const currentId = user.role?.role_id
  return assignedRoles(user).filter((role) => {
    if (role.role_id === currentId) return false
    if (requirement.superAdminOnly) return role.is_super_admin
    const codes = user.roles_permissions?.[role.role_id] ?? []
    return !!requirement.anyPermission?.some((code) => codes.includes(code))
  })
}

/** التسمية المعروضة لأي دور — نظامي أو مخصَّص — تُستخدم في الجداول والشارات. */
export function roleLabel(role: Pick<RoleSummary, 'name'> | null): string {
  // مراجعة لاما 2026-08-30: مستخدم بلا دور مُعيَّن (role=null) حالة صالحة الآن.
  if (!role) return 'غير محدد'
  return SYSTEM_ROLE_LABELS[role.name as SystemRoleName] ?? role.name
}

/** تسميات أقسام كتالوج الصلاحيات (تطابق category في backend/db/migrations/0006). */
export const PERMISSION_CATEGORY_LABELS: Record<string, string> = {
  departments: 'الإدارات',
  users: 'المستخدمون',
  job_titles: 'المسميات الوظيفية',
  committees: 'اللجان',
  meetings: 'الاجتماعات',
  tasks: 'المهام',
  decisions: 'القرارات',
  ai_items: 'البنود المستخرجة من الذكاء الاصطناعي',
  documents: 'الوثائق',
  document_categories: 'تصنيفات الوثائق',
  minutes: 'المحاضر',
  tickets: 'التذاكر',
  contracts: 'العقود',
}

/** ترتيب عرض الأقسام في نموذج إنشاء/تعديل الدور — يطابق ترتيب طلب المتطلبات. */
export const PERMISSION_CATEGORY_ORDER = [
  'departments',
  'users',
  'job_titles',
  'committees',
  'meetings',
  'tasks',
  'decisions',
  'ai_items',
  'documents',
  'document_categories',
  'minutes',
  'tickets',
  'contracts',
]

/**
 * درجات فاتح جدًا من ألوان هوية الشركة *يُستخدم كخلفية لبطاقات (بطاقات
 * الإدارات وبطاقات الأدوار والصلاحيات) لإضفاء تمييز بصري خفيف بين البطاقات
 * دون طغيان اللون، حسب طلب العمل. الشفافية منخفضة جدًا (٦٪) عمدًا لتبقى
 * الخلفية "فاتحة جدًا" في كلا الوضعين (فاتح/داكن).
 */
const CARD_TONE_CLASSES = [
  '!bg-brand-primary/5 !border-brand-primary/15',
  '!bg-brand-teal/5 !border-brand-teal/15',
  '!bg-brand-purple/5 !border-brand-purple/15',
  '!bg-brand-orange/5 !border-brand-orange/15',
  '!bg-brand-dark-blue/5 !border-brand-dark-blue/15',
  '!bg-brand-lime/5 !border-brand-lime/15',
] as const

/** ترجع تدرّج لون بطاقة ثابت لكل بطاقة حسب ترتيبها (تدوير على القائمة أعلاه). */
export function cardToneClass(index: number): string {
  return CARD_TONE_CLASSES[index % CARD_TONE_CLASSES.length]
}

/**
 * دوائر أيقونات بألوان الهوية (نفس ترتيب الألوان أعلاه) — بنفس نمط دوائر
 * أيقونات StatCard المُثبت أصلًا بالتصميم (خلفية 15٪ + نص/أيقونة بلون كامل)،
 * لإعطاء كل صف بقائمة الاجتماعات هوية لونية واضحة (طلب لاما 2026-09-05:
 * "التقويم كله أبيض... يصير حياة" — امتد نفس المبدأ لقائمة الاجتماعات).
 */
const ICON_TONE_CLASSES = [
  'bg-brand-primary/15 text-brand-primary',
  'bg-brand-teal/15 text-brand-teal',
  'bg-brand-purple/15 text-brand-purple',
  'bg-brand-orange/15 text-brand-orange',
  'bg-brand-dark-blue/15 text-brand-dark-blue',
  'bg-brand-lime/15 text-brand-lime',
] as const

/** ترجع تدرّج لون دائرة أيقونة ثابت حسب الترتيب (تدوير على القائمة أعلاه). */
export function iconToneClass(index: number): string {
  return ICON_TONE_CLASSES[index % ICON_TONE_CLASSES.length]
}

/** يستخرج رسالة خطأ عربية واضحة من أي شكل استجابة خطأ محتمل من الـ API. */
export function extractErrorMessage(error: unknown): string {
  const fallback = 'حدث خطأ غير متوقع، حاول مرة أخرى'

  if (typeof error === 'object' && error !== null && 'response' in error) {
    const response = (error as { response?: { data?: ApiErrorShape; status?: number } }).response
    const data = response?.data

    if (!data) {
      if (response?.status === 0 || response === undefined) {
        return 'تعذّر الاتصال بالخادم — تحقق من اتصالك بالإنترنت'
      }
      return fallback
    }

    if (typeof data.detail === 'string') {
      return data.detail
    }

    if (Array.isArray(data.detail) && data.detail.length > 0) {
      return data.detail.map((d) => d.msg).join('، ')
    }
  }

  if (error instanceof Error) {
    return error.message
  }

  return fallback
}

export function getInitials(firstName: string, lastName: string): string {
  return `${firstName.charAt(0)}${lastName.charAt(0)}`.toUpperCase()
}

export function formatDate(value: string | null): string {
  if (!value) return '—'
  return new Intl.DateTimeFormat('ar-SA-u-ca-gregory-nu-latn', {
    year: 'numeric',
    month: 'short',
    day: 'numeric',
  }).format(new Date(value))
}

export function formatDateTime(value: string | null): string {
  if (!value) return '—'
  return new Intl.DateTimeFormat('ar-SA-u-ca-gregory-nu-latn', {
    year: 'numeric',
    month: 'short',
    day: 'numeric',
    hour: '2-digit',
    minute: '2-digit',
  }).format(new Date(value))
}

/** الوقت فقط (بلا تاريخ) — يُستخدم بشارة الوقت بالعرض الزمني لصفحة الاجتماعات. */
export function formatTime(value: string | null): string {
  if (!value) return '—'
  return new Intl.DateTimeFormat('ar-SA-u-ca-gregory-nu-latn', {
    hour: '2-digit',
    minute: '2-digit',
  }).format(new Date(value))
}

/** عنوان يوم كامل (اليوم، رقم اليوم، الشهر) — يُستخدم كفاصل مجموعات بالعرض الزمني (Timeline). */
export function formatDayHeading(value: string): string {
  return new Intl.DateTimeFormat('ar-SA-u-ca-gregory-nu-latn', {
    weekday: 'long',
    day: 'numeric',
    month: 'long',
  }).format(new Date(value))
}

/** مفتاح تجميع باليوم (حسب التوقيت المحلي للمتصفح) — لتقسيم قائمة الاجتماعات إلى مجموعات يومية. */
export function dayGroupKey(value: string): string {
  return new Date(value).toDateString()
}

/** حجم ملف مقروء (كيلوبايت/ميجابايت...) — يُستخدم بمرفقات الاجتماعات/الوثائق. */
export function formatFileSize(bytes: number): string {
  if (bytes < 1024) return `${bytes} بايت`
  const units = ['كيلوبايت', 'ميجابايت', 'جيجابايت']
  let value = bytes / 1024
  let unitIndex = 0
  while (value >= 1024 && unitIndex < units.length - 1) {
    value /= 1024
    unitIndex += 1
  }
  return `${value.toFixed(value < 10 ? 1 : 0)} ${units[unitIndex]}`
}

/**
 * وقت نسبي مختصر ("قبل 4 دقائق"، "أمس، 4:12 م") — يُستخدم بجرس الإشعارات
 * والقائمة المنسدلة (عرض مضغوط)؛ صفحة الإشعارات الكاملة تستخدم
 * formatDateTime/formatDayHeading أعلاه للتجميع الكامل بدل هذه.
 */
export function formatRelativeTime(value: string): string {
  const date = new Date(value)
  const diffMs = Date.now() - date.getTime()
  const diffMin = Math.round(diffMs / 60000)

  if (diffMin < 1) return 'الآن'
  if (diffMin < 60) return `قبل ${diffMin} ${diffMin === 1 ? 'دقيقة' : 'دقائق'}`

  const diffHours = Math.round(diffMin / 60)
  if (diffHours < 24) return `قبل ${diffHours} ${diffHours === 1 ? 'ساعة' : 'ساعات'}`

  const diffDays = Math.round(diffHours / 24)
  if (diffDays === 1) return `أمس، ${formatTime(value)}`
  if (diffDays < 7) return `قبل ${diffDays} أيام`

  return formatDate(value)
}

/**
 * مفتاح تجميع الإشعارات بصفحة "الإشعارات" الكاملة (اليوم/أمس/الأسبوع
 * الماضي/أقدم) — بخلاف dayGroupKey أعلاه (تجميع بنفس اليوم فقط، تُستخدم
 * بالعرض الزمني للاجتماعات)، هذه تُرجع تسمية نطاق زمني نسبي جاهزة للعرض.
 */
export function relativeDayGroupLabel(value: string): string {
  const date = new Date(value)
  const now = new Date()
  const startOfDay = (d: Date) => new Date(d.getFullYear(), d.getMonth(), d.getDate()).getTime()
  const diffDays = Math.round((startOfDay(now) - startOfDay(date)) / 86400000)

  if (diffDays <= 0) return 'اليوم'
  if (diffDays === 1) return 'أمس'
  if (diffDays < 7) return 'الأسبوع الماضي'
  return 'أقدم'
}

/**
 * اسم الملف من ترويسة Content-Disposition — يفضّل filename* (UTF-8، RFC 5987)
 * لأن الباك-إند يرسل الاسم العربي فيه وfilename العادي بديل لاتيني عام فقط.
 */
export function fileNameFromDisposition(disposition: string, fallback: string): string {
  const encoded = /filename\*=UTF-8''([^;]+)/i.exec(disposition)
  if (encoded) {
    try {
      return decodeURIComponent(encoded[1].trim())
    } catch {
      // ترميز تالف — نكمل للبديل العادي.
    }
  }
  const plain = /filename="?([^";]+)"?/i.exec(disposition)
  return plain?.[1] ?? fallback
}

/**
 * عدد الإدارات التابعة بصيغة عربية سليمة (مفرد/مثنى/جمع) — بطاقات الإدارات
 * الرئيسية وصفحة تفاصيلها (هيكل المستويين، migration 0048).
 */
export function formatChildDepartmentsCount(count: number): string {
  if (count === 1) return 'إدارة تابعة واحدة'
  if (count === 2) return 'إدارتان تابعتان'
  if (count >= 3 && count <= 10) return `${count} إدارات تابعة`
  return `${count} إدارة تابعة`
}

/**
 * خيارات اختيار إدارة مرتّبة حسب الهيكل (إدارة رئيسية ثم إداراتها التابعة)
 * مع توضيح بالاسم: الرئيسية اللي تحتها إدارات تُكتب "(تشمل الإدارات التابعة)"،
 * والتابعة "— تابعة لـ ...". تُستخدم حيث اختيار الإدارة الأم يشمل توابعها
 * تلقائيًا (تصنيفات الوثائق — طلب لاما 2026-11-16).
 *
 * المدخلات: options — الإدارات المسموح اختيارها؛ all — كل الإدارات (لمعرفة
 * أسماء الأمهات ووجود توابع). المخرجات: [{ value, label }].
 */
export function departmentHierarchyOptions(
  options: Department[],
  all: Department[] = options,
): { value: string; label: string }[] {
  const nameById = new Map(all.map((d) => [d.dep_id, d.name]))
  const hasChildren = new Set(all.filter((d) => d.parent_dep_id).map((d) => d.parent_dep_id as string))
  const allowed = new Set(options.map((d) => d.dep_id))
  const label = (d: Department) =>
    d.parent_dep_id
      ? `— ${d.name} (تابعة لـ ${nameById.get(d.parent_dep_id) ?? '—'})`
      : hasChildren.has(d.dep_id)
        ? `${d.name} (تشمل الإدارات التابعة)`
        : d.name
  const result: { value: string; label: string }[] = []
  const placed = new Set<string>()
  for (const parent of options.filter((d) => !d.parent_dep_id)) {
    result.push({ value: parent.dep_id, label: label(parent) })
    placed.add(parent.dep_id)
    for (const child of options.filter((d) => d.parent_dep_id === parent.dep_id)) {
      result.push({ value: child.dep_id, label: label(child) })
      placed.add(child.dep_id)
    }
  }
  // تابعة أمها غير ضمن الخيارات (مثلًا مستخدم يختار إدارته فقط).
  for (const d of options) if (!placed.has(d.dep_id) && allowed.has(d.dep_id)) result.push({ value: d.dep_id, label: label(d) })
  return result
}

/**
 * كل إدارات المستخدم كنص واحد، مثل "مكتب الرئيس التنفيذي، الإدارة القانونية،
 * إدارة الخدمات المشتركة" (طلب لاما 2026-11-29 — تعدد الإدارات، migration
 * 0052). الأساسية أولًا. fallback لو ما له أي إدارة.
 */
export function departmentsLabel(
  user: { department?: { name: string } | null; department_names?: string[] } | null | undefined,
  fallback = '—',
): string {
  if (!user) return fallback
  if (user.department_names && user.department_names.length > 0) return user.department_names.join('، ')
  return user.department?.name ?? fallback
}
