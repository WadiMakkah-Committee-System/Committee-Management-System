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
import { governanceModule } from './governance/manifest'

/** أسماء الفتحات المعرّفة في النواة — كل اسم = مكان محدد في صفحة حالية. */
export type SlotName =
  | 'tasks.form.assignee'
  | 'tasks.list.top'
  | 'tasks.detail.extra'
  | 'decisions.detail.actions'

/** مكوّن تعرضه وحدة داخل فتحة؛ يستقبل سياق الصفحة (context) كما تمرره النواة. */
export type SlotComponent = LazyExoticComponent<ComponentType<{ context?: Record<string, unknown> }>>

/** صفحة تضيفها وحدة، محمية بصلاحية (يكفي امتلاك واحدة منها). */
export interface ModuleRoute {
  path: string
  element: LazyExoticComponent<ComponentType>
  anyPermission: string[]
}

/** عنصر في القائمة الجانبية تضيفه وحدة تحت قسم موجود (بالاسم الظاهر، مثل "اللجان"). */
export interface ModuleNavItem {
  parentLabel: string
  label: string
  path: string
  icon: LucideIcon
  requiredPermission: string[]
}

/** تعريف وحدة واحدة: مفتاحها (مطابق لـ ENABLED_MODULES بالباك-إند) وما تضيفه للواجهة. */
export interface ModuleManifest {
  key: string
  slots: Partial<Record<SlotName, SlotComponent>>
  routes?: ModuleRoute[]
  navItems?: ModuleNavItem[]
}

/**
 * الوحدات الموجودة في الكود — سطر واحد لكل وحدة. وجودها هنا لا يعني أنها
 * تعمل: تعمل فقط إذا كانت مفعلة في الباك-إند (ENABLED_MODULES).
 */
export const MODULE_MANIFESTS: ModuleManifest[] = [governanceModule]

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
