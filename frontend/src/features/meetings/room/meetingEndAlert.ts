/**
 * الهدف:
 * قاعدة "تنبيه قرب انتهاء الاجتماع" داخل غرفة الاجتماع (طلب صاحب المشروع
 * 2026-12-13): تنبيه قبل النهاية بعشر دقائق، وتنبيه ثاني قبلها بخمس دقائق.
 *
 * قرارات صاحب المشروع (2026-12-13):
 * - التنبيه لكل الحاضرين بالغرفة، وزر "تمديد الاجتماع" فقط لمن يملك التمديد.
 * - داخل غرفة الاجتماع فقط (بدون إشعار بالجرس).
 * - التمديد يبقى (اعتماد طلب إدارة المالية والمشتريات بدل إلغاء زر التمديد).
 *
 * دوال بحتة (بدون حالة) عشان تنختبر بسهولة؛ المكوّن MeetingEndAlert يستخدمها.
 */

const MINUTE_MS = 60_000

export type MeetingEndAlertStage = 10 | 5

export interface MeetingEndAlertInfo {
  /** المرحلة: 10 (بين عشر وخمس دقائق متبقية) أو 5 (خمس دقائق أو أقل). */
  stage: MeetingEndAlertStage
  /** الدقائق المتبقية مقرّبة للأعلى (لعرضها للمستخدم). */
  minutesLeft: number
}

/**
 * المدخلات: وقت نهاية الاجتماع والوقت الحالي (ملي ثانية).
 * المخرجات: مرحلة التنبيه والدقائق المتبقية، أو null خارج آخر عشر دقائق أو بعد النهاية.
 * لو دخل المستخدم الغرفة وباقي سبع دقائق مثلًا، يطلع له تنبيه العشر دقائق فورًا.
 */
export function meetingEndAlertInfo(endAtMs: number, nowMs: number): MeetingEndAlertInfo | null {
  const remaining = endAtMs - nowMs
  if (!Number.isFinite(remaining) || remaining <= 0 || remaining > 10 * MINUTE_MS) return null
  return {
    stage: remaining <= 5 * MINUTE_MS ? 5 : 10,
    minutesLeft: Math.max(1, Math.ceil(remaining / MINUTE_MS)),
  }
}

/** عدد الدقائق بصيغة عربية سليمة: دقيقة واحدة، دقيقتان، ٣–١٠ دقائق. */
export function formatMinutesLeft(minutes: number): string {
  if (minutes <= 1) return 'دقيقة واحدة'
  if (minutes === 2) return 'دقيقتان'
  if (minutes <= 10) return `${minutes} دقائق`
  return `${minutes} دقيقة`
}
