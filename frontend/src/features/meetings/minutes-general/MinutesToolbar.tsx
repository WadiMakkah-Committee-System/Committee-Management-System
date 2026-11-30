import { useState, type ReactNode } from 'react'
import type { Editor } from '@tiptap/react'
import {
  AArrowDown,
  AArrowUp,
  AlignCenter,
  AlignLeft,
  AlignRight,
  Baseline,
  BetweenHorizontalEnd,
  BetweenHorizontalStart,
  BetweenVerticalEnd,
  BetweenVerticalStart,
  Bold,
  Columns3,
  CornerDownLeft,
  Highlighter,
  Italic,
  List,
  ListOrdered,
  PanelTop,
  PenLine,
  Redo2,
  RemoveFormatting,
  Rows3,
  TableCellsMerge,
  TableCellsSplit,
  TextAlignJustify,
  Trash2,
  Underline,
  Undo2,
} from 'lucide-react'
import { cn } from '@/lib/utils'
import { useActiveEditor } from './activeEditorContext'
import { BlockStyleMenu } from './toolbar/BlockStyleMenu'
import { ColorSplitButton } from './toolbar/ColorSplitButton'
import { DEFAULT_HIGHLIGHT_COLOR, DEFAULT_TEXT_COLOR, pushRecent } from './toolbar/colorPalettes'
import { FontSizeControl } from './toolbar/FontSizeControl'
import { BigButton, GroupDivider, RibbonGroup, ToolButton, ToolRow } from './toolbar/RibbonPrimitives'
import { TableGridPicker } from './toolbar/TableGridPicker'
import { BLOCK_STYLES, stepFontSize, useToolbarState, type RibbonTab, type ToolbarState } from './toolbar/toolbarState'

/**
 * الهدف:
 * ريبون تنسيق ثابت أعلى محضر "القالب العام" بشكل الوورد: تبويبات (الرئيسية،
 * إدراج، وتبويب "جدول" السياقي) وتحت كل تبويب مجموعات معنونة.
 *
 * المسؤولية:
 * يطبّق أوامر التنسيق على المحرر الغني النشط (activeEditorContext): نمط الفقرة،
 * حجم الخط ولونه والتظليل، عريض/مائل/تسطير، القوائم والمحاذاة، الجداول.
 *
 * المدخلات:
 * - compact: لوحة المحضر الضيقة داخل غرفة الاجتماع — بلا عناوين مجموعات ولا نص الحالة.
 * - className: أصناف إضافية (مثل موضع الالتصاق sticky).
 *
 * قواعد العمل:
 * - كل الأدوات ضمن القائمة البيضاء بالخادم (editor_content.py، allow_styles للمحاضر):
 *   حجم الخط 6–72 نقطة، أي لون ‎#rrggbb للخط والتظليل (قرار 2026-11-30).
 * - الريبون معطّل لو لا يوجد قسم غني محدد أو القسم مقفل (عضو آخر يحرره).
 *   التعطيل بالواجهة ليس حماية — الحماية بالخادم.
 *
 * التأثيرات الجانبية: يعدّل مستند المحرر النشط فقط؛ الحفظ عبر onChange المعتاد.
 */

interface MinutesToolbarProps {
  compact?: boolean
  className?: string
}

/** تفضيلات الريبون التي تبقى عند التنقل بين الأقسام (التبويب وآخر الألوان). */
interface RibbonPrefs {
  tab: RibbonTab
  setTab: (tab: RibbonTab) => void
  textColor: string
  highlightColor: string
  recent: string[]
  rememberColor: (kind: 'text' | 'highlight', color: string) => void
}

export function MinutesToolbar(props: MinutesToolbarProps) {
  const editor = useActiveEditor()?.editor ?? null
  const [tab, setTab] = useState<RibbonTab>('home')
  const [textColor, setTextColor] = useState(DEFAULT_TEXT_COLOR)
  const [highlightColor, setHighlightColor] = useState(DEFAULT_HIGHLIGHT_COLOR)
  const [recent, setRecent] = useState<string[]>([])
  const prefs: RibbonPrefs = {
    tab,
    setTab,
    textColor,
    highlightColor,
    recent,
    rememberColor: (kind, color) => {
      if (kind === 'text') setTextColor(color)
      else setHighlightColor(color)
      setRecent((list) => pushRecent(list, color))
    },
  }
  // إعادة تركيب جسم الريبون عند تبدّل المحرر النشط: useEditorState لا يعيد الحساب
  // عند تغيّر المحرر نفسه إلا مع أول تعديل لاحق، فبدون هذا كان الريبون يبقى معطّلًا
  // بعد أول نقرة داخل القسم حتى يكتب المستخدم شيئًا.
  return <RibbonBody key={editorKey(editor)} editor={editor} prefs={prefs} {...props} />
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

type Chain = ReturnType<Editor['chain']>

/** جسم الريبون لمحرر نشط واحد (أو بلا محرر = معطّل). */
function RibbonBody({
  editor,
  prefs,
  compact,
  className,
}: MinutesToolbarProps & { editor: Editor | null; prefs: RibbonPrefs }) {
  const state = useToolbarState(editor)
  // isEditable يُقرأ مباشرة أيضًا: قفل القسم (عضو آخر يحرره) لا يُطلق transaction دائمًا.
  const enabled = !!state?.editable && !!editor?.isEditable
  const s = enabled ? state : null
  /** سلسلة أوامر تبدأ بإعادة التركيز لموضع المؤشر في المحرر النشط. */
  const run = (command: (chain: Chain) => Chain) => {
    if (!editor || !enabled) return
    command(editor.chain().focus()).run()
  }
  // تبويب "جدول" سياقي: يختفي خارج الجدول فيرجع العرض للرئيسية.
  const tab: RibbonTab = prefs.tab === 'table' && !s?.inTable ? 'home' : prefs.tab
  const sectionName = sectionNameOf(editor)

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
      <div
        className="flex items-center gap-1 border-b border-border-default px-2"
        role="tablist"
        aria-label="تبويبات التنسيق"
      >
        <RibbonTabButton id="home" current={tab} onSelect={prefs.setTab}>
          الرئيسية
        </RibbonTabButton>
        <RibbonTabButton id="insert" current={tab} onSelect={prefs.setTab}>
          إدراج
        </RibbonTabButton>
        {s?.inTable && (
          <RibbonTabButton id="table" current={tab} onSelect={prefs.setTab} contextual>
            جدول
          </RibbonTabButton>
        )}
        {!compact && (
          <p
            className="ms-auto flex min-w-0 items-center gap-1.5 truncate ps-3 text-xs text-text-muted"
            aria-live="polite"
          >
            {enabled ? (
              <>
                <PenLine size={12} className="shrink-0 text-brand-primary" />
                <span className="truncate">
                  تحرير: <span className="text-text-secondary">{sectionName || 'فقرة'}</span>
                </span>
              </>
            ) : (
              'اضغط داخل أي فقرة في المحضر لتفعيل أدوات التنسيق'
            )}
          </p>
        )}
      </div>

      <div
        role="tabpanel"
        // ارتفاع ثابت بالوضع العادي حتى لا "يقفز" الريبون عند التنقل بين التبويبات.
        className={cn(
          'flex flex-wrap items-stretch gap-y-2',
          compact ? 'px-1.5 py-1.5' : 'min-h-[97px] px-2.5 pt-2 pb-1.5',
        )}
      >
        {tab === 'home' && <HomeTab s={s} enabled={enabled} run={run} prefs={prefs} compact={compact} />}
        {tab === 'insert' && <InsertTab enabled={enabled} run={run} compact={compact} />}
        {tab === 'table' && s && <TableTab s={s} run={run} compact={compact} />}
      </div>
    </div>
  )
}

/** اسم القسم المحرَّر الآن (aria-label الذي يمرره RichTextEditor) — لسطر الحالة. */
function sectionNameOf(editor: Editor | null): string {
  const attrs = editor?.options.editorProps?.attributes
  if (!attrs || typeof attrs === 'function') return ''
  return attrs['aria-label'] ?? ''
}

/** زر تبويب بالريبون. contextual: تبويب يظهر بسياق معيّن (الجدول) بلون الهوية. */
function RibbonTabButton({
  id,
  current,
  onSelect,
  contextual,
  children,
}: {
  id: RibbonTab
  current: RibbonTab
  onSelect: (tab: RibbonTab) => void
  contextual?: boolean
  children: ReactNode
}) {
  const selected = id === current
  return (
    <button
      type="button"
      role="tab"
      aria-selected={selected}
      onMouseDown={(e) => {
        e.preventDefault()
        if (e.button === 0) onSelect(id)
      }}
      onClick={(e) => {
        if (e.detail === 0) onSelect(id)
      }}
      className={cn(
        '-mb-px border-b-2 px-3 pt-2 pb-1.5 text-[13px] transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-brand-primary/40',
        selected
          ? 'border-brand-primary font-semibold text-brand-primary'
          : 'border-transparent text-text-secondary hover:text-text-primary',
        contextual && !selected && 'text-brand-primary/80',
        contextual && 'rounded-t-sm bg-brand-primary/[0.06]',
      )}
    >
      {children}
    </button>
  )
}

interface TabProps {
  enabled: boolean
  run: (command: (chain: Chain) => Chain) => void
  compact?: boolean
}

/** تبويب "الرئيسية": التراجع، الأنماط، الخط، الفقرة. */
function HomeTab({ s, enabled, run, prefs, compact }: TabProps & { s: ToolbarState | null; prefs: RibbonPrefs }) {
  const off = !enabled
  const icon = 16
  return (
    <>
      <RibbonGroup title="تراجع" compact={compact}>
        <ToolRow>
          <ToolButton label="تراجع" shortcut="Ctrl+Z" disabled={off || !s?.canUndo} onRun={() => run((c) => c.undo())}>
            <Undo2 size={icon} />
          </ToolButton>
        </ToolRow>
        <ToolRow>
          <ToolButton label="إعادة" shortcut="Ctrl+Y" disabled={off || !s?.canRedo} onRun={() => run((c) => c.redo())}>
            <Redo2 size={icon} />
          </ToolButton>
        </ToolRow>
      </RibbonGroup>
      <GroupDivider compact={compact} />

      <RibbonGroup title="الأنماط" compact={compact}>
        <BlockStyleMenu
          value={s?.block ?? 'paragraph'}
          disabled={off}
          compact={compact}
          onSelect={(key) => {
            const style = BLOCK_STYLES.find((b) => b.key === key)
            if (!style) return
            run((c) => (style.level ? c.setHeading({ level: style.level }) : c.setParagraph()))
          }}
        />
      </RibbonGroup>
      <GroupDivider compact={compact} />

      <RibbonGroup title="الخط" compact={compact}>
        <ToolRow>
          <FontSizeControl
            value={s?.fontSize ?? null}
            disabled={off}
            compact={compact}
            onApply={(size) => run((c) => (size ? c.setFontSize(`${size}pt`) : c.unsetFontSize()))}
          />
          <ToolButton
            label="تكبير الخط"
            disabled={off}
            onRun={() => run((c) => c.setFontSize(`${stepFontSize(s?.fontSize ?? null, 1)}pt`))}
          >
            <AArrowUp size={icon} />
          </ToolButton>
          <ToolButton
            label="تصغير الخط"
            disabled={off}
            onRun={() => run((c) => c.setFontSize(`${stepFontSize(s?.fontSize ?? null, -1)}pt`))}
          >
            <AArrowDown size={icon} />
          </ToolButton>
          <ToolButton
            label="مسح التنسيق"
            disabled={off}
            onRun={() => run((c) => c.unsetAllMarks().clearNodes().unsetTextAlign())}
          >
            <RemoveFormatting size={icon} />
          </ToolButton>
        </ToolRow>
        <ToolRow>
          <ToolButton
            label="عريض"
            shortcut="Ctrl+B"
            active={s?.bold}
            disabled={off}
            onRun={() => run((c) => c.toggleBold())}
          >
            <Bold size={icon} />
          </ToolButton>
          <ToolButton
            label="مائل"
            shortcut="Ctrl+I"
            active={s?.italic}
            disabled={off}
            onRun={() => run((c) => c.toggleItalic())}
          >
            <Italic size={icon} />
          </ToolButton>
          <ToolButton
            label="تسطير"
            shortcut="Ctrl+U"
            active={s?.underline}
            disabled={off}
            onRun={() => run((c) => c.toggleUnderline())}
          >
            <Underline size={icon} />
          </ToolButton>
          <span className="mx-0.5 h-5 w-px bg-border-default" aria-hidden />
          <ColorSplitButton
            kind="text"
            label="لون الخط"
            icon={<Baseline size={15} />}
            lastColor={prefs.textColor}
            recent={prefs.recent}
            disabled={off}
            onApply={(color) => {
              if (color) prefs.rememberColor('text', color)
              run((c) => (color ? c.setColor(color) : c.unsetColor()))
            }}
          />
          <ColorSplitButton
            kind="highlight"
            label="لون تمييز النص"
            icon={<Highlighter size={15} />}
            lastColor={prefs.highlightColor}
            recent={prefs.recent}
            disabled={off}
            onApply={(color) => {
              if (color) prefs.rememberColor('highlight', color)
              run((c) => (color ? c.setHighlight({ color }) : c.unsetHighlight()))
            }}
          />
        </ToolRow>
      </RibbonGroup>
      <GroupDivider compact={compact} />

      <RibbonGroup title="الفقرة" compact={compact}>
        <ToolRow>
          <ToolButton
            label="قائمة مرقمة"
            active={s?.ordered}
            disabled={off}
            onRun={() => run((c) => c.toggleOrderedList())}
          >
            <ListOrdered size={icon} />
          </ToolButton>
          <ToolButton
            label="قائمة نقطية"
            active={s?.bullet}
            disabled={off}
            onRun={() => run((c) => c.toggleBulletList())}
          >
            <List size={icon} />
          </ToolButton>
        </ToolRow>
        <ToolRow>
          <ToolButton
            label="محاذاة لليمين"
            active={s?.align === 'right' || (!!s && !s.align)}
            disabled={off}
            onRun={() => run((c) => c.setTextAlign('right'))}
          >
            <AlignRight size={icon} />
          </ToolButton>
          <ToolButton
            label="توسيط"
            active={s?.align === 'center'}
            disabled={off}
            onRun={() => run((c) => c.setTextAlign('center'))}
          >
            <AlignCenter size={icon} />
          </ToolButton>
          <ToolButton
            label="محاذاة لليسار"
            active={s?.align === 'left'}
            disabled={off}
            onRun={() => run((c) => c.setTextAlign('left'))}
          >
            <AlignLeft size={icon} />
          </ToolButton>
          <ToolButton
            label="ضبط (محاذاة من الطرفين)"
            active={s?.align === 'justify'}
            disabled={off}
            onRun={() => run((c) => c.setTextAlign('justify'))}
          >
            <TextAlignJustify size={icon} />
          </ToolButton>
        </ToolRow>
      </RibbonGroup>
    </>
  )
}

/** تبويب "إدراج": الجداول والفواصل. */
function InsertTab({ enabled, run, compact }: TabProps) {
  return (
    <>
      <RibbonGroup title="الجداول" compact={compact}>
        <TableGridPicker
          disabled={!enabled}
          compact={compact}
          onInsert={(rows, cols) => run((c) => c.insertTable({ rows, cols, withHeaderRow: true }))}
        />
      </RibbonGroup>
      <GroupDivider compact={compact} />
      <RibbonGroup title="فواصل" compact={compact}>
        <BigButton
          label="سطر جديد"
          ariaLabel="سطر جديد"
          title="سطر جديد داخل نفس الفقرة (Shift+Enter)"
          icon={<CornerDownLeft size={compact ? 16 : 22} />}
          disabled={!enabled}
          onRun={() => run((c) => c.setHardBreak())}
        />
      </RibbonGroup>
    </>
  )
}

/** زر بأيقونة واسم (لتبويب الجدول — الأسماء أوضح من الأيقونات وحدها هنا). */
function LabeledTool({
  label,
  icon,
  disabled,
  tone,
  active,
  onRun,
  compact,
}: {
  label: string
  icon: ReactNode
  disabled?: boolean
  tone?: 'danger'
  active?: boolean
  onRun: () => void
  compact?: boolean
}) {
  return (
    <ToolButton label={label} disabled={disabled} tone={tone} active={active} onRun={onRun} className="gap-1.5 px-2">
      {icon}
      {!compact && <span className="whitespace-nowrap text-xs">{label}</span>}
    </ToolButton>
  )
}

/** تبويب "جدول" (سياقي): الصفوف والأعمدة، الحذف، الدمج، صف العناوين. */
function TableTab({ s, run, compact }: Omit<TabProps, 'enabled'> & { s: ToolbarState }) {
  const icon = 15
  return (
    <>
      <RibbonGroup title="الصفوف والأعمدة" compact={compact}>
        <ToolRow>
          <LabeledTool
            compact={compact}
            label="صف فوق"
            icon={<BetweenHorizontalStart size={icon} />}
            onRun={() => run((c) => c.addRowBefore())}
          />
          <LabeledTool
            compact={compact}
            label="صف تحت"
            icon={<BetweenHorizontalEnd size={icon} />}
            onRun={() => run((c) => c.addRowAfter())}
          />
        </ToolRow>
        <ToolRow>
          <LabeledTool
            compact={compact}
            label="عمود يمين"
            icon={<BetweenVerticalStart size={icon} />}
            onRun={() => run((c) => c.addColumnBefore())}
          />
          <LabeledTool
            compact={compact}
            label="عمود يسار"
            icon={<BetweenVerticalEnd size={icon} />}
            onRun={() => run((c) => c.addColumnAfter())}
          />
        </ToolRow>
      </RibbonGroup>
      <GroupDivider compact={compact} />
      <RibbonGroup title="حذف" compact={compact}>
        <ToolRow>
          <LabeledTool
            compact={compact}
            label="حذف الصف"
            icon={<Rows3 size={icon} />}
            onRun={() => run((c) => c.deleteRow())}
          />
          <LabeledTool
            compact={compact}
            label="حذف العمود"
            icon={<Columns3 size={icon} />}
            onRun={() => run((c) => c.deleteColumn())}
          />
        </ToolRow>
        <ToolRow>
          <LabeledTool
            compact={compact}
            label="حذف الجدول"
            tone="danger"
            icon={<Trash2 size={icon} />}
            onRun={() => run((c) => c.deleteTable())}
          />
        </ToolRow>
      </RibbonGroup>
      <GroupDivider compact={compact} />
      <RibbonGroup title="دمج" compact={compact}>
        <ToolRow>
          <LabeledTool
            compact={compact}
            label="دمج الخلايا"
            icon={<TableCellsMerge size={icon} />}
            disabled={!s.canMerge}
            onRun={() => run((c) => c.mergeCells())}
          />
        </ToolRow>
        <ToolRow>
          <LabeledTool
            compact={compact}
            label="تقسيم الخلية"
            icon={<TableCellsSplit size={icon} />}
            disabled={!s.canSplit}
            onRun={() => run((c) => c.splitCell())}
          />
        </ToolRow>
      </RibbonGroup>
      <GroupDivider compact={compact} />
      <RibbonGroup title="خيارات" compact={compact}>
        <LabeledTool
          compact={compact}
          label="صف العناوين"
          icon={<PanelTop size={icon} />}
          onRun={() => run((c) => c.toggleHeaderRow())}
        />
      </RibbonGroup>
    </>
  )
}
