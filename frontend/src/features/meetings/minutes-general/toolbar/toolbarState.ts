import { useEditorState, type Editor } from '@tiptap/react'

/**
 * الهدف:
 * الثوابت والحالة المشتركة لشريط أدوات المحضر (الريبون).
 *
 * قواعد العمل:
 * - أحجام الخط بالنقاط وضمن نطاق القائمة البيضاء بالخادم
 *   (editor_content.FONT_SIZE_MIN_PT..FONT_SIZE_MAX_PT = 6..72) — الخادم يُسقط ما خرج عنه.
 * - الألوان بأي قيمة ‎#rrggbb (قرار صاحبة المشروع 2026-11-30: كل الألوان، لا ألوان
 *   الهوية فقط) — الخادم يطبّعها ويرفض أي صيغة أخرى.
 */

/** أحجام الخط المعروضة بالقائمة (مثل الوورد). */
export const FONT_SIZES = [8, 9, 10, 11, 12, 14, 16, 18, 20, 24, 28, 36, 48, 72] as const
export const FONT_SIZE_MIN = 6
export const FONT_SIZE_MAX = 72
/** الحجم الأساسي لنص المحضر بالـPDF (backend pdf.BODY_SIZE) — مرجع التكبير/التصغير بلا حجم محدد. */
export const BASE_FONT_SIZE = 13

/** أنماط الفقرة (تطابق مستويات العناوين المسموحة بالخادم 1–3). */
export const BLOCK_STYLES = [
  { key: 'paragraph', label: 'نص عادي', level: null },
  { key: 'h1', label: 'عنوان 1', level: 1 },
  { key: 'h2', label: 'عنوان 2', level: 2 },
  { key: 'h3', label: 'عنوان 3', level: 3 },
] as const

export type BlockKey = (typeof BLOCK_STYLES)[number]['key']
export type Align = 'right' | 'center' | 'left' | 'justify'
export type RibbonTab = 'home' | 'insert' | 'table'

/** تحويل حجم مخزّن ("14pt") لرقم، أو null لو بلا حجم/صيغة أخرى. */
export function parsePt(value: unknown): number | null {
  if (typeof value !== 'string' || !value.endsWith('pt')) return null
  const n = Number(value.slice(0, -2))
  return Number.isFinite(n) ? n : null
}

/** حجم بعد/قبل الحالي بقائمة FONT_SIZES (لزري التكبير والتصغير). */
export function stepFontSize(current: number | null, direction: 1 | -1): number {
  const base = current ?? BASE_FONT_SIZE
  if (direction === 1) return FONT_SIZES.find((s) => s > base) ?? FONT_SIZE_MAX
  return [...FONT_SIZES].reverse().find((s) => s < base) ?? FONT_SIZE_MIN
}

/**
 * الهدف: قراءة حالة المحرر النشط التي يعرضها الريبون (المفعّل، الممكن، القيم الحالية).
 *
 * المدخلات: editor — المحرر النشط أو null.
 * المخرجات: الحالة، أو null لو لا يوجد محرر.
 * ملاحظة: useEditorState يعيد الرسم فقط عند تغيّر القيم المختارة (أداء).
 */
export function useToolbarState(editor: Editor | null) {
  return useEditorState({
    editor,
    selector: ({ editor: e }) => {
      if (!e) return null
      const level = ([1, 2, 3] as const).find((l) => e.isActive('heading', { level: l }))
      const align: Align | null =
        (['right', 'center', 'left', 'justify'] as const).find((a) => e.isActive({ textAlign: a })) ?? null
      const textStyle = e.getAttributes('textStyle')
      const highlight = e.getAttributes('highlight')
      return {
        editable: e.isEditable,
        canUndo: e.can().undo(),
        canRedo: e.can().redo(),
        block: (level ? `h${level}` : 'paragraph') as BlockKey,
        bold: e.isActive('bold'),
        italic: e.isActive('italic'),
        underline: e.isActive('underline'),
        fontSize: parsePt(textStyle.fontSize),
        color: typeof textStyle.color === 'string' ? textStyle.color : null,
        highlighted: e.isActive('highlight'),
        highlightColor: typeof highlight.color === 'string' ? highlight.color : null,
        bullet: e.isActive('bulletList'),
        ordered: e.isActive('orderedList'),
        align,
        inTable: e.isActive('table'),
        canMerge: e.can().mergeCells(),
        canSplit: e.can().splitCell(),
      }
    },
  })
}

export type ToolbarState = NonNullable<ReturnType<typeof useToolbarState>>
