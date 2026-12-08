/**
 * الهدف: معاينة ملف مرفق داخل نافذة منبثقة بدل إجباره على التحميل أولًا
 * (طلب لجين 2026-12) — لا يوجد مكوّن مشابه بالتطبيق حاليًا (كل شاشات
 * المرفقات تحمّل مباشرة)، فبُني هنا بشكل عام قابل لإعادة الاستخدام بأي
 * شاشة مرفقات لاحقًا (مهام الجهات أول من يستخدمه).
 *
 * الدعم: صور (img) وPDF (iframe) مباشرة. أي نوع آخر (Word/Excel/ضغط...)
 * لا معاينة متصفح له أصلًا دون مكتبات خارجية ثقيلة — تظهر رسالة واضحة
 * وزر تحميل بدلًا من شاشة فارغة.
 *
 * المدخلات (Props): fetchBlob دالة تجلب الملف (نفس نداء التحميل الحالي
 * بكل شاشة، بلا تكرار لمنطق الجلب نفسه) — تُستدعى فقط عند الفتح الفعلي.
 */
import { useEffect, useState } from 'react'
import { Download } from 'lucide-react'
import { Modal } from './Modal'
import { Spinner } from './Spinner'
import { Button } from './Button'
import { extractErrorMessage } from '@/lib/utils'

interface Props {
  open: boolean
  onClose: () => void
  fileName: string
  mimeType: string
  fetchBlob: () => Promise<Blob>
  onDownload: () => void
}

export function FilePreviewModal({ open, onClose, fileName, mimeType, fetchBlob, onDownload }: Props) {
  const [url, setUrl] = useState<string | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [loading, setLoading] = useState(false)

  useEffect(() => {
    if (!open) return
    let objectUrl: string | null = null
    let cancelled = false
    setLoading(true)
    setError(null)
    setUrl(null)
    fetchBlob()
      .then((blob) => {
        if (cancelled) return
        objectUrl = URL.createObjectURL(blob)
        setUrl(objectUrl)
      })
      .catch((err) => {
        if (!cancelled) setError(extractErrorMessage(err))
      })
      .finally(() => {
        if (!cancelled) setLoading(false)
      })
    return () => {
      cancelled = true
      if (objectUrl) URL.revokeObjectURL(objectUrl)
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [open, fileName])

  const isImage = mimeType.startsWith('image/')
  const isPdf = mimeType === 'application/pdf'
  const canPreview = isImage || isPdf

  return (
    <Modal open={open} onClose={onClose} title={fileName} size="lg">
      <div className="flex min-h-[50vh] flex-col items-center justify-center gap-3 p-2">
        {loading && <Spinner />}
        {!loading && error && <p className="text-sm text-danger">{error}</p>}
        {!loading && !error && url && isImage && (
          <img src={url} alt={fileName} className="max-h-[70vh] max-w-full rounded-sm object-contain" />
        )}
        {!loading && !error && url && isPdf && (
          <iframe src={url} title={fileName} className="h-[70vh] w-full rounded-sm border border-border-default" />
        )}
        {!loading && !error && url && !canPreview && (
          <>
            <p className="text-sm text-text-muted">لا يمكن معاينة هذا النوع من الملفات هنا.</p>
            <Button size="sm" icon={<Download size={14} />} onClick={onDownload}>
              تحميل الملف
            </Button>
          </>
        )}
      </div>
    </Modal>
  )
}
