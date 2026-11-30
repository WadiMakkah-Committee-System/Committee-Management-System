import { useEffect, useRef, useState, type ReactNode } from 'react'
import { useEditorState, type Editor } from '@tiptap/react'
import {
  AlignCenter,
  AlignLeft,
  AlignRight,
  BetweenHorizontalStart,
  BetweenVerticalStart,
  Bold,
  Check,
  ChevronDown,
  Columns3,
  Ellipsis,
  Italic,
  List,
  ListOrdered,
  PanelTop,
  Redo2,
  RemoveFormatting,
  Rows3,
  Table as TableIcon,
  TableCellsMerge,
  TableCellsSplit,
  TextAlignJustify,
  Trash2,
  Underline,
  Undo2,
} from 'lucide-react'
import { cn } from '@/lib/utils'
import { useActiveEditor } from './activeEditorContext'

/**
 * الهدف:
 * شريط أدوات ثابت أعلى محضر "القالب العام" مثل شريط الوورد — بدل الأشرطة الصغيرة
 * التي كانت تظهر داخل كل قسم عند التركيز فقط، فكانت الأدوات شبه مخفية.
 *
 * المسؤولية:
 * يعرض أدوات التنسيق مجمّعة (تراجع/إعادة، نمط الفقرة، الخط، القوائم، المحاذاة،
 * الجدول، مسح التنسيق) ويطبّقها على المحرر الغني النشط (activeEditorContext).
 * أدوات الجدول تظهر بصف سياقي مستقل فقط حين يكون المؤشر داخل جدول.
 *
 * المدخلات:
 * - compact: لوحة المحضر الضيقة داخل غرفة الاجتماع — القوائم والمحاذاة ومسح
 *   التنسيق وإدراج الجدول تنتقل تحت زر "المزيد" ويختفي النص الإرشادي.
 * - className: أصناف إضافية (مثل موضع الالتصاق sticky).
 *
 * قواعد العمل:
 * - الأدوات المتاحة فقط هي المسموحة بالقائمة البيضاء بالخادم
 *   (backend/app/services/minutes_general/editor_content.py): فقرات، عناوين 1–3،
 *   قوائم، جداول، عريض/مائل/تسطير، محاذاة (يمين/وسط/يسار/ضبط). لا يُضاف هنا
 *   أي تنسيق آخر (حجم خط، ألوان...) بدون تعديل القائمة البيضاء أولًا.
 * - الشريط معطّل بالكامل لو لا يوجد قسم غني محدد، أو القسم مقفل للقراءة فقط
 *   (عضو آخر يحرره الآن). إخفاء/تعطيل الأزرار ليس حماية — الحماية بالخادم.
 *
 * التأثيرات الجانبية: يعدّل مستند المحرر النشط فقط؛ الحفظ يتم عبر onChange
 * المعتاد للمحرر (لا يستدعي أي API بنفسه).
 *
 * ملاحظة تقنية: كل الأزرار تنفَّذ عند mousedown مع preventDefault حتى لا يفقد
 * المحرر تركيزه وموضع المؤشر قبل تنفيذ الأمر.
 */

interface MinutesToolbarProps {
  compact?: boolean
  className?: string
}

/** أنماط الفقرة المتاحة في القائمة المنسدلة (تطابق مستويات العناوين المسموحة). */
const BLOCK_STYLES = [
  { key: 'paragraph', label: 'نص عادي', level: null },
  { key: 'h1', label: 'عنوان 1', level: 1 },
  { key: 'h2', label: 'عنوان 2', level: 2 },
  { key: 'h3', label: 'عنوان 3', level: 3 },
] as const

type BlockKey = (typeof BLOCK_STYLES)[number]['key']
type Align = 'right' | 'center' | 'left' | 'justify'

/**
 * الهدف: قراءة حالة المحرر النشط التي يحتاجها الشريط (الأزرار المفعّلة وما يمكن تنفيذه).
 *
 * المدخلات: editor — المحرر النشط أو null.
 * المخرجات: الحالة، أو null لو لا يوجد محرر.
 * ملاحظة: useEditorState يعيد الرسم فقط عند تغيّر القيم المختارة (أداء).
 */
function useToolbarState(editor: Editor | null) {
  return useEditorState({
    editor,
    selector: ({ editor: e }) => {
      if (!e) return null
      const level = ([1, 2, 3] as const).find((l) => e.isActive('heading', { level: l }))
      const align: Align | null =
        (['right', 'center', 'left', 'justify'] as const).find((a) => e.isActive({ textAlign: a })) ?? null
      return {
        editable: e.isEditable,
        canUndo: e.can().undo(),
        canRedo: e.can().redo(),
        block: (level ? `h${level}` : 'paragraph') as BlockKey,
        bold: e.isActive('bold'),
        italic: e.isActive('italic'),
        underline: e.isActive('underline'),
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

export function MinutesToolbar(props: MinutesToolbarProps) {
  const editor = useActiveEditor()?.editor ?? null
  // إعادة تركيب جسم الشريط عند تبدّل المحرر النشط: useEditorState لا يعيد الحساب
  // عند تغيّر المحرر نفسه إلا مع أول تعديل لاحق، فبدون هذا كان الشريط يبقى معطّلًا
  // بعد أول نقرة داخل القسم حتى يكتب المستخدم شيئًا.
  return <ToolbarBody key={editorKey(editor)} editor={editor} {...props} />
}

/** معرّف ثابت لكل محرر (لمفتاح إعادة التركيب) — WeakMap حتى لا يمنع تحرير الذاكرة. */
const editorIds = new WeakMap<Editor, number>()
let nextEditorId = 1
function editorKey(editor: Editor | null): string {
  if (!editor) return 'none'
  let id = editorIds.get(editor)
  if (!id) {
    id = nextEditorId++
    editorIds.set(editor, id)
  }
  return `editor-${id}`
}

/** جسم الشريط لمحرر نشط واحد (أو بلا محرر = معطّل). */
function ToolbarBody({ editor, compact, className }: MinutesToolbarProps & { editor: Editor | null }) {
  const state = useToolbarState(editor)
  const [moreOpen, setMoreOpen] = useState(false)

  // isEditable يُقرأ مباشرة أيضًا: قفل القسم (عضو آخر يحرره) لا يُطلق transaction دائمًا.
  const enabled = !!state?.editable && !!editor?.isEditable
  /** سلسلة أوامر تبدأ بإعادة التركيز لموضع المؤشر في المحرر النشط. */
  const run = (command: (chain: ReturnType<Editor['chain']>) => ReturnType<Editor['chain']>) => {
    if (!editor || !enabled) return
    command(editor.chain().focus()).run()
  }
  // بلا محرر: كل الأزرار تظهر بلا حالة "مفعّل" (الكل رمادي).
  const s = enabled ? state : null

  const listTools = (
    <ToolGroup>
      <ToolButton
        label="قائمة مرقمة"
        active={s?.ordered}
        disabled={!enabled}
        onRun={() => run((c) => c.toggleOrderedList())}
      >
        <ListOrdered size={16} />
      </ToolButton>
      <ToolButton
        label="قائمة نقطية"
        active={s?.bullet}
        disabled={!enabled}
        onRun={() => run((c) => c.toggleBulletList())}
      >
        <List size={16} />
      </ToolButton>
    </ToolGroup>
  )

  const alignTools = (
    <ToolGroup>
      <ToolButton
        label="محاذاة لليمين"
        active={s?.align === 'right' || (!!s && !s.align)}
        disabled={!enabled}
        onRun={() => run((c) => c.setTextAlign('right'))}
      >
        <AlignRight size={16} />
      </ToolButton>
      <ToolButton
        label="توسيط"
        active={s?.align === 'center'}
        disabled={!enabled}
        onRun={() => run((c) => c.setTextAlign('center'))}
      >
        <AlignCenter size={16} />
      </ToolButton>
      <ToolButton
        label="محاذاة لليسار"
        active={s?.align === 'left'}
        disabled={!enabled}
        onRun={() => run((c) => c.setTextAlign('left'))}
      >
        <AlignLeft size={16} />
      </ToolButton>
      <ToolButton
        label="ضبط (محاذاة من الطرفين)"
        active={s?.align === 'justify'}
        disabled={!enabled}
        onRun={() => run((c) => c.setTextAlign('justify'))}
      >
        <TextAlignJustify size={16} />
      </ToolButton>
    </ToolGroup>
  )

  const insertTools = (
    <ToolGroup>
      <ToolButton
        label="إدراج جدول"
        disabled={!enabled || !!s?.inTable}
        onRun={() => run((c) => c.insertTable({ rows: 3, cols: 3, withHeaderRow: true }))}
      >
        <TableIcon size={16} />
      </ToolButton>
      <ToolButton
        label="مسح التنسيق"
        disabled={!enabled}
        onRun={() => run((c) => c.unsetAllMarks().clearNodes().unsetTextAlign())}
      >
        <RemoveFormatting size={16} />
      </ToolButton>
    </ToolGroup>
  )

  return (
    <div
      role="toolbar"
      aria-label="أدوات تنسيق المحضر"
      aria-disabled={!enabled}
      className={cn(
        'minutes-toolbar z-10 rounded-md border border-border-default bg-bg-surface/95 shadow-sm backdrop-blur-md',
        className,
      )}
    >
      <div className={cn('flex flex-wrap items-center gap-y-1', compact ? 'px-1.5 py-1' : 'px-2 py-1.5')}>
        <ToolGroup>
          <ToolButton
            label="تراجع"
            shortcut="Ctrl+Z"
            disabled={!enabled || !s?.canUndo}
            onRun={() => run((c) => c.undo())}
          >
            <Undo2 size={16} />
          </ToolButton>
          <ToolButton
            label="إعادة"
            shortcut="Ctrl+Y"
            disabled={!enabled || !s?.canRedo}
            onRun={() => run((c) => c.redo())}
          >
            <Redo2 size={16} />
          </ToolButton>
        </ToolGroup>
        <Separator />
        <BlockStyleMenu
          value={s?.block ?? 'paragraph'}
          disabled={!enabled}
          compact={compact}
          onSelect={(key) => {
            const style = BLOCK_STYLES.find((b) => b.key === key)
            if (!style) return
            run((c) => (style.level ? c.setHeading({ level: style.level }) : c.setParagraph()))
          }}
        />
        <Separator />
        <ToolGroup>
          <ToolButton
            label="عريض"
            shortcut="Ctrl+B"
            active={s?.bold}
            disabled={!enabled}
            onRun={() => run((c) => c.toggleBold())}
          >
            <Bold size={16} />
          </ToolButton>
          <ToolButton
            label="مائل"
            shortcut="Ctrl+I"
            active={s?.italic}
            disabled={!enabled}
            onRun={() => run((c) => c.toggleItalic())}
          >
            <Italic size={16} />
          </ToolButton>
          <ToolButton
            label="تسطير"
            shortcut="Ctrl+U"
            active={s?.underline}
            disabled={!enabled}
            onRun={() => run((c) => c.toggleUnderline())}
          >
            <Underline size={16} />
          </ToolButton>
        </ToolGroup>
        {compact ? (
          <>
            <Separator />
            <ToolButton label="المزيد" active={moreOpen} expanded={moreOpen} onRun={() => setMoreOpen((v) => !v)}>
              <Ellipsis size={16} />
            </ToolButton>
          </>
        ) : (
          <>
            <Separator />
            {listTools}
            <Separator />
            {alignTools}
            <Separator />
            {insertTools}
            {!enabled && (
              <p className="ms-auto ps-3 text-xs text-text-muted" aria-live="polite">
                اضغط داخل أي فقرة في المحضر لتفعيل أدوات التنسيق
              </p>
            )}
          </>
        )}
      </div>

      {compact && moreOpen && (
        <div className="flex flex-wrap items-center gap-y-1 border-t border-border-default px-1.5 py-1">
          {listTools}
          <Separator />
          {alignTools}
          <Separator />
          {insertTools}
        </div>
      )}

      {enabled && s?.inTable && (
        <div
          className={cn(
            'flex flex-wrap items-center gap-y-1 border-t border-border-default bg-brand-primary/[0.04]',
            compact ? 'px-1.5 py-1' : 'px-2 py-1.5',
          )}
          role="group"
          aria-label="أدوات الجدول"
        >
          {!compact && <span className="pe-2 text-xs font-medium text-brand-primary">أدوات الجدول</span>}
          <ToolGroup>
            <ToolButton label="إضافة صف" onRun={() => run((c) => c.addRowAfter())}>
              <BetweenHorizontalStart size={16} />
            </ToolButton>
            <ToolButton label="إضافة عمود" onRun={() => run((c) => c.addColumnAfter())}>
              <BetweenVerticalStart size={16} />
            </ToolButton>
            <ToolButton label="حذف الصف" onRun={() => run((c) => c.deleteRow())}>
              <Rows3 size={16} />
            </ToolButton>
            <ToolButton label="حذف العمود" onRun={() => run((c) => c.deleteColumn())}>
              <Columns3 size={16} />
            </ToolButton>
          </ToolGroup>
          <Separator />
          <ToolGroup>
            <ToolButton label="دمج الخلايا" disabled={!s.canMerge} onRun={() => run((c) => c.mergeCells())}>
              <TableCellsMerge size={16} />
            </ToolButton>
            <ToolButton label="تقسيم الخلية" disabled={!s.canSplit} onRun={() => run((c) => c.splitCell())}>
              <TableCellsSplit size={16} />
            </ToolButton>
            <ToolButton label="صف العناوين" onRun={() => run((c) => c.toggleHeaderRow())}>
              <PanelTop size={16} />
            </ToolButton>
          </ToolGroup>
          <Separator />
          <ToolButton label="حذف الجدول" tone="danger" onRun={() => run((c) => c.deleteTable())}>
            <Trash2 size={16} />
          </ToolButton>
        </div>
      )}
    </div>
  )
}

/** مجموعة أزرار متجاورة (مثل مجموعات شريط الوورد). */
function ToolGroup({ children }: { children: ReactNode }) {
  return <div className="flex items-center gap-0.5">{children}</div>
}

/** فاصل رأسي بين المجموعات. */
function Separator() {
  return <span className="mx-1.5 h-5 w-px shrink-0 bg-border-default" aria-hidden />
}

/**
 * الهدف: زر أداة واحد بالشريط.
 *
 * المدخلات:
 * - label: الاسم (يظهر كتلميح ولقارئ الشاشة)، shortcut: اختصار لوحة المفاتيح إن وجد.
 * - active: الحالة مفعّلة الآن (مثل النص عريض) — تُعلن عبر aria-pressed.
 * - disabled: معطّل. tone: "danger" للأوامر الحذفية.
 * - expanded: لزر يفتح/يغلق قائمة (aria-expanded).
 * - onRun: الأمر (يُنفَّذ عند mousedown حتى لا يفقد المحرر التركيز، وعند Enter/Space
 *   من لوحة المفاتيح عبر click العادي).
 */
function ToolButton({
  label,
  shortcut,
  active,
  disabled,
  tone,
  expanded,
  onRun,
  children,
}: {
  label: string
  shortcut?: string
  active?: boolean
  disabled?: boolean
  tone?: 'danger'
  expanded?: boolean
  onRun: () => void
  children: ReactNode
}) {
  const title = shortcut ? `${label} (${shortcut})` : label
  return (
    <button
      type="button"
      title={title}
      aria-label={label}
      aria-pressed={expanded === undefined && active !== undefined ? !!active : undefined}
      aria-expanded={expanded}
      disabled={disabled}
      onMouseDown={(e) => {
        // الفأرة: ننفّذ هنا ونمنع انتقال التركيز (فيبقى المؤشر بمكانه بالمحرر).
        e.preventDefault()
        if (!disabled && e.button === 0) onRun()
      }}
      onClick={(e) => {
        // لوحة المفاتيح فقط (detail = 0): Enter/Space على الزر.
        if (e.detail === 0 && !disabled) onRun()
      }}
      className={cn(
        'flex h-8 w-8 items-center justify-center rounded-sm text-text-secondary transition-colors',
        'hover:bg-bg-elevated hover:text-text-primary',
        'focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-brand-primary/40',
        'disabled:pointer-events-none disabled:opacity-35',
        active && 'bg-brand-primary/12 text-brand-primary hover:bg-brand-primary/16 hover:text-brand-primary',
        tone === 'danger' && 'hover:bg-danger-bg hover:text-danger',
      )}
    >
      {children}
    </button>
  )
}

/**
 * الهدف: قائمة منسدلة لنمط الفقرة (نص عادي / عنوان 1–3) مثل "الأنماط" بالوورد.
 *
 * المدخلات:
 * - value: النمط الحالي عند المؤشر. disabled: معطّلة. compact: عرض أضيق.
 * - onSelect: يُستدعى بالنمط المختار.
 *
 * ملاحظة: القائمة مبنية بأزرار (لا <select>) لأن select الأصلي يسحب التركيز من
 * المحرر فيضيع موضع المؤشر. تُغلق بالنقر خارجها أو بـ Escape.
 */
function BlockStyleMenu({
  value,
  disabled,
  compact,
  onSelect,
}: {
  value: BlockKey
  disabled: boolean
  compact?: boolean
  onSelect: (key: BlockKey) => void
}) {
  const [open, setOpen] = useState(false)
  const rootRef = useRef<HTMLDivElement>(null)
  const current = BLOCK_STYLES.find((b) => b.key === value) ?? BLOCK_STYLES[0]
  // لو تعطّل الشريط والقائمة مفتوحة (مثلًا قُفل القسم) تُعامل كمغلقة.
  const isOpen = open && !disabled

  useEffect(() => {
    if (!isOpen) return
    const onDown = (e: MouseEvent) => {
      if (!rootRef.current?.contains(e.target as Node)) setOpen(false)
    }
    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape') setOpen(false)
    }
    document.addEventListener('mousedown', onDown)
    document.addEventListener('keydown', onKey)
    return () => {
      document.removeEventListener('mousedown', onDown)
      document.removeEventListener('keydown', onKey)
    }
  }, [isOpen])

  const choose = (key: BlockKey) => {
    onSelect(key)
    setOpen(false)
  }

  return (
    <div ref={rootRef} className="relative">
      <button
        type="button"
        title="نمط الفقرة"
        aria-label={`نمط الفقرة: ${current.label}`}
        aria-haspopup="listbox"
        aria-expanded={isOpen}
        disabled={disabled}
        onMouseDown={(e) => {
          e.preventDefault()
          if (!disabled && e.button === 0) setOpen((v) => !v)
        }}
        onClick={(e) => {
          if (e.detail === 0 && !disabled) setOpen((v) => !v)
        }}
        className={cn(
          'flex h-8 items-center justify-between gap-2 rounded-sm border border-border-default bg-bg-surface px-2.5 text-[13px] text-text-primary transition-colors',
          'hover:border-brand-primary/50 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-brand-primary/40',
          'disabled:pointer-events-none disabled:opacity-35',
          compact ? 'w-24' : 'w-32',
        )}
      >
        <span className="truncate">{current.label}</span>
        <ChevronDown
          size={14}
          className={cn('shrink-0 text-text-muted transition-transform', isOpen && 'rotate-180')}
        />
      </button>
      {isOpen && (
        <ul
          role="listbox"
          aria-label="نمط الفقرة"
          className="absolute right-0 top-full z-20 mt-1 w-44 overflow-hidden rounded-md border border-border-default bg-bg-surface py-1 shadow-lg"
        >
          {BLOCK_STYLES.map((style) => {
            const selected = style.key === value
            return (
              <li key={style.key} role="option" aria-selected={selected}>
                <button
                  type="button"
                  onMouseDown={(e) => {
                    e.preventDefault()
                    if (e.button === 0) choose(style.key)
                  }}
                  onClick={(e) => {
                    if (e.detail === 0) choose(style.key)
                  }}
                  className={cn(
                    'flex w-full items-center justify-between gap-2 px-3 py-1.5 text-right text-text-primary transition-colors hover:bg-bg-elevated',
                    selected && 'text-brand-primary',
                  )}
                >
                  <span
                    className={cn(
                      style.level === 1 && 'text-base font-bold',
                      style.level === 2 && 'text-[15px] font-bold',
                      style.level === 3 && 'text-sm font-bold',
                      !style.level && 'text-sm',
                    )}
                  >
                    {style.label}
                  </span>
                  {selected && <Check size={14} className="shrink-0" />}
                </button>
              </li>
            )
          })}
        </ul>
      )}
    </div>
  )
}
