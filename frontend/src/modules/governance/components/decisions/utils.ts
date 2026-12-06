/**
 * الهدف: دوال مساعدة لشاشات إسناد القرارات (وحدة الحوكمة — g0004).
 * مفصولة عن shared.tsx حتى يبقى ملف المكوّنات مكوّنات فقط (Fast Refresh).
 */
import { formatDate } from '@/lib/utils'

/** تنزيل Blob باسم ملف (نفس طريقة صفحات الوحدة الأخرى). */
export function downloadBlob(blob: Blob, fileName: string) {
  const url = URL.createObjectURL(blob)
  const link = document.createElement('a')
  link.href = url
  link.download = fileName
  link.click()
  URL.revokeObjectURL(url)
}

/** نص فترة التنفيذ، أو "بدون تاريخ" إذا التاريخان فاضيين. */
export function decisionDatesText(start: string | null, end: string | null): string {
  if (!start && !end) return 'بدون تاريخ'
  return `${formatDate(start)} — ${formatDate(end)}`
}
