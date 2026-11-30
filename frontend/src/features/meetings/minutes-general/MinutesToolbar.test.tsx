import { useEffect } from 'react'
import { beforeAll, describe, expect, it, vi } from 'vitest'
import { act, fireEvent, render, screen, waitFor } from '@testing-library/react'
import type { Editor } from '@tiptap/react'
import { ActiveEditorProvider } from './ActiveEditorProvider'
import { useActiveEditor } from './activeEditorContext'
import { InlineText } from './InlineText'
import { MinutesToolbar } from './MinutesToolbar'
import { RichTextEditor } from './RichTextEditor'
import type { EditorDoc } from './types'

/**
 * اختبارات شريط أدوات المحضر الثابت (MinutesToolbar):
 * - معطّل حتى يُحدَّد قسم غني، ويرجع معطّلًا عند التركيز على خانة نص عادي.
 * - أوامره تُطبَّق على المحرر النشط وتمر بنفس مسار الحفظ (onChange).
 * - تبويب الجدول سياقي، وحجم الخط ولونه والتظليل تُحفظ بصيغة الخادم، وشبكة إدراج الجدول.
 */

// jsdom بلا محرك تخطيط: ProseMirror يقيس موضع المؤشر ليمرّر الصفحة إليه بعد كل
// أمر (scrollIntoView) — نوفّر قياسات فارغة حتى لا يرمي خطأ. لا يؤثر على المنطق.
beforeAll(() => {
  const emptyRect = () => new DOMRect(0, 0, 0, 0)
  const emptyRects = () =>
    ({ length: 0, item: () => null, [Symbol.iterator]: [][Symbol.iterator] }) as unknown as DOMRectList
  for (const proto of [Range.prototype, Element.prototype, Text.prototype] as unknown as Record<string, unknown>[]) {
    proto.getClientRects ??= emptyRects
    proto.getBoundingClientRect ??= emptyRect
  }
})

const paragraph = (text: string): EditorDoc => ({
  type: 'doc',
  content: [{ type: 'paragraph', content: [{ type: 'text', text }] }],
})

const tableDoc: EditorDoc = {
  type: 'doc',
  content: [
    {
      type: 'table',
      content: [
        {
          type: 'tableRow',
          content: [
            { type: 'tableHeader', content: [{ type: 'paragraph', content: [{ type: 'text', text: 'أ' }] }] },
            { type: 'tableHeader', content: [{ type: 'paragraph', content: [{ type: 'text', text: 'ب' }] }] },
          ],
        },
        {
          type: 'tableRow',
          content: [
            { type: 'tableCell', content: [{ type: 'paragraph', content: [{ type: 'text', text: 'ج' }] }] },
            { type: 'tableCell', content: [{ type: 'paragraph', content: [{ type: 'text', text: 'د' }] }] },
          ],
        },
      ],
    },
  ],
}

/** يلتقط المحرر النشط لاختبار يحتاج وضع المؤشر بمكان محدد (مثل داخل جدول). */
let activeEditor: Editor | null = null
function ActiveEditorProbe() {
  const editor = useActiveEditor()?.editor ?? null
  useEffect(() => {
    activeEditor = editor
  }, [editor])
  return null
}

function setup({
  value = paragraph('نص الحيثيات'),
  editable = true,
  compact = false,
}: { value?: EditorDoc; editable?: boolean; compact?: boolean } = {}) {
  const onChange = vi.fn()
  const utils = render(
    <ActiveEditorProvider>
      <MinutesToolbar compact={compact} />
      <ActiveEditorProbe />
      <InlineText value="الموضوع" editable onChange={() => {}} ariaLabel="الموضوع" />
      <RichTextEditor value={value} onChange={onChange} editable={editable} ariaLabel="حيثيات" />
    </ActiveEditorProvider>,
  )
  const content = () => utils.container.querySelector('.ProseMirror') as HTMLElement
  /** يحاكي ضغط المستخدم داخل القسم الغني (تركيز المحرر). */
  const focusEditor = async () => {
    await act(async () => {
      content().focus()
      fireEvent.focus(content())
    })
  }
  /** ضغطة فأرة على زر بالشريط (الأوامر تُنفَّذ على mousedown). */
  const press = (name: string) => {
    act(() => {
      fireEvent.mouseDown(screen.getByRole('button', { name }), { button: 0 })
    })
  }
  return { ...utils, onChange, content, focusEditor, press }
}

/** تنسيقات أول نص في آخر نسخة حُفظت (onChange). */
function lastMarks(onChange: ReturnType<typeof vi.fn>) {
  const doc = onChange.mock.calls.at(-1)?.[0] as EditorDoc | undefined
  return doc?.content?.[0]?.content?.[0]?.marks ?? []
}

describe('MinutesToolbar', () => {
  it('معطّل مع نص إرشادي قبل تحديد أي فقرة', () => {
    setup()
    expect(screen.getByRole('toolbar', { name: 'أدوات تنسيق المحضر' })).toHaveAttribute('aria-disabled', 'true')
    expect(screen.getByRole('button', { name: 'عريض' })).toBeDisabled()
    expect(screen.getByText('اضغط داخل أي فقرة في المحضر لتفعيل أدوات التنسيق')).toBeInTheDocument()
  })

  it('يتفعّل عند التركيز على القسم الغني، وتعديله يمر بمسار الحفظ المعتاد (onChange)', async () => {
    const { focusEditor, press, onChange } = setup()
    await focusEditor()
    await waitFor(() => expect(screen.getByRole('button', { name: 'عريض' })).toBeEnabled())
    expect(screen.queryByText('اضغط داخل أي فقرة في المحضر لتفعيل أدوات التنسيق')).not.toBeInTheDocument()

    press('قائمة مرقمة')
    await waitFor(() =>
      expect(screen.getByRole('button', { name: 'قائمة مرقمة' })).toHaveAttribute('aria-pressed', 'true'),
    )
    expect(onChange).toHaveBeenCalled()
    const saved = onChange.mock.calls.at(-1)?.[0] as EditorDoc
    expect(saved.content?.[0]?.type).toBe('orderedList')
  })

  it('نمط الفقرة من القائمة المنسدلة يحوّل الفقرة لعنوان', async () => {
    const { focusEditor, onChange } = setup()
    await focusEditor()
    await waitFor(() => expect(screen.getByRole('button', { name: 'نمط الفقرة: نص عادي' })).toBeEnabled())
    act(() => {
      fireEvent.mouseDown(screen.getByRole('button', { name: 'نمط الفقرة: نص عادي' }), { button: 0 })
    })
    act(() => {
      fireEvent.mouseDown(screen.getByRole('option', { name: 'عنوان 2' }).querySelector('button')!, { button: 0 })
    })
    await waitFor(() => expect(screen.getByRole('button', { name: 'نمط الفقرة: عنوان 2' })).toBeInTheDocument())
    const saved = onChange.mock.calls.at(-1)?.[0] as EditorDoc
    expect(saved.content?.[0]).toMatchObject({ type: 'heading', attrs: { level: 2 } })
  })

  it('التركيز على خانة نص عادي يفك ربط الشريط (لا يُطبَّق التنسيق على قسم آخر)', async () => {
    const { focusEditor } = setup()
    await focusEditor()
    await waitFor(() => expect(screen.getByRole('button', { name: 'عريض' })).toBeEnabled())
    act(() => {
      fireEvent.focus(screen.getByRole('textbox', { name: 'الموضوع' }))
    })
    await waitFor(() => expect(screen.getByRole('button', { name: 'عريض' })).toBeDisabled())
  })

  it('القسم المقفل (للقراءة فقط) لا يفعّل الشريط', async () => {
    const { focusEditor } = setup({ editable: false })
    await focusEditor()
    expect(screen.getByRole('button', { name: 'عريض' })).toBeDisabled()
  })

  it('تبويب "جدول" سياقي: يظهر داخل الجدول فقط، وأوامره تعدّل الجدول', async () => {
    const { focusEditor, press, onChange } = setup({ value: tableDoc })
    expect(screen.queryByRole('tab', { name: 'جدول' })).not.toBeInTheDocument()
    await focusEditor()
    // المؤشر داخل أول خلية (doc > table > row > header > paragraph > نص).
    act(() => {
      activeEditor?.chain().focus().setTextSelection(4).run()
    })
    await waitFor(() => expect(screen.getByRole('tab', { name: 'جدول' })).toBeInTheDocument())
    act(() => {
      fireEvent.mouseDown(screen.getByRole('tab', { name: 'جدول' }), { button: 0 })
    })
    expect(screen.getByRole('tab', { name: 'جدول' })).toHaveAttribute('aria-selected', 'true')
    press('صف تحت')
    await waitFor(() => expect(onChange).toHaveBeenCalled())
    const saved = onChange.mock.calls.at(-1)?.[0] as EditorDoc
    expect(saved.content?.[0]?.content).toHaveLength(3)
  })

  it('حجم الخط: من القائمة ومن الكتابة المباشرة (يُحفظ بالنقاط)', async () => {
    const { focusEditor, onChange } = setup()
    await focusEditor()
    act(() => {
      activeEditor?.chain().focus().selectAll().run()
    })
    await waitFor(() => expect(screen.getByRole('button', { name: 'قائمة أحجام الخط' })).toBeEnabled())
    act(() => {
      fireEvent.mouseDown(screen.getByRole('button', { name: 'قائمة أحجام الخط' }), { button: 0 })
    })
    act(() => {
      fireEvent.mouseDown(screen.getByRole('option', { name: '18' }).querySelector('button')!, { button: 0 })
    })
    await waitFor(() => expect(screen.getByRole('textbox', { name: 'حجم الخط' })).toHaveValue('18'))
    expect(lastMarks(onChange)).toContainEqual({
      type: 'textStyle',
      attrs: expect.objectContaining({ fontSize: '18pt' }),
    })

    const input = screen.getByRole('textbox', { name: 'حجم الخط' })
    act(() => {
      fireEvent.change(input, { target: { value: '20' } })
      fireEvent.keyDown(input, { key: 'Enter' })
    })
    await waitFor(() =>
      expect(lastMarks(onChange)).toContainEqual({
        type: 'textStyle',
        attrs: expect.objectContaining({ fontSize: '20pt' }),
      }),
    )
  })

  it('لون الخط من اللوحة، والتظليل بآخر لون (الأصفر افتراضيًا)', async () => {
    const { focusEditor, press, onChange } = setup()
    await focusEditor()
    act(() => {
      activeEditor?.chain().focus().selectAll().run()
    })
    await waitFor(() => expect(screen.getByRole('button', { name: 'لون الخط: اختيار لون' })).toBeEnabled())
    press('لون الخط: اختيار لون')
    press('لون #c00000')
    await waitFor(() =>
      expect(lastMarks(onChange)).toContainEqual({
        type: 'textStyle',
        attrs: expect.objectContaining({ color: '#c00000' }),
      }),
    )
    // اللون صار ضمن "المستخدمة مؤخرًا" وزر لون الخط الرئيسي يطبّقه مباشرة.
    press('لون الخط: اختيار لون')
    expect(screen.getByText('المستخدمة مؤخرًا')).toBeInTheDocument()

    press('لون تمييز النص')
    await waitFor(() => expect(lastMarks(onChange)).toContainEqual({ type: 'highlight', attrs: { color: '#ffff00' } }))
  })

  it('تبويب "إدراج": جدول بالحجم المختار من الشبكة', async () => {
    const { focusEditor, press, onChange } = setup()
    await focusEditor()
    act(() => {
      fireEvent.mouseDown(screen.getByRole('tab', { name: 'إدراج' }), { button: 0 })
    })
    await waitFor(() => expect(screen.getByRole('button', { name: 'إدراج جدول' })).toBeEnabled())
    press('إدراج جدول')
    press('جدول 3 أعمدة × 2 صفوف')
    await waitFor(() => expect(onChange).toHaveBeenCalled())
    const saved = onChange.mock.calls.at(-1)?.[0] as EditorDoc
    const table = saved.content?.find((n) => n.type === 'table')
    expect(table?.content).toHaveLength(2)
    expect(table?.content?.[0]?.content).toHaveLength(3)
  })

  it('الوضع المضغوط: نفس الأدوات بلا عناوين المجموعات ولا سطر الحالة', () => {
    setup({ compact: true })
    expect(screen.getByRole('group', { name: 'الخط' })).toBeInTheDocument()
    expect(screen.queryByText('الخط')).not.toBeInTheDocument()
    expect(screen.queryByText('اضغط داخل أي فقرة في المحضر لتفعيل أدوات التنسيق')).not.toBeInTheDocument()
  })
})
