/**
 * الهدف:
 * لوحات الألوان في ريبون المحضر — بنفس ترتيب الوورد حتى تكون مألوفة:
 * ألوان النسق (أعمدة بدرجاتها)، الألوان القياسية، ألوان هوية وادي مكة،
 * وألوان التظليل. أي لون آخر متاح عبر "ألوان أخرى" (قرار 2026-11-30: كل الألوان).
 *
 * كل القيم بصيغة ‎#rrggbb (الصيغة الوحيدة التي يخزّنها الخادم).
 */

/** ألوان النسق الأساسية (نسق Office الافتراضي) — صف أول، وتحته درجاتها. */
const THEME_BASE = [
  '#ffffff',
  '#000000',
  '#e7e6e6',
  '#44546a',
  '#4472c4',
  '#ed7d31',
  '#a5a5a5',
  '#ffc000',
  '#5b9bd5',
  '#70ad47',
] as const

/** مزج لون مع الأبيض (amount > 0) أو الأسود (amount < 0) — لتوليد الدرجات. */
function mix(hex: string, amount: number): string {
  const target = amount > 0 ? 255 : 0
  const ratio = Math.abs(amount)
  const channels = [1, 3, 5].map((i) => parseInt(hex.slice(i, i + 2), 16))
  return (
    '#' +
    channels
      .map((c) => Math.round(c + (target - c) * ratio))
      .map((c) => c.toString(16).padStart(2, '0'))
      .join('')
  )
}

/**
 * شبكة ألوان النسق: 6 صفوف × 10 أعمدة (اللون، ثم 3 تفتيحات و2 تغميق — مثل الوورد).
 * الأبيض يتدرج للغامق فقط، والأسود للفاتح فقط.
 */
export const THEME_GRID: string[][] = (() => {
  const steps = [0.8, 0.6, 0.4, -0.25, -0.5]
  const rows: string[][] = [[...THEME_BASE]]
  for (const step of steps) {
    rows.push(
      THEME_BASE.map((base) => {
        if (base === '#ffffff') return mix(base, -Math.abs(step) * 0.5)
        if (base === '#000000') return mix(base, Math.abs(step) * 0.85)
        return mix(base, step)
      }),
    )
  }
  return rows
})()

/** الألوان القياسية (نفس صف الوورد). */
export const STANDARD_COLORS = [
  '#c00000',
  '#ff0000',
  '#ffc000',
  '#ffff00',
  '#92d050',
  '#00b050',
  '#00b0f0',
  '#0070c0',
  '#002060',
  '#7030a0',
] as const

/** ألوان هوية وادي مكة (ملف الألوان والخطوط المعتمد). */
export const BRAND_COLORS = [
  '#105ea7',
  '#2b3f90',
  '#53519c',
  '#018b85',
  '#24bae9',
  '#1ba64b',
  '#99c23e',
  '#e9a625',
  '#9a559c',
  '#3c3f3c',
] as const

/** ألوان التظليل (نفس ألوان قلم التمييز بالوورد). */
export const HIGHLIGHT_COLORS = [
  '#ffff00',
  '#00ff00',
  '#00ffff',
  '#ff00ff',
  '#0000ff',
  '#ff0000',
  '#000080',
  '#008080',
  '#008000',
  '#800080',
  '#800000',
  '#808000',
  '#808080',
  '#c0c0c0',
  '#000000',
] as const

/** اللون الافتراضي لزر لون الخط (أحمر الوورد) وزر التظليل (أصفر). */
export const DEFAULT_TEXT_COLOR = '#ff0000'
export const DEFAULT_HIGHLIGHT_COLOR = '#ffff00'

/** عدد الألوان المحفوظة في "المستخدمة مؤخرًا". */
export const RECENT_LIMIT = 10

/** إضافة لون لرأس قائمة "المستخدمة مؤخرًا" بلا تكرار. */
export function pushRecent(list: string[], color: string): string[] {
  const normalized = color.toLowerCase()
  return [normalized, ...list.filter((c) => c !== normalized)].slice(0, RECENT_LIMIT)
}
