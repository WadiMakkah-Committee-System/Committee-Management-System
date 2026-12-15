/**
 * الهدف:
 * تحميل مكتبة pdf.js عند الحاجة فقط، من مكان واحد يستخدمه كل من يعرض PDF
 * (العرض للحضور داخل غرفة الاجتماع، وعارض الملفات العام FilePreviewModal).
 *
 * المسؤولية:
 * - تحميل المكتبة كسولًا (حجمها كبير، فما تدخل بحزمة الصفحة الأساسية).
 * - ضبط الـworker (ملف منفصل يبنيه Vite ويعطينا رابطه).
 *
 * المخرجات: وعد بوحدة pdfjs-dist جاهزة للاستخدام.
 *
 * الأخطاء المحتملة: فشل تحميل الملفات (انقطاع الإنترنت). عندها نصفّر الوعد
 * المحفوظ عشان "إعادة المحاولة" تحاول من جديد بدل ما ترجع نفس الخطأ.
 *
 * ملاحظة: نُقل كما هو من PresentationStage.tsx (2026-12-13) عند إضافة عارض
 * الملفات العام، بدون تغيير بالسلوك.
 */
export type PdfJs = typeof import('pdfjs-dist')

let pdfjsPromise: Promise<PdfJs> | null = null

export function loadPdfJs(): Promise<PdfJs> {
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
