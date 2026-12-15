/**
 * الهدف: عرض ملف مرفق داخل نافذة منبثقة بدل إجبار المستخدم على تنزيله أولًا.
 * بُني أول مرة لمهام الجهات (طلب لجين 2026-12)، وصار العارض العام لمرفقات
 * الاجتماعات والمهام والقرارات والتذاكر (طلب 2026-12-13). الوثائق نفسها
 * تنعرض بصفحة تفاصيلها (DocumentDetailPage) بنفس مكوّن العرض (FileViewer).
 *
 * الدعم (نفس قاعدة filePreviewKind): PDF (عبر PdfViewer، يشتغل على الجوال)
 * والصور. أي نوع ثاني تظهر له رسالة وزر تنزيل، بدون ما يُجلب الملف أصلًا.
 *
 * المدخلات (Props):
 * - fetchBlob: دالة تجلب الملف من نفس مسار التنزيل الحالي بكل شاشة (الخادم
 *   يفحص الصلاحية فيه). تُستدعى مرة عند الفتح فقط.
 * - mimeType: نوع الملف المحفوظ وقت الرفع (اختياري — الامتداد يكفي غالبًا).
 * - onDownload: زر "تنزيل" بأسفل النافذة. اختياري: المستدعي ما يمرره لمن ما
 *   يملك صلاحية التنزيل.
 * - fileKey: مفتاح يميّز الملف (مثل معرّفه) لو احتمال يتكرر نفس الاسم.
 * - actions: أزرار إضافية بأسفل النافذة.
 *
 * التأثيرات الجانبية: طلب واحد للملف عند الفتح. ما يُحفظ بالكاش بعد الإغلاق.
 */
import type { ReactNode } from 'react'
import { Download } from 'lucide-react'
import { Modal } from './Modal'
import { Button } from './Button'
import { FileViewer } from './FileViewer'

interface Props {
  open: boolean
  onClose: () => void
  fileName: string
  mimeType?: string | null
  fetchBlob: () => Promise<Blob>
  onDownload?: () => void
  fileKey?: string
  actions?: ReactNode
}

export function FilePreviewModal({ open, onClose, fileName, mimeType, fetchBlob, onDownload, fileKey, actions }: Props) {
  return (
    <Modal
      open={open}
      onClose={onClose}
      title={fileName}
      size="xl"
      footer={
        onDownload || actions ? (
          <>
            {actions}
            {onDownload && (
              <Button size="sm" icon={<Download size={14} />} onClick={onDownload}>
                تنزيل
              </Button>
            )}
          </>
        ) : undefined
      }
    >
      <FileViewer
        fileName={fileName}
        mimeType={mimeType}
        fetchBlob={fetchBlob}
        onDownload={onDownload}
        fileKey={fileKey}
        enabled={open}
      />
    </Modal>
  )
}
