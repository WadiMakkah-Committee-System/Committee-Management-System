/**
 * "عرض للحضور" (2026-11-30): هل المرفق قابل للعرض داخل غرفة الاجتماع، وكيف.
 * نفس قاعدة الخادم بالضبط (backend/app/services/meeting_service/presentation.py::
 * presentable_kind) — الواجهة تستخدمها لإظهار زر "اعرض" فقط، والخادم يتحقق من جديد.
 *
 * - pdf: يُعرض كما هو.
 * - image: صورة (صفحة واحدة).
 * - office: Word/PowerPoint — الخادم يحوّلها لـPDF (أول عرض قد ياخذ ثواني).
 * - null: غير مدعوم (مثل Excel أو الملفات المضغوطة).
 */
import { queryOptions } from '@tanstack/react-query'
import { isAxiosError } from 'axios'
import { fetchMeetingAttachmentPreview } from '@/api/meetings'
import type { MeetingAttachment } from '@/types'

export type PresentableKind = 'pdf' | 'image' | 'office'

/**
 * أدوات "اعرض" اللي تمررها غرفة الاجتماع للوحات (الأجندة والمرفقات).
 * - canPresent: من يقدر يعرض (رئيس اللجنة/مدير الأجندة — الخادم يتحقق).
 * - presentingDocumentId: الملف المعروض الآن (عليه "معروض" وزر إنهاء).
 * - onPresent/onStopPresenting: ترجع true عند النجاح (الأخطاء تُعرض كتنبيه من الغرفة).
 */
export interface PresentControls {
  canPresent: boolean
  presentingDocumentId: string | null
  onPresent: (attachment: MeetingAttachment) => Promise<boolean>
  onStopPresenting: () => Promise<boolean>
}

const IMAGE_EXTENSIONS = new Set(['png', 'jpg', 'jpeg', 'gif', 'webp'])
const OFFICE_EXTENSIONS = new Set(['doc', 'docx', 'odt', 'rtf', 'ppt', 'pptx', 'pps', 'ppsx', 'odp'])

/** امتداد الملف بأحرف صغيرة بدون النقطة ('' لو ما فيه امتداد). */
function extensionOf(fileName: string): string {
  const dot = fileName.lastIndexOf('.')
  return dot >= 0 ? fileName.slice(dot + 1).toLowerCase() : ''
}

/**
 * المدخلات: اسم الملف ونوع MIME المحفوظ.
 * المخرجات: نوع العرض أو null لو الملف ما يُعرض.
 */
export function presentableKind(fileName: string, mimeType?: string | null): PresentableKind | null {
  const ext = extensionOf(fileName)
  if (ext === 'pdf' || (mimeType ?? '').toLowerCase() === 'application/pdf') return 'pdf'
  if (IMAGE_EXTENSIONS.has(ext)) return 'image'
  if (OFFICE_EXTENSIONS.has(ext)) return 'office'
  return null
}

/**
 * استعلام نسخة العرض (PDF/صورة) لمرفق — مشترك بين PresentationStage (العرض عند
 * الكل) وزر "اعرض" (العارض يجهّز الملف أول قبل ما يبث للكل، فلو فيه مشكلة تظهر
 * له هو بس، والتحويل يكون جاهز لما يفتحه الباقين). الملف ثابت ⇒ staleTime لا نهائي.
 */
export function presentationPreviewQuery(meetingId: string, documentId: string) {
  return queryOptions({
    queryKey: ['meetings', meetingId, 'attachment-preview', documentId] as const,
    queryFn: () => fetchMeetingAttachmentPreview(meetingId, documentId),
    staleTime: Infinity,
    gcTime: 30 * 60_000,
    // 4xx (نوع غير مدعوم/ملف ما تحوّل/بلا صلاحية) ما تفيد إعادتها — مرة وحدة لأخطاء الشبكة/الخادم بس.
    retry: (failureCount, error) =>
      !(isAxiosError(error) && error.response && error.response.status < 500) && failureCount < 1,
  })
}
