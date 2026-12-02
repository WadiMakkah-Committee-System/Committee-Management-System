/**
 * الهدف:
 * "فتحة" في صفحة من صفحات النواة تملؤها الوحدات المفعلة (المرحلة 0 — 2026-12-02).
 *
 * المسؤولية:
 * - تعرض مكوّنات الفتحة القادمة من الوحدات المفعلة فقط (src/modules/registry.ts).
 * - إن لم تسجل أي وحدة مفعلة شيئًا على هذه الفتحة: لا تعرض أي شيء (null)،
 *   فتبقى الصفحة مطابقة لشكلها الحالي تمامًا.
 *
 * المدخلات (Props):
 * - name: اسم الفتحة (SlotName).
 * - context: بيانات من الصفحة تحتاجها الوحدة (اختياري).
 *
 * التأثيرات الجانبية: تحميل كود الوحدة عند أول عرض فقط (Lazy) — لا شيء إذا كانت معطلة.
 *
 * التشبيه: مسمار في الجدار — الوحدة تعلّق عليه، وإن لم تعلّق شيئًا بقي فارغًا.
 */
import { Suspense } from 'react'
import { slotComponentsFor, useEnabledModules, type SlotName } from '@/modules/registry'

interface SlotProps {
  name: SlotName
  context?: Record<string, unknown>
}

export function Slot({ name, context }: SlotProps) {
  const enabled = useEnabledModules()
  const components = slotComponentsFor(name, enabled)
  if (components.length === 0) return null
  return (
    <Suspense fallback={null}>
      {components.map((Component, i) => (
        <Component key={`${name}-${i}`} context={context} />
      ))}
    </Suspense>
  )
}
