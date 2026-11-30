import { useState } from 'react'
import { Table as TableIcon } from 'lucide-react'
import { cn } from '@/lib/utils'
import { pressHandlers } from './pressHandlers'
import { BigButton, DropArrow, RibbonPopover } from './RibbonPrimitives'

/**
 * الهدف: إدراج جدول بتحديد عدد الصفوف والأعمدة من شبكة (مثل زر "جدول" بالوورد).
 *
 * المدخلات:
 * - disabled. compact: زر صغير بدل الزر الكبير.
 * - onInsert(rows, cols): إدراج جدول بالحجم المختار (الصف الأول عناوين).
 *
 * الشبكة RTL: أول عمود على اليمين (مثل جداول المحضر نفسها).
 */
const GRID_ROWS = 8
const GRID_COLS = 10

export function TableGridPicker({
  disabled,
  compact,
  onInsert,
}: {
  disabled: boolean
  compact?: boolean
  onInsert: (rows: number, cols: number) => void
}) {
  const [hover, setHover] = useState<{ rows: number; cols: number }>({ rows: 0, cols: 0 })
  return (
    <RibbonPopover
      disabled={disabled}
      panelClassName="p-2.5"
      trigger={(open, toggle) => (
        <BigButton
          label={compact ? '' : 'جدول'}
          title="إدراج جدول"
          icon={<TableIcon size={compact ? 16 : 22} />}
          disabled={disabled}
          active={open}
          onRun={toggle}
          trailing={<DropArrow open={open} />}
        />
      )}
    >
      {(close) => (
        <div className="flex flex-col gap-2" onMouseLeave={() => setHover({ rows: 0, cols: 0 })}>
          <span className="text-center text-xs font-medium text-text-primary" aria-live="polite">
            {hover.rows > 0 ? `جدول ${hover.cols} × ${hover.rows}` : 'إدراج جدول'}
          </span>
          <div
            role="grid"
            aria-label="اختيار حجم الجدول"
            className="grid gap-[3px]"
            style={{ gridTemplateColumns: `repeat(${GRID_COLS}, 1.1rem)` }}
          >
            {Array.from({ length: GRID_ROWS * GRID_COLS }, (_, index) => {
              const rows = Math.floor(index / GRID_COLS) + 1
              const cols = (index % GRID_COLS) + 1
              const lit = rows <= hover.rows && cols <= hover.cols
              return (
                <button
                  key={index}
                  type="button"
                  aria-label={`جدول ${cols} أعمدة × ${rows} صفوف`}
                  onMouseEnter={() => setHover({ rows, cols })}
                  onFocus={() => setHover({ rows, cols })}
                  {...pressHandlers(() => {
                    onInsert(rows, cols)
                    close()
                  })}
                  className={cn(
                    'h-[1.1rem] w-[1.1rem] rounded-[2px] border transition-colors',
                    lit ? 'border-brand-primary bg-brand-primary/25' : 'border-border-default bg-bg-surface',
                  )}
                />
              )
            })}
          </div>
        </div>
      )}
    </RibbonPopover>
  )
}
