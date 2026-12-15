/**
 * الهدف:
 * عرض محتوى ملف داخل المنصة (طلب 2026-12-13): PDF عبر PdfViewer، والصور كما
 * هي، وأي نوع ثاني رسالة واضحة وزر تنزيل. يستخدمه FilePreviewModal (نافذة
 * المرفقات) وصفحة تفاصيل الوثيقة (الوثيقة معروضة بالصفحة نفسها).
 *
 * المدخلات (Props):
 * - fileName / mimeType: لتحديد طريقة العرض (filePreviewKind).
 * - fetchBlob: يجلب الملف من مسار يفحص الصلاحية بالخادم. ما يُستدعى للأنواع
 *   اللي ما تُعرض.
 * - onDownload: زر التنزيل للأنواع اللي ما تُعرض. اختياري: ما يُمرَّر لمن ما
 *   يملك صلاحية التنزيل.
 * - fileKey: مفتاح الكاش (معرّف الملف). keepForMs: مدة بقاء الملف بالذاكرة بعد
 *   إغلاق العرض (0 افتراضيًا) — صفحة الوثيقة تحفظه دقيقتين عشان الرجوع لها ما
 *   يعيد التنزيل.
 * - fill: يملأ ارتفاع العنصر الأب (الأب يحدد الارتفاع). بدونه ارتفاعات ثابتة
 *   مناسبة للنافذة المنبثقة.
 *
 * التأثيرات الجانبية: طلب واحد للملف (من الكاش لو موجود).
 */
import { useEffect, useRef } from 'react'
import { useQuery } from '@tanstack/react-query'
import { Download, FileText, RotateCcw } from 'lucide-react'
import { Spinner } from './Spinner'
import { Button } from './Button'
import { PdfViewer } from './PdfViewer'
import { filePreviewKind, filePreviewMediaType } from '@/lib/filePreview'
import { cn, extractErrorMessage } from '@/lib/utils'

/** إطار الحالات غير PDF عند ملء مساحة بالصفحة (عارض PDF له إطاره الخاص). */
const FILL_FRAME = 'h-full rounded-sm border border-border-default bg-bg-surface'

export interface FileViewerProps {
  fileName: string
  mimeType?: string | null
  fetchBlob: () => Promise<Blob>
  onDownload?: () => void
  fileKey?: string
  keepForMs?: number
  fill?: boolean
  enabled?: boolean
}

export function FileViewer({
  fileName,
  mimeType,
  fetchBlob,
  onDownload,
  fileKey,
  keepForMs = 0,
  fill = false,
  enabled = true,
}: FileViewerProps) {
  const kind = filePreviewKind(fileName, mimeType)
  const mediaType = filePreviewMediaType(fileName, mimeType)

  const query = useQuery({
    queryKey: ['file-preview', fileKey ?? fileName],
    queryFn: async () => {
      const blob = await fetchBlob()
      // بعض المسارات ترجع نوعًا عامًا — المتصفح يحتاج النوع الصحيح لعرض الصورة.
      return mediaType && blob.type !== mediaType ? new Blob([blob], { type: mediaType }) : blob
    },
    enabled: enabled && kind !== null,
    gcTime: keepForMs,
    staleTime: Infinity,
    retry: false,
    refetchOnWindowFocus: false,
  })

  if (kind === null) {
    return (
      <div
        className={cn(
          'flex flex-col items-center justify-center gap-3 p-4 text-center',
          fill ? FILL_FRAME : 'min-h-[30vh]',
        )}
      >
        <div className="flex h-12 w-12 items-center justify-center rounded-md bg-brand-primary/10 text-brand-primary">
          <FileText size={22} />
        </div>
        <p className="text-sm text-text-muted">لا يمكن عرض هذا النوع من الملفات داخل المنصة.</p>
        {onDownload && (
          <Button size="sm" icon={<Download size={14} />} onClick={onDownload}>
            تنزيل الملف
          </Button>
        )}
      </div>
    )
  }

  if (query.isPending) {
    return (
      <div className={cn('flex items-center justify-center', fill ? FILL_FRAME : 'min-h-[50vh]')}>
        <Spinner />
      </div>
    )
  }

  if (query.isError) {
    return (
      <div
        className={cn(
          'flex flex-col items-center justify-center gap-3 p-4 text-center',
          fill ? FILL_FRAME : 'min-h-[30vh]',
        )}
      >
        <p className="text-sm text-danger">{extractErrorMessage(query.error)}</p>
        <Button variant="secondary" size="sm" icon={<RotateCcw size={14} />} onClick={() => void query.refetch()}>
          إعادة المحاولة
        </Button>
      </div>
    )
  }

  if (kind === 'pdf') return <PdfViewer blob={query.data} heightClassName={fill ? 'h-full' : undefined} />
  return <ImagePreview blob={query.data} alt={fileName} fill={fill} />
}

/**
 * صورة كاملة داخل المساحة، مع تمرير لو كانت أكبر منها.
 * رابط الـBlob يُنشأ ويُحرَّر داخل نفس الـeffect ويُربط بالصورة مباشرة: لو
 * انحفظ الرابط بـuseMemo، إعادة تشغيل الـeffect (StrictMode) تحرره والصورة
 * تبقى على رابط ميت.
 */
function ImagePreview({ blob, alt, fill }: { blob: Blob; alt: string; fill: boolean }) {
  const imgRef = useRef<HTMLImageElement | null>(null)
  useEffect(() => {
    const url = URL.createObjectURL(blob)
    if (imgRef.current) imgRef.current.src = url
    return () => URL.revokeObjectURL(url)
  }, [blob])
  return (
    <div
      className={cn(
        'flex items-center justify-center overflow-auto rounded-sm bg-bg-elevated p-2',
        fill ? 'h-full border border-border-default' : 'max-h-[70vh]',
      )}
    >
      <img
        ref={imgRef}
        alt={alt}
        className={cn('max-w-full rounded-sm object-contain', fill ? 'max-h-full' : 'max-h-[68vh]')}
      />
    </div>
  )
}
