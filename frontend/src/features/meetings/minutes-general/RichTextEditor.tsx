import { useEffect, useLayoutEffect, useRef, useState } from 'react'
import { EditorContent, useEditor } from '@tiptap/react'
import StarterKit from '@tiptap/starter-kit'
import { Table, TableCell, TableHeader, TableRow } from '@tiptap/extension-table'
import TextAlign from '@tiptap/extension-text-align'
import { Color, FontSize, TextStyle } from '@tiptap/extension-text-style'
import Highlight from '@tiptap/extension-highlight'
import { Placeholder } from '@tiptap/extensions'
import { cn } from '@/lib/utils'
import { useActiveEditor } from './activeEditorContext'
import type { EditorDoc } from './types'

/**
 * الهدف:
 * محرر نصوص غني "مثل الوورد" لأقسام القالب العام (الحيثيات، القرار، المناقشة،
 * الفقرتان اليدويتان) — مبني على TipTap (MIT، بموافقة صاحب المشروع 2026-11-15).
 *
 * المسموح فقط (يطابق القائمة البيضاء بالخادم — minutes_general/editor_content.py):
 * فقرات، عناوين 1–3، قوائم مرقمة ونقطية، جداول (إضافة/حذف صفوف وأعمدة، دمج
 * وتقسيم خلايا، صف عناوين)، عريض/مائل/تسطير، ومحاذاة، وحجم الخط ولونه
 * والتظليل (2026-11-30 — الخادم يطبّع قيمها ويُسقط غير الصالح). أي عنصر آخر
 * (روابط، اقتباس، كود...) معطّل حتى لا يدخل بالنسخ واللصق فيرفضه الخادم.
 *
 * المدخلات:
 * - value: مستند المحرر (JSON) أو null للفارغ.
 * - onChange: يُستدعى مع المستند الجديد (أو null لو صار فارغًا) عند كل تعديل.
 * - placeholder: نص إرشادي رمادي يختفي عند الكتابة.
 * - editable: false ⇒ عرض فقط (نفس الشكل).
 * - onFocus: لإعلان "أحرر هذا القسم الآن" للبقية.
 *
 * شريط الأدوات: لا يوجد شريط داخل المحرر. عند التركيز يسجّل المحرر نفسه كـ"المحرر
 * النشط" (activeEditorContext)، والشريط الثابت أعلى المحضر (MinutesToolbar) يطبّق
 * أوامره عليه — مثل الوورد. بدون مزوّد (وضع العرض/الاختبارات) يعمل بلا شريط.
 *
 * التزامن: لو تغيّرت value من الخارج (تحديث لحظي من عضو آخر) والمحرر غير
 * مُركَّز، يُستبدل المحتوى بدون إطلاق onChange. أثناء الكتابة نتجاهلها حتى لا
 * يضيع ما يكتبه المستخدم.
 */

const EXTENSIONS = [
  StarterKit.configure({
    blockquote: false,
    codeBlock: false,
    code: false,
    horizontalRule: false,
    link: false,
    strike: false,
    heading: { levels: [1, 2, 3] },
  }),
  TextAlign.configure({ types: ['heading', 'paragraph'], alignments: ['right', 'center', 'left', 'justify'] }),
  Table.configure({ resizable: false, HTMLAttributes: { class: 'minutes-rich-table' } }),
  TableRow,
  TableHeader,
  TableCell,
  // حجم الخط ولونه (textStyle) والتظليل بأي لون (highlight) — شريط المحضر.
  TextStyle,
  Color,
  FontSize,
  Highlight.configure({ multicolor: true }),
]

interface RichTextEditorProps {
  value: EditorDoc | null
  onChange?: (doc: EditorDoc | null) => void
  placeholder?: string
  editable?: boolean
  onFocus?: () => void
  className?: string
  ariaLabel?: string
}

/** مقارنة مستندين (JSON) — للتزامن من الخارج فقط. */
function sameDoc(a: EditorDoc | null, b: EditorDoc | null): boolean {
  return JSON.stringify(a ?? null) === JSON.stringify(b ?? null)
}

export function RichTextEditor({
  value,
  onChange,
  placeholder,
  editable = true,
  onFocus,
  className,
  ariaLabel,
}: RichTextEditorProps) {
  // آخر نسخة من الدوال للمحرر (يُنشأ مرة واحدة) — تُحدَّث بعد كل رسم لا أثناءه.
  const onChangeRef = useRef(onChange)
  const onFocusRef = useRef(onFocus)
  useLayoutEffect(() => {
    onChangeRef.current = onChange
    onFocusRef.current = onFocus
  })
  const [focused, setFocused] = useState(false)
  const active = useActiveEditor()
  // نفس فكرة onChangeRef: المحرر يُنشأ مرة واحدة فيحتاج آخر نسخة من السياق.
  const activeRef = useRef(active)
  useLayoutEffect(() => {
    activeRef.current = active
  })

  const editor = useEditor({
    extensions: [...EXTENSIONS, Placeholder.configure({ placeholder: placeholder ?? '' })],
    content: value ?? '',
    editable,
    editorProps: {
      attributes: {
        dir: 'rtl',
        class: 'minutes-rich-content',
        ...(ariaLabel ? { 'aria-label': ariaLabel } : {}),
      },
    },
    onUpdate: ({ editor: current }) => {
      // تعديلات المستخدم فقط (والمحرر مُركَّز): المكتبة تعدّل المستند تلقائيًا عند
      // التحميل (مثل تصحيح بنية الجداول) — بدون هذا الشرط كانت تُطلق حفظًا لم
      // يطلبه أحد بمجرد فتح المحضر، فيتعارض مع نسخ الخادم (409).
      if (!current.isFocused) return
      onChangeRef.current?.(current.isEmpty ? null : current.getJSON())
    },
    onFocus: ({ editor: current }) => {
      setFocused(true)
      activeRef.current?.activate(current)
      onFocusRef.current?.()
    },
    onBlur: () => setFocused(false),
  })

  useEffect(() => {
    if (!editor || editor.isDestroyed) return
    editor.setEditable(editable)
  }, [editor, editable])

  // عند إزالة المحرر من الصفحة (حذف قسم مثلًا) لا يبقى الشريط مربوطًا بمحرر ميت.
  useEffect(() => {
    if (!editor) return
    return () => activeRef.current?.release(editor)
  }, [editor])

  useEffect(() => {
    if (!editor || editor.isDestroyed || editor.isFocused) return
    const current = editor.isEmpty ? null : editor.getJSON()
    if (!sameDoc(current, value)) editor.commands.setContent(value ?? '', { emitUpdate: false })
  }, [editor, value])

  if (!editor) return null
  return (
    <div className={cn('minutes-rich', editable && 'minutes-rich-editable', focused && 'is-focused', className)}>
      <EditorContent editor={editor} />
    </div>
  )
}
