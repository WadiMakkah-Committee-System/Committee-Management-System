/**
 * الهدف:
 * قاعدة واحدة تحدد هل الملف يُعرض داخل المنصة بدون تنزيل (طلب 2026-12-13:
 * "عرض" الوثيقة والمرفقات)، يستخدمها كل مكان فيه زر "عرض".
 *
 * المدعوم: PDF والصور (png/jpg/jpeg/gif/webp). Word وExcel وPowerPoint تبقى
 * تنزيل في هذي المرحلة (قرار صاحب المشروع 2026-12-13).
 *
 * قرارات:
 * - نوع الصورة يُحدَّد من الامتداد، مو من mime_type اللي أرسله المتصفح وقت
 *   الرفع، ونفس قائمة الخادم في "عرض للحضور" (presentation.py). SVG مستبعد
 *   عمدًا: ملف SVG ممكن يحتوي سكربت.
 * - هذي القاعدة للواجهة فقط (إظهار الزر). المحتوى نفسه يجي من نفس مسارات
 *   التنزيل الحالية، والخادم يفحص الصلاحية فيها.
 */

export type FilePreviewKind = 'pdf' | 'image'

const IMAGE_MEDIA_TYPES: Record<string, string> = {
  png: 'image/png',
  jpg: 'image/jpeg',
  jpeg: 'image/jpeg',
  gif: 'image/gif',
  webp: 'image/webp',
}

/** امتداد الملف بأحرف صغيرة بدون النقطة ('' لو ما فيه امتداد). */
function extensionOf(fileName: string): string {
  const dot = fileName.lastIndexOf('.')
  return dot >= 0 ? fileName.slice(dot + 1).toLowerCase() : ''
}

/**
 * المدخلات: اسم الملف (للامتداد) ونوع MIME المحفوظ وقت الرفع (اختياري).
 * المخرجات: 'pdf' أو 'image'، أو null لو الملف ما يُعرض داخل المنصة.
 */
export function filePreviewKind(fileName: string, mimeType?: string | null): FilePreviewKind | null {
  const ext = extensionOf(fileName ?? '')
  if (ext === 'pdf' || (mimeType ?? '').toLowerCase() === 'application/pdf') return 'pdf'
  if (ext in IMAGE_MEDIA_TYPES) return 'image'
  return null
}

/**
 * الهدف: نوع المحتوى الصحيح للعرض.
 * بعض المسارات ترجع الملف بنوع عام (application/octet-stream)، والمتصفح
 * يحتاج النوع الصحيح عشان يعرض الصورة. المخرجات: نوع MIME أو null.
 */
export function filePreviewMediaType(fileName: string, mimeType?: string | null): string | null {
  const kind = filePreviewKind(fileName, mimeType)
  if (kind === 'pdf') return 'application/pdf'
  if (kind === 'image') return IMAGE_MEDIA_TYPES[extensionOf(fileName)]
  return null
}
