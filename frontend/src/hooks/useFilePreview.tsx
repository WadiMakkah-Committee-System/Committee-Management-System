import { useCallback, useState, type ReactNode } from 'react'
import { FilePreviewModal } from '@/components/ui/FilePreviewModal'
import { filePreviewKind } from '@/lib/filePreview'

/** الملف المطلوب عرضه — نفس مدخلات FilePreviewModal (راجعي توثيقه). */
export interface FilePreviewTarget {
  fileName: string
  mimeType?: string | null
  fetchBlob: () => Promise<Blob>
  onDownload?: () => void
  fileKey?: string
  actions?: ReactNode
}

/**
 * الهدف:
 * زر "عرض" بأي شاشة بأقل كود: الشاشة تستدعي openPreview بالملف، وتضع
 * modal مرة واحدة بالصفحة. بدونه كل شاشة تكرر نفس حالة الملف المختار
 * ونفس النافذة.
 *
 * المخرجات:
 * - openPreview(target): يفتح العارض لهذا الملف.
 * - canPreview(fileName, mimeType): هل يظهر زر "عرض" لهذا الملف أصلًا.
 * - modal: عنصر النافذة (أو null لو مقفلة) — يوضع مرة بالصفحة.
 *
 * التأثيرات الجانبية: لا شيء غير حالة الملف المختار. الجلب داخل النافذة.
 */
export function useFilePreview(): {
  openPreview: (target: FilePreviewTarget) => void
  canPreview: (fileName: string, mimeType?: string | null) => boolean
  modal: ReactNode
} {
  const [target, setTarget] = useState<FilePreviewTarget | null>(null)
  const close = useCallback(() => setTarget(null), [])
  const canPreview = useCallback(
    (fileName: string, mimeType?: string | null) => filePreviewKind(fileName, mimeType) !== null,
    [],
  )
  const modal = target ? <FilePreviewModal open onClose={close} {...target} /> : null
  return { openPreview: setTarget, canPreview, modal }
}
