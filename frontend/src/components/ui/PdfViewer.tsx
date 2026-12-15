/**
 * الهدف:
 * عرض ملف PDF كامل داخل المنصة بدون تنزيل (طلب 2026-12-13: زر "عرض" للوثائق
 * والمرفقات)، بشكل واحد على الكمبيوتر والجوال.
 *
 * لماذا pdf.js وليس عارض المتصفح (iframe)؟
 * - Chrome على أندرويد ما فيه عارض PDF داخل الصفحة أصلًا (الإطار يطلع فاضي)،
 *   وSafari على الآيفون يعرض أحيانًا الصفحة الأولى بس.
 * - عارض المتصفح فيه زر تنزيل وطباعة خاص فيه، فيطلع حتى لمن ما يملك صلاحية
 *   التنزيل بالمنصة. هنا زر التنزيل يتحكم فيه المستدعي حسب الصلاحية.
 * - pdf.js موجود أصلًا بالمشروع (العرض للحضور داخل غرفة الاجتماع).
 *
 * المسؤولية:
 * - تحميل الملف مرة واحدة، وعرض كل الصفحات تحت بعض بعرض المساحة المتاحة.
 * - رسم الصفحة فقط لما تقرب من الشاشة، وتفريغها لما تبعد، عشان ملف فيه مئات
 *   الصفحات ما يستهلك ذاكرة الجهاز (مهم للجوال).
 * - تكبير وتصغير، ورقم الصفحة الحالية من عدد الصفحات.
 *
 * المدخلات (Props):
 * - blob: محتوى ملف PDF (جلبه المستدعي من مسار تنزيل يفحص الصلاحية بالخادم).
 * - heightClassName: ارتفاع العارض (افتراضيًا 70% من الشاشة — مناسب للنافذة المنبثقة).
 *
 * الأخطاء المحتملة: ملف تالف أو محمي بكلمة مرور ← رسالة واضحة بدل شاشة فاضية.
 *
 * الاعتماديات: pdfjs-dist (عبر loadPdfJs)، useElementSize.
 */
import { useCallback, useEffect, useRef, useState, type RefObject } from 'react'
import { Loader2, Maximize2, ZoomIn, ZoomOut } from 'lucide-react'
import type { PDFDocumentProxy, RenderTask } from 'pdfjs-dist'
import { useElementSize } from '@/hooks/useElementSize'
import { loadPdfJs } from '@/lib/pdfjs'
import { cn } from '@/lib/utils'

const ZOOM_STEPS = [0.5, 0.75, 1, 1.25, 1.5, 2, 3]
/** أقصى عرض للصفحة عند "ملاءمة العرض" — الصفحة الأعرض من كذا تصير صعبة القراءة سطرًا سطرًا. */
const MAX_FIT_WIDTH = 1000
/** المسافة الداخلية حول الصفحات (p-4 = 16px من كل جهة). */
const PAGES_PADDING = 32
/** دقة الرسم القصوى: أعلى من 2 تضاعف الذاكرة بدون فرق واضح بالقراءة. */
const MAX_PIXEL_RATIO = 2

interface PdfViewerProps {
  blob: Blob
  heightClassName?: string
}

export function PdfViewer({ blob, heightClassName = 'h-[70vh] min-h-[320px]' }: PdfViewerProps) {
  const { ref: scrollRef, size } = useElementSize<HTMLDivElement>()
  const [doc, setDoc] = useState<PDFDocumentProxy | null>(null)
  const [loadError, setLoadError] = useState<string | null>(null)
  // نسبة ارتفاع الصفحة الأولى لعرضها — مقاس مبدئي لكل الصفحات قبل رسمها (أغلب الملفات صفحاتها بنفس المقاس).
  const [firstPageRatio, setFirstPageRatio] = useState(Math.SQRT2)
  const [zoomIndex, setZoomIndex] = useState(ZOOM_STEPS.indexOf(1))
  const [currentPage, setCurrentPage] = useState(1)

  // تحميل الملف مرة لكل Blob.
  useEffect(() => {
    let disposed = false
    let loaded: PDFDocumentProxy | null = null
    void (async () => {
      try {
        const pdfjs = await loadPdfJs()
        const data = new Uint8Array(await blob.arrayBuffer())
        loaded = await pdfjs.getDocument({ data }).promise
        if (disposed) {
          void loaded.destroy()
          return
        }
        const first = await loaded.getPage(1)
        const base = first.getViewport({ scale: 1 })
        if (disposed) return
        setFirstPageRatio(base.height / base.width)
        setDoc(loaded)
        setLoadError(null)
      } catch (err) {
        if (disposed) return
        setLoadError(
          (err as { name?: string })?.name === 'PasswordException'
            ? 'هذا الملف محمي بكلمة مرور، ولا يمكن عرضه داخل المنصة.'
            : 'تعذّر فتح الملف للعرض.',
        )
      }
    })()
    return () => {
      disposed = true
      if (loaded) void loaded.destroy()
    }
  }, [blob])

  const fitWidth = Math.min(Math.max(size.width - PAGES_PADDING, 0), MAX_FIT_WIDTH)
  const zoom = ZOOM_STEPS[zoomIndex]
  const pageWidth = Math.floor(fitWidth * zoom)
  const numPages = doc?.numPages ?? 0

  // رقم الصفحة الحالية: أول صفحة يمر نصها بأعلى ربع المساحة الظاهرة.
  const frameRef = useRef<number | null>(null)
  const handleScroll = useCallback(() => {
    if (frameRef.current !== null) return
    frameRef.current = window.requestAnimationFrame(() => {
      frameRef.current = null
      const container = scrollRef.current
      if (!container) return
      const marker = container.getBoundingClientRect().top + container.clientHeight / 4
      const pages = container.querySelectorAll<HTMLElement>('[data-pdf-page]')
      let found = 1
      for (const el of pages) {
        if (el.getBoundingClientRect().top <= marker) found = Number(el.dataset.pdfPage)
        else break
      }
      setCurrentPage(found)
    })
  }, [scrollRef])

  useEffect(
    () => () => {
      if (frameRef.current !== null) window.cancelAnimationFrame(frameRef.current)
    },
    [],
  )

  const toolButton =
    'flex h-8 w-8 items-center justify-center rounded-sm text-text-secondary transition-colors hover:bg-bg-surface hover:text-text-primary disabled:opacity-40 disabled:hover:bg-transparent'

  return (
    <div className={cn('flex w-full flex-col overflow-hidden rounded-sm border border-border-default bg-bg-elevated', heightClassName)}>
      <div className="flex shrink-0 items-center justify-between gap-2 border-b border-border-default px-2 py-1.5">
        <div className="flex items-center gap-0.5">
          <button
            type="button"
            className={toolButton}
            onClick={() => setZoomIndex((i) => Math.min(i + 1, ZOOM_STEPS.length - 1))}
            disabled={!doc || zoomIndex === ZOOM_STEPS.length - 1}
            aria-label="تكبير"
            title="تكبير"
          >
            <ZoomIn size={16} />
          </button>
          <span className="min-w-[3.25rem] text-center text-xs tabular-nums text-text-secondary">{Math.round(zoom * 100)}%</span>
          <button
            type="button"
            className={toolButton}
            onClick={() => setZoomIndex((i) => Math.max(i - 1, 0))}
            disabled={!doc || zoomIndex === 0}
            aria-label="تصغير"
            title="تصغير"
          >
            <ZoomOut size={16} />
          </button>
          <button
            type="button"
            className={toolButton}
            onClick={() => setZoomIndex(ZOOM_STEPS.indexOf(1))}
            disabled={!doc || zoom === 1}
            aria-label="ملاءمة العرض"
            title="ملاءمة العرض"
          >
            <Maximize2 size={15} />
          </button>
        </div>
        {numPages > 0 && (
          <span className="text-xs text-text-secondary" aria-live="polite">
            الصفحة {currentPage} من {numPages}
          </span>
        )}
      </div>

      <div ref={scrollRef} onScroll={handleScroll} className="relative min-h-0 flex-1 overflow-auto">
        {loadError ? (
          <p className="flex h-full items-center justify-center p-6 text-center text-sm text-danger">{loadError}</p>
        ) : !doc || pageWidth <= 0 ? (
          <div className="flex h-full items-center justify-center">
            <Loader2 size={26} className="animate-spin text-text-muted" aria-label="جارٍ تحميل الملف" />
          </div>
        ) : (
          // dir="ltr": الصفحات والتمرير الأفقي عند التكبير يبدؤون من اليسار مثل الملف نفسه.
          <div dir="ltr" className="mx-auto flex w-max flex-col items-center gap-3 p-4">
            {Array.from({ length: numPages }, (_, i) => (
              <PdfPage
                key={i + 1}
                doc={doc}
                pageNumber={i + 1}
                width={pageWidth}
                fallbackRatio={firstPageRatio}
                rootRef={scrollRef}
              />
            ))}
          </div>
        )}
      </div>
    </div>
  )
}

/**
 * صفحة واحدة: مكانها محجوز بمقاسها من البداية (عشان شريط التمرير يكون صحيح)،
 * وتنرسم فقط لما تقرب من المساحة الظاهرة، وتتفرّغ من الذاكرة لما تبعد.
 */
function PdfPage({
  doc,
  pageNumber,
  width,
  fallbackRatio,
  rootRef,
}: {
  doc: PDFDocumentProxy
  pageNumber: number
  width: number
  fallbackRatio: number
  rootRef: RefObject<HTMLDivElement | null>
}) {
  const holderRef = useRef<HTMLDivElement | null>(null)
  const canvasRef = useRef<HTMLCanvasElement | null>(null)
  const renderTaskRef = useRef<RenderTask | null>(null)
  const [visible, setVisible] = useState(false)
  const [ratio, setRatio] = useState<number | null>(null)
  const [rendered, setRendered] = useState(false)
  const [failed, setFailed] = useState(false)

  // قرب الصفحة من المساحة الظاهرة (مسافة شاشة ونص قبلها وبعدها).
  useEffect(() => {
    const holder = holderRef.current
    if (!holder) return
    const observer = new IntersectionObserver(
      ([entry]) => {
        setVisible(entry.isIntersecting)
        if (!entry.isIntersecting) {
          // تفريغ الصفحة البعيدة من الذاكرة — تنرسم من جديد لما يرجع لها المستخدم.
          renderTaskRef.current?.cancel()
          const canvas = canvasRef.current
          if (canvas) {
            canvas.width = 0
            canvas.height = 0
          }
          setRendered(false)
        }
      },
      { root: rootRef.current, rootMargin: '150% 0px' },
    )
    observer.observe(holder)
    return () => observer.disconnect()
  }, [rootRef])

  // الرسم: يُلغى أي رسم سابق قبل البدء (نفس الـcanvas ما يقبل رسمين بنفس الوقت).
  useEffect(() => {
    if (!visible || width <= 0) return
    let stale = false
    void (async () => {
      try {
        const previous = renderTaskRef.current
        if (previous) {
          previous.cancel()
          await previous.promise.catch(() => {})
        }
        if (stale) return
        const page = await doc.getPage(pageNumber)
        const canvas = canvasRef.current
        if (stale || !canvas) return
        const base = page.getViewport({ scale: 1 })
        setRatio(base.height / base.width)
        const dpr = Math.min(window.devicePixelRatio || 1, MAX_PIXEL_RATIO)
        const viewport = page.getViewport({ scale: (width / base.width) * dpr })
        canvas.width = Math.floor(viewport.width)
        canvas.height = Math.floor(viewport.height)
        canvas.style.width = `${Math.floor(viewport.width / dpr)}px`
        canvas.style.height = `${Math.floor(viewport.height / dpr)}px`
        const task = page.render({ canvas, viewport })
        renderTaskRef.current = task
        await task.promise
        if (!stale) {
          setRendered(true)
          setFailed(false)
        }
      } catch (err) {
        // الإلغاء طبيعي (تمرير سريع، تكبير، إغلاق العارض).
        if (!stale && (err as { name?: string })?.name !== 'RenderingCancelledException') setFailed(true)
      }
    })()
    return () => {
      stale = true
    }
  }, [doc, pageNumber, visible, width])

  useEffect(() => () => renderTaskRef.current?.cancel(), [])

  const height = Math.round(width * (ratio ?? fallbackRatio))

  return (
    <div
      ref={holderRef}
      data-pdf-page={pageNumber}
      className="relative shrink-0 overflow-hidden rounded-xs bg-white shadow-md"
      style={{ width, height }}
    >
      {/* dir="ltr" ضروري: canvas يرث اتجاه الصفحة (RTL) وpdf.js يرسم الحروف على افتراض LTR. */}
      <canvas ref={canvasRef} dir="ltr" className={cn('block', !rendered && 'invisible')} />
      {!rendered && !failed && (
        <div className="absolute inset-0 flex items-center justify-center">
          <Loader2 size={20} className="animate-spin text-[#6B7280]" />
        </div>
      )}
      {failed && (
        <p dir="rtl" className="absolute inset-0 flex items-center justify-center p-4 text-center text-sm text-[#6B7280]">
          تعذّر عرض هذه الصفحة.
        </p>
      )}
    </div>
  )
}
