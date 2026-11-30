import { useEffect, useRef, useState, type ReactNode } from 'react'
import { ChevronDown } from 'lucide-react'
import { cn } from '@/lib/utils'
import { pressHandlers } from './pressHandlers'

/**
 * الهدف:
 * عناصر البناء المشتركة لريبون المحضر (أزرار، مجموعات بعنوان، قوائم منبثقة) —
 * بنفس الشكل في كل التبويبات.
 *
 * ملاحظة تقنية مهمة: الأزرار تنفّذ أمرها عند mousedown مع preventDefault حتى
 * لا يفقد المحرر تركيزه وموضع المؤشر قبل تنفيذ الأمر. لوحة المفاتيح (Enter/Space)
 * تمر عبر click العادي (detail = 0).
 */

const focusRing = 'focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-brand-primary/40'

/**
 * الهدف: زر أيقونة صغير (مثل أزرار الخط والفقرة بالوورد).
 *
 * المدخلات:
 * - label: الاسم (تلميح + قارئ الشاشة)، shortcut: اختصار يظهر بالتلميح.
 * - active: مفعّل الآن (aria-pressed). disabled. tone="danger" للحذف.
 * - expanded: لزر يفتح قائمة (aria-expanded بدل aria-pressed).
 */
export function ToolButton({
  label,
  shortcut,
  active,
  disabled,
  tone,
  expanded,
  onRun,
  children,
  className,
}: {
  label: string
  shortcut?: string
  active?: boolean
  disabled?: boolean
  tone?: 'danger'
  expanded?: boolean
  onRun: () => void
  children: ReactNode
  className?: string
}) {
  return (
    <button
      type="button"
      title={shortcut ? `${label} (${shortcut})` : label}
      aria-label={label}
      aria-pressed={expanded === undefined && active !== undefined ? !!active : undefined}
      aria-expanded={expanded}
      disabled={disabled}
      {...pressHandlers(onRun, disabled)}
      className={cn(
        'flex h-8 min-w-8 items-center justify-center rounded-sm px-1 text-text-secondary transition-colors',
        'hover:bg-bg-elevated hover:text-text-primary disabled:pointer-events-none disabled:opacity-35',
        focusRing,
        active && 'bg-brand-primary/12 text-brand-primary hover:bg-brand-primary/16 hover:text-brand-primary',
        tone === 'danger' && 'hover:bg-danger-bg hover:text-danger',
        className,
      )}
    >
      {children}
    </button>
  )
}

/**
 * الهدف: زر كبير بأيقونة فوق اسمه (مثل "لصق" و"جدول" بالوورد) — للأوامر الرئيسية.
 * المدخلات: مثل ToolButton، مع icon منفصل والاسم ظاهر تحته.
 * ariaLabel: اسم أوضح لقارئ الشاشة (افتراضيًا title ثم label).
 */
export function BigButton({
  label,
  icon,
  active,
  disabled,
  tone,
  onRun,
  title,
  ariaLabel,
  trailing,
}: {
  label: string
  ariaLabel?: string
  icon: ReactNode
  active?: boolean
  disabled?: boolean
  tone?: 'danger'
  onRun: () => void
  title?: string
  trailing?: ReactNode
}) {
  return (
    <button
      type="button"
      title={title ?? label}
      aria-label={ariaLabel ?? title ?? label}
      aria-pressed={active !== undefined ? !!active : undefined}
      disabled={disabled}
      {...pressHandlers(onRun, disabled)}
      className={cn(
        'flex min-w-14 flex-col items-center justify-center gap-1 rounded-sm px-2 py-1 text-[11px] leading-tight text-text-secondary transition-colors',
        'hover:bg-bg-elevated hover:text-text-primary disabled:pointer-events-none disabled:opacity-35',
        focusRing,
        active && 'bg-brand-primary/12 text-brand-primary',
        tone === 'danger' && 'hover:bg-danger-bg hover:text-danger',
      )}
    >
      <span className="flex h-6 items-center justify-center">{icon}</span>
      <span className="flex items-center gap-0.5 whitespace-nowrap">
        {label}
        {trailing}
      </span>
    </button>
  )
}

/**
 * الهدف: مجموعة أدوات بعنوان تحتها (مثل "الخط" و"الفقرة" بالوورد).
 * المدخلات: title — اسم المجموعة (يختفي بالوضع المضغوط)، children — صفوف الأدوات.
 */
export function RibbonGroup({ title, compact, children }: { title: string; compact?: boolean; children: ReactNode }) {
  return (
    <div role="group" aria-label={title} className="flex flex-col items-stretch justify-between gap-1">
      <div className="flex flex-1 flex-col justify-center gap-1">{children}</div>
      {!compact && <span className="select-none text-center text-[11px] leading-none text-text-muted">{title}</span>}
    </div>
  )
}

/** صف أدوات داخل مجموعة. */
export function ToolRow({ children }: { children: ReactNode }) {
  return <div className="flex items-center gap-0.5">{children}</div>
}

/** فاصل رأسي بين المجموعات. */
export function GroupDivider({ compact }: { compact?: boolean }) {
  return (
    <span
      className={cn('w-px shrink-0 self-stretch bg-border-default', compact ? 'mx-1' : 'mx-2.5 my-0.5')}
      aria-hidden
    />
  )
}

/**
 * الهدف: زر يفتح لوحة منبثقة (قائمة أنماط، ألوان، شبكة جدول...).
 *
 * المدخلات:
 * - trigger(open, toggle): يرسم الزر.
 * - children(close): محتوى اللوحة (يستدعي close بعد الاختيار).
 * - disabled: يغلق اللوحة ويمنع فتحها. align: جهة محاذاة اللوحة.
 *
 * تُغلق بالنقر خارجها أو بـ Escape. لا تسحب التركيز من المحرر إلا عناصر
 * الإدخال داخلها (مثل خانة اللون المخصص).
 */
export function RibbonPopover({
  trigger,
  children,
  disabled,
  align = 'start',
  panelClassName,
}: {
  trigger: (open: boolean, toggle: () => void) => ReactNode
  children: (close: () => void) => ReactNode
  disabled?: boolean
  align?: 'start' | 'end'
  panelClassName?: string
}) {
  const [open, setOpen] = useState(false)
  const rootRef = useRef<HTMLDivElement>(null)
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

  return (
    <div ref={rootRef} className="relative">
      {trigger(isOpen, () => setOpen((v) => !v))}
      {isOpen && (
        <div
          className={cn(
            'absolute top-full z-30 mt-1 rounded-md border border-border-default bg-bg-surface p-2 shadow-lg',
            align === 'start' ? 'right-0' : 'left-0',
            panelClassName,
          )}
        >
          {children(() => setOpen(false))}
        </div>
      )}
    </div>
  )
}

/** سهم صغير لأزرار القوائم. */
export function DropArrow({ open }: { open?: boolean }) {
  return <ChevronDown size={12} className={cn('shrink-0 transition-transform', open && 'rotate-180')} aria-hidden />
}
