import { Check } from 'lucide-react'
import { cn } from '@/lib/utils'
import { pressHandlers } from './pressHandlers'
import { DropArrow, RibbonPopover } from './RibbonPrimitives'
import { BLOCK_STYLES, type BlockKey } from './toolbarState'

/**
 * الهدف: قائمة "نمط الفقرة" (نص عادي / عنوان 1–3) مثل معرض "الأنماط" بالوورد —
 * كل خيار يُعرض بشكله الفعلي.
 *
 * المدخلات:
 * - value: النمط الحالي عند المؤشر. disabled. compact: عرض أضيق.
 * - onSelect(key): تطبيق النمط المختار.
 *
 * ملاحظة: مبنية بأزرار (لا <select>) لأن select الأصلي يسحب التركيز من المحرر
 * فيضيع موضع المؤشر.
 */
export function BlockStyleMenu({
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
  const current = BLOCK_STYLES.find((b) => b.key === value) ?? BLOCK_STYLES[0]
  return (
    <RibbonPopover
      disabled={disabled}
      panelClassName="w-48 p-1"
      trigger={(open, toggle) => (
        <button
          type="button"
          title="نمط الفقرة"
          aria-label={`نمط الفقرة: ${current.label}`}
          aria-haspopup="listbox"
          aria-expanded={open}
          disabled={disabled}
          {...pressHandlers(toggle, disabled)}
          className={cn(
            'flex h-8 items-center justify-between gap-2 rounded-sm border border-border-default bg-bg-surface px-2.5 text-[13px] text-text-primary transition-colors',
            'hover:border-brand-primary/50 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-brand-primary/40',
            'disabled:pointer-events-none disabled:opacity-35',
            compact ? 'w-24' : 'w-32',
          )}
        >
          <span className="truncate">{current.label}</span>
          <DropArrow open={open} />
        </button>
      )}
    >
      {(close) => (
        <ul role="listbox" aria-label="نمط الفقرة">
          {BLOCK_STYLES.map((style) => {
            const selected = style.key === value
            return (
              <li key={style.key} role="option" aria-selected={selected}>
                <button
                  type="button"
                  {...pressHandlers(() => {
                    onSelect(style.key)
                    close()
                  })}
                  className={cn(
                    'flex w-full items-center justify-between gap-2 rounded-xs px-3 py-1.5 text-right text-text-primary transition-colors hover:bg-bg-elevated',
                    selected && 'bg-brand-primary/[0.06] text-brand-primary',
                  )}
                >
                  <span
                    className={cn(
                      style.level === 1 && 'text-lg font-bold',
                      style.level === 2 && 'text-base font-bold',
                      style.level === 3 && 'text-[15px] font-bold',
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
    </RibbonPopover>
  )
}
