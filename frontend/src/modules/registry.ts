/**
 * الهدف:
 * سجل الوحدات القابلة للتفعيل والإيقاف في الواجهة (المرحلة 0 — 2026-12-02).
 *
 * المسؤولية:
 * - قائمة "بيانات تعريف" الوحدات المتاحة في الكود (MODULE_MANIFESTS).
 * - معرفة الوحدات المفعلة فعليًا من الباك-إند (user.enabled_modules القادمة مع
 *   /users/me وتسجيل الدخول — بلا أي طلب شبكة إضافي).
 * - إرجاع مكوّنات فتحة (Slot) معيّنة من الوحدات المفعلة فقط.
 *
 * قواعد العمل:
 * - الوحدة غير المفعلة لا تُعرض فتحاتها، ولا يُحمَّل كودها (React.lazy).
 * - هذا الملف هو المكان الوحيد في النواة المسموح له باستيراد src/modules/<key>/
 *   (قاعدة oxlint no-restricted-imports تمنع غيره — راجعي .oxlintrc.json).
 * - الأمان ليس هنا: الإخفاء في الواجهة للعرض فقط، والفحص الفعلي بالباك-إند.
 *
 * التشبيه: لوحة المفاتيح عند باب العمارة — تعرف أي شقة مفتوحة.
 */
import type { ComponentType, LazyExoticComponent } from 'react'
import type { LucideIcon } from 'lucide-react'
import { useAuthStore } from '@/store/authStore'
import { contractsModule } from './contracts/manifest'
import { governanceModule } from './governance/manifest'

/** أسماء الفتحات المعرّفة في النواة — كل اسم = مكان محدد في صفحة حالية. */
export type SlotName =
  | 'tasks.form.assignee'
  | 'tasks.list.top'
  | 'tasks.detail.extra'
  | 'decisions.list.top'
  | 'decisions.detail.actions'

/**
 * صفحات في النواة تقبل تبويبات من الوحدات (2026-12-06). كل اسم = صفحة محددة:
 * - 'decisions.page': صفحة القرارات (/decisions) — "كل القرارات" تبويب النواة الأول دائمًا.
 */
export type PageTabsName = 'decisions.page'

/** تبويب تضيفه وحدة لصفحة في النواة. key يظهر في الرابط (?tab=key). */
export interface ModuleTab {
  key: string
  label: string
  icon?: LucideIcon
  element: LazyExoticComponent<ComponentType>
  /**
   * يظهر حتى لمن ما يملك محتوى الصفحة الأساسي — مثل "القرارات المسندة" لمن وصله قرار
   * وهو مو عضو في أي لجنة (الخادم يفحص كل عنصر).
   */
  standalone?: boolean
  /**
   * اسم علم في user.feature_flags لازم يكون true عشان يظهر التبويب — لتبويبات تخص بعض
   * المستخدمين فقط (مثل "قرارات الاجتماعات" لأعضاء هيكل الحوكمة). بدونه يظهر للكل.
   */
  requiresFlag?: string
}

/** مكوّن تعرضه وحدة داخل فتحة؛ يستقبل سياق الصفحة (context) كما تمرره النواة. */
export type SlotComponent = LazyExoticComponent<ComponentType<{ context?: Record<string, unknown> }>>

/**
 * صفحة تضيفها وحدة. anyPermission: يكفي امتلاك واحدة منها؛ بدونها تكفي
 * جلسة الدخول (والباك-إند يقرر الرؤية لكل عنصر — مثل مهام الجهات).
 */
export interface ModuleRoute {
  path: string
  element: LazyExoticComponent<ComponentType>
  anyPermission?: string[]
  /**
   * تملأ مساحة المحتوى كلها (بلا هوامش ولا تذييل) وتبقى مركّبة أثناء التنقل:
   * يعرضها AppShell نفسه بدل Outlet، وهي تقرر متى تظهر حسب المسار.
   */
  fullPage?: boolean
}

/** نوع إشعار تضيفه وحدة (related_entity_type جديد): اسمه، أيقونته، ورابطه. */
export interface ModuleNotificationType {
  label: string
  icon: LucideIcon
  linkPath: (entityId: string) => string
}

/** عنصر في القائمة الجانبية تضيفه وحدة: داخل قسم موجود، أو مستقل بعد عنصر موجود. */
export type ModuleNavItem = {
  label: string
  path: string
  icon: LucideIcon
  requiredPermission: string[]
} & (
  | { /** الاسم الظاهر للقسم، مثل "اللجان". */ parentLabel: string; afterLabel?: never }
  | { /** الاسم الظاهر للعنصر الذي يأتي قبله، مثل "الوثائق". */ afterLabel: string; parentLabel?: never }
)

/** تعريف وحدة واحدة: مفتاحها (مطابق لـ ENABLED_MODULES بالباك-إند) وما تضيفه للواجهة. */
export interface ModuleManifest {
  key: string
  slots: Partial<Record<SlotName, SlotComponent>>
  routes?: ModuleRoute[]
  navItems?: ModuleNavItem[]
  /** تبويبات تضيفها الوحدة لصفحات النواة (PageTabsName). */
  pageTabs?: Partial<Record<PageTabsName, ModuleTab[]>>
  /** مفتاحه = related_entity_type كما يكتبه الباك-إند (مثل gov_task). */
  notificationTypes?: Record<string, ModuleNotificationType>
}

/**
 * الوحدات الموجودة في الكود — سطر واحد لكل وحدة. وجودها هنا لا يعني أنها
 * تعمل: تعمل فقط إذا كانت مفعلة في الباك-إند (ENABLED_MODULES).
 */
export const MODULE_MANIFESTS: ModuleManifest[] = [governanceModule, contractsModule]

/**
 * الهدف: الوحدات المفعلة للمستخدم الحالي.
 * المخرجات: مجموعة مفاتيح (فارغة إذا لم يسجل الدخول أو لا توجد وحدات).
 */
export function useEnabledModules(): Set<string> {
  const enabled = useAuthStore((s) => s.user?.enabled_modules)
  return new Set(enabled ?? [])
}

/**
 * الهدف: مكوّنات فتحة من الوحدات المفعلة فقط.
 * المدخلات: name — اسم الفتحة، enabled — الوحدات المفعلة.
 * المخرجات: قائمة مكوّنات (فارغة غالبًا في المرحلة 0).
 */
export function slotComponentsFor(name: SlotName, enabled: Set<string>): SlotComponent[] {
  const result: SlotComponent[] = []
  for (const manifest of MODULE_MANIFESTS) {
    if (!enabled.has(manifest.key)) continue
    const component = manifest.slots[name]
    if (component) result.push(component)
  }
  return result
}

/**
 * الهدف: تبويبات صفحة في النواة من الوحدات المفعلة فقط.
 * المدخلات: name — اسم الصفحة، enabled — الوحدات المفعلة.
 * المخرجات: قائمة فارغة إذا لم تُفعَّل أي وحدة — فتبقى الصفحة بدون تبويبات.
 */
export function moduleTabsFor(name: PageTabsName, enabled: Set<string>): ModuleTab[] {
  return MODULE_MANIFESTS.filter((m) => enabled.has(m.key)).flatMap((m) => m.pageTabs?.[name] ?? [])
}

/**
 * الهدف: صفحات الوحدات المفعلة (تُضاف لمسارات التطبيق في App.tsx).
 * المخرجات: قائمة فارغة إذا لم تُفعَّل أي وحدة.
 */
export function moduleRoutesFor(enabled: Set<string>): ModuleRoute[] {
  return MODULE_MANIFESTS.filter((m) => enabled.has(m.key)).flatMap((m) => m.routes ?? [])
}

/**
 * الهدف: عناصر القائمة الجانبية من الوحدات المفعلة (يدمجها Sidebar.tsx تحت أقسامها).
 * المخرجات: قائمة فارغة إذا لم تُفعَّل أي وحدة.
 */
export function moduleNavItemsFor(enabled: Set<string>): ModuleNavItem[] {
  return MODULE_MANIFESTS.filter((m) => enabled.has(m.key)).flatMap((m) => m.navItems ?? [])
}

/**
 * الهدف: تعريف نوع إشعار قادم من وحدة (لعرض الأيقونة والاسم والرابط).
 * المدخلات: related_entity_type. المخرجات: التعريف، أو undefined لأنواع النواة.
 * ملاحظة: يبحث في كل الوحدات (حتى المعطلة) حتى لا تنكسر إشعارات قديمة
 * لو عُطّلت الوحدة لاحقًا — الرابط نفسه سيرجع 404 من الباك-إند بأمان.
 */
export function moduleNotificationType(type: string | null | undefined): ModuleNotificationType | undefined {
  if (!type) return undefined
  for (const manifest of MODULE_MANIFESTS) {
    const found = manifest.notificationTypes?.[type]
    if (found) return found
  }
  return undefined
}
