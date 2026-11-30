import { useState } from 'react'
import { Check } from 'lucide-react'
import { cn } from '@/lib/utils'
import { pressHandlers } from './pressHandlers'
import { DropArrow, RibbonPopover } from './RibbonPrimitives'
import { FONT_SIZE_MAX, FONT_SIZE_MIN, FONT_SIZES } from './toolbarState'

/**
 * الهدف:
 * خانة حجم الخط مثل الوورد: رقم قابل للكتابة (Enter للتطبيق) مع قائمة الأحجام.
 *
 * المدخلات:
 * - value: حجم النص عند المؤشر بالنقاط، أو null (الحجم الافتراضي للمحضر).
 * - disabled. compact: عرض أضيق.
 * - onApply(size): تطبيق حجم بالنقاط، أو null للرجوع للحجم الافتراضي.
 *
 * قواعد العمل: الحجم المكتوب يُقصّ للنطاق FONT_SIZE_MIN..FONT_SIZE_MAX (نفس نطاق
 * الخادم) ويُقرّب لنصف نقطة؛ أي إدخال غير رقمي يُتجاهل ويرجع للقيمة الحالية.
 */
export function FontSizeControl({
  value,
  disabled,
  compact,
  onApply,
}: {
  value: number | null
  disabled: boolean
  compact?: boolean
  onApply: (size: number | null) => void
}) {
  // المسودة أثناء الكتابة فقط؛ بغيرها تعرض الخانة حجم المؤشر الحالي.
  const [draft, setDraft] = useState<string | null>(null)
  const shown = draft ?? (value === null ? '' : String(value))

  const commit = () => {
    if (draft === null) return
    const n = Number(draft.trim())
    setDraft(null)
    if (draft.trim() === '' || !Number.isFinite(n)) return
    onApply(Math.round(Math.min(FONT_SIZE_MAX, Math.max(FONT_SIZE_MIN, n)) * 2) / 2)
  }

  return (
    <RibbonPopover
      disabled={disabled}
      panelClassName="w-28 p-1"
      trigger={(open, toggle) => (
        <div
          className={cn(
            'flex h-8 items-center rounded-sm border border-border-default bg-bg-surface transition-colors focus-within:border-brand-primary/60 hover:border-brand-primary/50',
            disabled && 'pointer-events-none opacity-35',
          )}
        >
          <input
            type="text"
            inputMode="decimal"
            aria-label="حجم الخط"
            title="حجم الخط"
            placeholder="تلقائي"
            disabled={disabled}
            value={shown}
            onChange={(e) => setDraft(e.target.value.replace(/[^\d.]/g, ''))}
            onKeyDown={(e) => {
              if (e.key === 'Enter') {
                e.preventDefault()
                commit()
              } else if (e.key === 'Escape') {
                setDraft(null)
              }
            }}
            onBlur={commit}
            className={cn(
              'h-full min-w-0 bg-transparent px-2 text-center text-[13px] text-text-primary outline-none placeholder:text-[11px] placeholder:text-text-muted',
              compact ? 'w-11' : 'w-12',
            )}
          />
          <button
            type="button"
            title="قائمة أحجام الخط"
            aria-label="قائمة أحجام الخط"
            aria-haspopup="listbox"
            aria-expanded={open}
            disabled={disabled}
            {...pressHandlers(toggle, disabled)}
            className="flex h-full w-5 items-center justify-center border-s border-border-default text-text-muted hover:text-text-primary"
          >
            <DropArrow open={open} />
          </button>
        </div>
      )}
    >
      {(close) => (
        <ul role="listbox" aria-label="حجم الخط" className="max-h-64 overflow-y-auto">
          <SizeOption
            label="تلقائي"
            selected={value === null}
            onPick={() => {
              onApply(null)
              close()
            }}
            muted
          />
          {FONT_SIZES.map((size) => (
            <SizeOption
              key={size}
              label={String(size)}
              selected={value === size}
              onPick={() => {
                onApply(size)
                close()
              }}
            />
          ))}
        </ul>
      )}
    </RibbonPopover>
  )
}

/** خيار واحد بقائمة الأحجام. */
function SizeOption({
  label,
  selected,
  muted,
  onPick,
}: {
  label: string
  selected: boolean
  muted?: boolean
  onPick: () => void
}) {
  return (
    <li role="option" aria-selected={selected}>
      <button
        type="button"
        {...pressHandlers(onPick)}
        className={cn(
          'flex w-full items-center justify-between rounded-xs px-2.5 py-1 text-right text-[13px] transition-colors hover:bg-bg-elevated',
          selected ? 'font-semibold text-brand-primary' : muted ? 'text-text-muted' : 'text-text-primary',
        )}
      >
        {label}
        {selected && <Check size={13} />}
      </button>
    </li>
  )
}
