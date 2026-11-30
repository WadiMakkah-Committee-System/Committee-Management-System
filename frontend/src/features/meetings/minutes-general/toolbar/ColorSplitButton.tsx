import { useEffect, useRef, type ReactNode } from 'react'
import { Ban, Palette } from 'lucide-react'
import { cn } from '@/lib/utils'
import { BRAND_COLORS, HIGHLIGHT_COLORS, STANDARD_COLORS, THEME_GRID } from './colorPalettes'
import { pressHandlers } from './pressHandlers'
import { DropArrow, RibbonPopover } from './RibbonPrimitives'

/**
 * الهدف:
 * زر لون مقسوم مثل الوورد: الجزء الرئيسي يطبّق آخر لون مستخدم مباشرة، والسهم
 * يفتح لوحة الألوان.
 *
 * المدخلات:
 * - kind: "text" (لون الخط) أو "highlight" (التظليل) — يحدد اللوحة المعروضة.
 * - label: اسم الأمر. icon: أيقونة الزر (يُرسم تحتها شريط بآخر لون).
 * - lastColor: آخر لون مستخدم (يُطبَّق بالضغط على الجزء الرئيسي).
 * - recent: الألوان المستخدمة مؤخرًا.
 * - onApply(color): تطبيق لون (‎#rrggbb)، أو null لإزالته ("تلقائي"/"بلا لون").
 * - disabled.
 *
 * التأثيرات الجانبية: لا شيء بنفسه — التطبيق عبر onApply (أوامر المحرر).
 */
export function ColorSplitButton({
  kind,
  label,
  icon,
  lastColor,
  recent,
  onApply,
  disabled,
}: {
  kind: 'text' | 'highlight'
  label: string
  icon: ReactNode
  lastColor: string
  recent: string[]
  onApply: (color: string | null) => void
  disabled: boolean
}) {
  return (
    <div className="flex items-center">
      <button
        type="button"
        title={label}
        aria-label={label}
        disabled={disabled}
        {...pressHandlers(() => onApply(lastColor), disabled)}
        className={cn(
          'flex h-8 w-8 flex-col items-center justify-center gap-0.5 rounded-s-sm text-text-secondary transition-colors',
          'hover:bg-bg-elevated hover:text-text-primary disabled:pointer-events-none disabled:opacity-35',
          'focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-brand-primary/40',
        )}
      >
        {icon}
        <span
          className="h-[3px] w-4 rounded-full ring-1 ring-border-default"
          style={{ backgroundColor: lastColor }}
          aria-hidden
        />
      </button>
      <RibbonPopover
        disabled={disabled}
        panelClassName="w-[15.5rem]"
        trigger={(open, toggle) => (
          <button
            type="button"
            title={`${label}: اختيار لون`}
            aria-label={`${label}: اختيار لون`}
            aria-haspopup="dialog"
            aria-expanded={open}
            disabled={disabled}
            {...pressHandlers(toggle, disabled)}
            className={cn(
              'flex h-8 w-4 items-center justify-center rounded-e-sm text-text-muted transition-colors',
              'hover:bg-bg-elevated hover:text-text-primary disabled:pointer-events-none disabled:opacity-35',
              'focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-brand-primary/40',
              open && 'bg-bg-elevated text-text-primary',
            )}
          >
            <DropArrow open={open} />
          </button>
        )}
      >
        {(close) => {
          const pick = (color: string | null) => {
            onApply(color)
            close()
          }
          return (
            <div role="dialog" aria-label={label} className="flex flex-col gap-2 text-xs text-text-primary">
              <PaletteAction
                icon={<Ban size={14} />}
                label={kind === 'text' ? 'تلقائي (بدون لون)' : 'بلا تظليل'}
                onRun={() => pick(null)}
              />
              {kind === 'text' ? (
                <>
                  <PaletteSection title="ألوان النسق">
                    <div className="flex flex-col gap-px">
                      {THEME_GRID.map((row, i) => (
                        <SwatchRow key={i} colors={row} onPick={pick} tight={i > 0} />
                      ))}
                    </div>
                  </PaletteSection>
                  <PaletteSection title="ألوان قياسية">
                    <SwatchRow colors={STANDARD_COLORS} onPick={pick} />
                  </PaletteSection>
                  <PaletteSection title="ألوان وادي مكة">
                    <SwatchRow colors={BRAND_COLORS} onPick={pick} />
                  </PaletteSection>
                </>
              ) : (
                <PaletteSection title="ألوان التظليل">
                  <div className="grid grid-cols-5 gap-1">
                    {HIGHLIGHT_COLORS.map((color) => (
                      <Swatch key={color} color={color} onPick={pick} large />
                    ))}
                  </div>
                </PaletteSection>
              )}
              {recent.length > 0 && (
                <PaletteSection title="المستخدمة مؤخرًا">
                  <SwatchRow colors={recent} onPick={pick} />
                </PaletteSection>
              )}
              <CustomColor initial={lastColor} onPick={pick} />
            </div>
          )
        }}
      </RibbonPopover>
    </div>
  )
}

/** قسم بعنوان داخل لوحة الألوان. */
function PaletteSection({ title, children }: { title: string; children: ReactNode }) {
  return (
    <div className="flex flex-col gap-1">
      <span className="text-[11px] font-medium text-text-muted">{title}</span>
      {children}
    </div>
  )
}

/** صف مربعات ألوان (10 أعمدة). tight: بلا فراغ بين الصفوف (شبكة النسق). */
function SwatchRow({
  colors,
  onPick,
  tight,
}: {
  colors: readonly string[]
  onPick: (color: string) => void
  tight?: boolean
}) {
  return (
    <div className={cn('grid grid-cols-10', tight ? 'gap-x-1' : 'gap-1')}>
      {colors.map((color) => (
        <Swatch key={color} color={color} onPick={onPick} />
      ))}
    </div>
  )
}

/** مربع لون واحد — الاسم بصيغة اللون نفسها للتلميح وقارئ الشاشة. */
function Swatch({ color, onPick, large }: { color: string; onPick: (color: string) => void; large?: boolean }) {
  return (
    <button
      type="button"
      title={color}
      aria-label={`لون ${color}`}
      {...pressHandlers(() => onPick(color))}
      className={cn(
        'rounded-[3px] border border-black/15 transition-transform hover:z-10 hover:scale-125 hover:shadow-md',
        'focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-brand-primary/50',
        large ? 'h-7 w-full' : 'h-[18px] w-[18px]',
      )}
      style={{ backgroundColor: color }}
    />
  )
}

/** سطر أمر داخل اللوحة (مثل "تلقائي"). */
function PaletteAction({ icon, label, onRun }: { icon: ReactNode; label: string; onRun: () => void }) {
  return (
    <button
      type="button"
      {...pressHandlers(onRun)}
      className="flex items-center gap-2 rounded-sm px-2 py-1.5 text-right transition-colors hover:bg-bg-elevated focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-brand-primary/40"
    >
      <span className="text-text-muted">{icon}</span>
      {label}
    </button>
  )
}

/**
 * الهدف: "ألوان أخرى…" — منتقي الألوان الأصلي بالمتصفح لأي لون.
 * ملاحظة: نسمع حدث change الأصلي (عند إغلاق المنتقي) لا input (أثناء السحب)،
 * حتى لا يُرسل حفظ مع كل حركة.
 */
function CustomColor({ initial, onPick }: { initial: string; onPick: (color: string) => void }) {
  const inputRef = useRef<HTMLInputElement>(null)
  const onPickRef = useRef(onPick)
  useEffect(() => {
    onPickRef.current = onPick
  })
  useEffect(() => {
    const input = inputRef.current
    if (!input) return
    const onChange = () => onPickRef.current(input.value)
    input.addEventListener('change', onChange)
    return () => input.removeEventListener('change', onChange)
  }, [])
  return (
    <label className="flex cursor-pointer items-center gap-2 rounded-sm border-t border-border-default px-2 pt-2 pb-1 transition-colors hover:text-brand-primary">
      <Palette size={14} className="text-text-muted" />
      <span className="flex-1">ألوان أخرى…</span>
      <input
        ref={inputRef}
        type="color"
        defaultValue={initial}
        aria-label="اختيار لون مخصص"
        className="h-6 w-8 cursor-pointer rounded-[3px] border border-border-default bg-transparent p-0"
      />
    </label>
  )
}
