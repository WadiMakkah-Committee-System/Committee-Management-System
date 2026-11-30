import { useCallback, useEffect, useRef, useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import { ChevronLeft, ChevronRight, EyeOff, FileText, Loader2, MonitorUp, RotateCcw, Square } from 'lucide-react'
import type { PDFDocumentProxy, RenderTask } from 'pdfjs-dist'
import type { LivePresentation } from '@/hooks/useMeetingRealtime'
import { cn, extractErrorMessage } from '@/lib/utils'
import { presentationPreviewQuery } from './presentable'

type PdfJs = typeof import('pdfjs-dist')

let pdfjsPromise: Promise<PdfJs> | null = null

/**
 * يحمّل pdf.js عند أول عرض فقط (مكتبة كبيرة — ما تدخل بحزمة الصفحة الأساسية)
 * ويضبط الـworker (ملف منفصل يبنيه Vite ويعطينا رابطه). لو فشل التحميل (انقطاع نت)
 * نصفّر الوعد عشان "إعادة المحاولة" تحاول من جديد.
 */
function loadPdfJs(): Promise<PdfJs> {
  pdfjsPromise ??= Promise.all([import('pdfjs-dist'), import('pdfjs-dist/build/pdf.worker.min.mjs?url')])
    .then(([pdfjs, worker]) => {
      pdfjs.GlobalWorkerOptions.workerSrc = worker.default
      return pdfjs
    })
    .catch((err: unknown) => {
      pdfjsPromise = null
      throw err
    })
  return pdfjsPromise
}

/** حجم عنصر يتحدّث مع تغيّر مساحته (فتح/طي اللوحات، تكبير النافذة). */
function useElementSize<T extends HTMLElement>() {
  const ref = useRef<T | null>(null)
  const [size, setSize] = useState({ width: 0, height: 0 })
  useEffect(() => {
    const el = ref.current
    if (!el) return
    const observer = new ResizeObserver(([entry]) => {
      const { width, height } = entry.contentRect
      setSize((prev) =>
        Math.round(prev.width) === Math.round(width) && Math.round(prev.height) === Math.round(height)
          ? prev
          : { width, height },
      )
    })
    observer.observe(el)
    return () => observer.disconnect()
  }, [])
  return { ref, size }
}

/**
 * صفحة PDF واحدة مرسومة على canvas بحجم يناسب المساحة (contain) وبدقة الشاشة.
 * onNumPages: عدد صفحات الملف بعد تحميله (لأزرار التقليب).
 */
function PdfPageView({
  blob,
  page,
  onNumPages,
  onError,
}: {
  blob: Blob
  page: number
  onNumPages: (n: number) => void
  onError: (message: string) => void
}) {
  const { ref: boxRef, size } = useElementSize<HTMLDivElement>()
  const canvasRef = useRef<HTMLCanvasElement | null>(null)
  const renderTaskRef = useRef<RenderTask | null>(null)
  const [doc, setDoc] = useState<PDFDocumentProxy | null>(null)

  // تحميل الملف مرة لكل Blob.
  useEffect(() => {
    let disposed = false
    let loaded: PDFDocumentProxy | null = null
    void (async () => {
      try {
        const pdfjs = await loadPdfJs()
        const data = new Uint8Array(await blob.arrayBuffer())
        const task = pdfjs.getDocument({ data })
        loaded = await task.promise
        if (disposed) {
          void loaded.destroy()
          return
        }
        setDoc(loaded)
        onNumPages(loaded.numPages)
      } catch {
        if (!disposed) onError('تعذّر فتح الملف للعرض')
      }
    })()
    return () => {
      disposed = true
      setDoc(null)
      if (loaded) void loaded.destroy()
    }
  }, [blob, onNumPages, onError])

  // رسم الصفحة الحالية — يُلغى الرسم السابق قبل البدء (نفس الـcanvas ما يقبل رسمين معًا).
  useEffect(() => {
    if (!doc || size.width < 10 || size.height < 10) return
    let stale = false
    void (async () => {
      try {
        const previous = renderTaskRef.current
        if (previous) {
          previous.cancel()
          await previous.promise.catch(() => {})
        }
        if (stale) return
        const pdfPage = await doc.getPage(Math.min(Math.max(page, 1), doc.numPages))
        const canvas = canvasRef.current
        if (stale || !canvas) return
        const base = pdfPage.getViewport({ scale: 1 })
        const fit = Math.min(size.width / base.width, size.height / base.height)
        const dpr = window.devicePixelRatio || 1
        const viewport = pdfPage.getViewport({ scale: fit * dpr })
        canvas.width = Math.floor(viewport.width)
        canvas.height = Math.floor(viewport.height)
        canvas.style.width = `${Math.floor(viewport.width / dpr)}px`
        canvas.style.height = `${Math.floor(viewport.height / dpr)}px`
        const task = pdfPage.render({ canvas, viewport })
        renderTaskRef.current = task
        await task.promise
      } catch (err) {
        // الإلغاء طبيعي (تقليب سريع/تغيّر المقاس)، وبعد إغلاق العرض (stale) ما نعرض خطأ.
        if (!stale && (err as { name?: string })?.name !== 'RenderingCancelledException') {
          onError('تعذّر عرض هذه الصفحة')
        }
      }
    })()
    return () => {
      stale = true
    }
  }, [doc, page, size.width, size.height, onError])

  return (
    <div ref={boxRef} className="absolute inset-x-3 bottom-16 top-12 flex items-center justify-center">
      {!doc && <Loader2 size={26} className="animate-spin text-white/60" />}
      {/* dir="ltr" ضروري: canvas يرث اتجاه الصفحة (RTL) وpdf.js يرسم كل حرف بموضعه
          على افتراض LTR — بدونه تطلع الحروف العربية مفكوكة ومزاحة. */}
      <canvas ref={canvasRef} dir="ltr" className={cn('rounded-sm bg-white shadow-2xl', !doc && 'hidden')} />
    </div>
  )
}

/** صورة معروضة كاملة داخل المساحة (صفحة واحدة). */
function ImageView({ blob }: { blob: Blob }) {
  const [url, setUrl] = useState<string | null>(null)
  useEffect(() => {
    const next = URL.createObjectURL(blob)
    setUrl(next)
    return () => URL.revokeObjectURL(next)
  }, [blob])
  return (
    <div className="absolute inset-x-3 bottom-16 top-12 flex items-center justify-center">
      {url && <img src={url} alt="" className="max-h-full max-w-full rounded-sm object-contain shadow-2xl" />}
    </div>
  )
}

const controlButton =
  'flex h-9 w-9 items-center justify-center rounded-full text-white transition-all hover:bg-white/15 active:scale-95 disabled:opacity-30 disabled:hover:bg-transparent'

/**
 * الهدف ("عرض للحضور" — 2026-11-30):
 * الملف المعروض بالمساحة الكبيرة بغرفة الاجتماع، بدل الفيديو (الفيديوهات تنتقل
 * لعمود اليمين — AgoraMeetingStage).
 *
 * المسؤولية:
 * - يجيب نسخة العرض من الخادم (PDF أو صورة؛ Word/PowerPoint محوّلة) — نفس الملف
 *   لكل الحضور، ومخزّن بالكاش طول فتح الغرفة.
 * - يعرض صفحة presentation.page (اللي يحددها العارض عند الكل).
 * - canControl (العارض أو رئيس اللجنة): أزرار السابق/التالي + أسهم الكيبورد +
 *   "إنهاء العرض". البقية يشوفون اسم العارض ورقم الصفحة، ويقدرون يخفون العرض
 *   عندهم بس (onHide) ويرجعون للفيديو.
 *
 * المدخلات: meetingId، presentation (من useMeetingRealtime)، canControl،
 * onPage(page) لتقليب الصفحة للكل، onStop لإنهاء العرض، onHide للإخفاء المحلي.
 */
export function PresentationStage({
  meetingId,
  presentation,
  canControl,
  onPage,
  onStop,
  onHide,
}: {
  meetingId: string
  presentation: LivePresentation
  canControl: boolean
  onPage: (page: number) => void
  onStop: () => void
  onHide: () => void
}) {
  const { documentId, kind, page } = presentation
  const fileQuery = useQuery(presentationPreviewQuery(meetingId, documentId))
  const [numPages, setNumPages] = useState<number | null>(kind === 'image' ? 1 : null)
  // ملاحظة: الغرفة تمرر key={documentId} ⇒ تبديل الملف يبدأ المكوّن من جديد (عدد الصفحات والخطأ يتصفّرون).
  const [renderError, setRenderError] = useState<string | null>(null)

  const total = numPages ?? 0
  const current = total > 0 ? Math.min(page, total) : page
  const canPrev = canControl && current > 1
  const canNext = canControl && total > 0 && current < total

  const goTo = useCallback(
    (target: number) => {
      if (!canControl || total === 0) return
      const next = Math.min(Math.max(target, 1), total)
      if (next !== current) onPage(next)
    },
    [canControl, total, current, onPage],
  )

  // أسهم الكيبورد للعارض (اتجاه عربي: يسار = التالي). ما تشتغل وهو يكتب بحقل.
  useEffect(() => {
    if (!canControl) return
    function onKey(e: KeyboardEvent) {
      const target = e.target as HTMLElement | null
      if (target && (target.isContentEditable || ['INPUT', 'TEXTAREA', 'SELECT'].includes(target.tagName))) return
      if (e.key === 'ArrowLeft' || e.key === 'PageDown') {
        e.preventDefault()
        goTo(current + 1)
      } else if (e.key === 'ArrowRight' || e.key === 'PageUp') {
        e.preventDefault()
        goTo(current - 1)
      }
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [canControl, current, goTo])

  const handleNumPages = useCallback((n: number) => setNumPages(n), [])
  const handleRenderError = useCallback((message: string) => setRenderError(message), [])

  const error = fileQuery.isError ? extractErrorMessage(fileQuery.error) : renderError

  return (
    <div className="relative flex h-full w-full flex-1 overflow-hidden rounded-lg bg-[#121a2c] ring-1 ring-white/10">
      <div className="absolute right-3 top-3 z-10 flex max-w-[60%] items-center gap-1.5 rounded-full bg-black/60 px-3 py-1 text-[11px] font-medium text-white">
        <FileText size={12} className="shrink-0" />
        <span className="truncate">{presentation.fileName}</span>
      </div>

      {error ? (
        <div className="m-auto flex max-w-md flex-col items-center gap-3 p-6 text-center">
          <p className="text-sm text-white/80">{error}</p>
          <div className="flex items-center gap-2">
            <button
              type="button"
              onClick={() => {
                setRenderError(null)
                void fileQuery.refetch()
              }}
              className="flex h-9 items-center gap-1.5 rounded-full bg-white/10 px-4 text-[12px] font-semibold text-white hover:bg-white/20"
            >
              <RotateCcw size={14} /> إعادة المحاولة
            </button>
            {canControl && (
              <button
                type="button"
                onClick={onStop}
                className="flex h-9 items-center gap-1.5 rounded-full bg-danger px-4 text-[12px] font-semibold text-white hover:brightness-110"
              >
                <Square size={12} className="fill-white" /> إنهاء العرض
              </button>
            )}
          </div>
        </div>
      ) : !fileQuery.data ? (
        <div className="m-auto flex flex-col items-center gap-3 text-center text-white/70">
          <Loader2 size={28} className="animate-spin" />
          <p className="text-sm">{kind === 'office' ? 'جاري تجهيز الملف للعرض...' : 'جاري تحميل الملف...'}</p>
          {kind === 'office' && <p className="text-xs text-white/40">أول عرض لملف Word أو PowerPoint قد ياخذ ثواني</p>}
        </div>
      ) : kind === 'image' ? (
        <ImageView blob={fileQuery.data} />
      ) : (
        <PdfPageView blob={fileQuery.data} page={current} onNumPages={handleNumPages} onError={handleRenderError} />
      )}

      <div className="absolute inset-x-0 bottom-3 z-10 flex justify-center px-3">
        <div className="flex items-center gap-1 rounded-full bg-black/70 px-2 py-1 text-white shadow-lg backdrop-blur">
          {canControl ? (
            <>
              <button type="button" onClick={() => goTo(current - 1)} disabled={!canPrev} className={controlButton} aria-label="الصفحة السابقة" title="الصفحة السابقة">
                <ChevronRight size={18} />
              </button>
              <span className="min-w-[88px] text-center text-[12px] font-semibold tabular-nums">
                {total > 0 ? `صفحة ${current} من ${total}` : '...'}
              </span>
              <button type="button" onClick={() => goTo(current + 1)} disabled={!canNext} className={controlButton} aria-label="الصفحة التالية" title="الصفحة التالية">
                <ChevronLeft size={18} />
              </button>
              <span className="mx-1 h-5 w-px bg-white/20" />
              <button
                type="button"
                onClick={onStop}
                className="flex h-9 items-center gap-1.5 rounded-full bg-danger px-3.5 text-[12px] font-semibold text-white transition-all hover:brightness-110 active:scale-95"
              >
                <Square size={11} className="fill-white" />
                إنهاء العرض
              </button>
            </>
          ) : (
            <>
              <span className="flex items-center gap-1.5 px-2 text-[12px] font-medium">
                <MonitorUp size={14} className="text-brand-accent" />
                يعرض {presentation.presenterName}
                {total > 0 && <span className="text-white/60 tabular-nums">· صفحة {current} من {total}</span>}
              </span>
              <span className="mx-1 h-5 w-px bg-white/20" />
              <button
                type="button"
                onClick={onHide}
                className="flex h-9 items-center gap-1.5 rounded-full px-3 text-[12px] font-semibold text-white transition-all hover:bg-white/15 active:scale-95"
                title="إخفاء العرض عندك فقط والرجوع للفيديو"
              >
                <EyeOff size={14} />
                إخفاء
              </button>
            </>
          )}
        </div>
      </div>
    </div>
  )
}
