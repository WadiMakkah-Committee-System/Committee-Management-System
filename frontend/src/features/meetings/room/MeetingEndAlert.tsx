import { useEffect, useState } from 'react'
import { AnimatePresence, motion } from 'framer-motion'
import { AlarmClock, CalendarClock, X } from 'lucide-react'
import { formatTime } from '@/lib/utils'
import { formatMinutesLeft, meetingEndAlertInfo } from './meetingEndAlert'

/** فاصل تحديث الوقت المتبقي — كل 5 ثواني يكفي لدقة التنبيه ولعدّاد الدقائق. */
const TICK_MS = 5_000

interface MeetingEndAlertProps {
  /** وقت نهاية الاجتماع الحالي (ISO) — يتحدّث بعد التمديد (استطلاع الغرفة). */
  endAt: string | null
  /** يعمل فقط والاجتماع منعقد (مو منتهي، والغرفة مو بشاشة الانتظار). */
  enabled: boolean
  /** يظهر زر "تمديد الاجتماع" فقط لمن يملك التمديد. */
  canExtend: boolean
  /** يفتح نموذج تمديد الاجتماع (ExtendMeetingModal). */
  onExtend: () => void
}

/**
 * الهدف:
 * تنبيه بقرب انتهاء الاجتماع داخل الغرفة (طلب صاحب المشروع 2026-12-13): قبل
 * النهاية بعشر دقائق، ثم قبلها بخمس دقائق. لمن يملك التمديد زر يفتح نموذج
 * تمديد الاجتماع، وللبقية تنبيه فقط.
 *
 * السلوك:
 * - المستخدم يقدر يغلق التنبيه؛ إغلاق تنبيه العشر دقائق ما يمنع تنبيه الخمس.
 * - التمديد يغيّر وقت النهاية، فتتصفّر التنبيهات وتنحسب من الموعد الجديد.
 * - يعتمد على ساعة جهاز المستخدم (الفرق البسيط مع الخادم ما يأثر على تنبيه بالدقائق).
 *
 * التأثيرات الجانبية: مؤقت كل 5 ثواني أثناء تفعيله فقط.
 */
export function MeetingEndAlert({ endAt, enabled, canExtend, onExtend }: MeetingEndAlertProps) {
  const [now, setNow] = useState(() => Date.now())
  const [dismissedKey, setDismissedKey] = useState<string | null>(null)

  useEffect(() => {
    if (!enabled) return
    // تحديث فوري عند التفعيل (بعد شاشة فحص الأجهزة مثلًا)، ثم كل 5 ثواني.
    const first = window.setTimeout(() => setNow(Date.now()), 0)
    const id = window.setInterval(() => setNow(Date.now()), TICK_MS)
    return () => {
      window.clearTimeout(first)
      window.clearInterval(id)
    }
  }, [enabled])

  const info = enabled && endAt ? meetingEndAlertInfo(Date.parse(endAt), now) : null
  const alertKey = info && endAt ? `${endAt}|${info.stage}` : null
  const visible = info !== null && alertKey !== dismissedKey

  return (
    <AnimatePresence>
      {visible && info && (
        <motion.div
          key={alertKey}
          role="alert"
          initial={{ opacity: 0, y: -12 }}
          animate={{ opacity: 1, y: 0 }}
          exit={{ opacity: 0, y: -8 }}
          transition={{ duration: 0.2 }}
          className="absolute inset-x-3 top-16 z-20 mx-auto max-w-md rounded-md border border-warning/50 bg-bg-surface p-4 shadow-2xl"
        >
          <div className="flex items-start gap-3">
            <div className="flex h-9 w-9 shrink-0 items-center justify-center rounded-full bg-warning-bg text-warning">
              <AlarmClock size={18} />
            </div>
            <div className="min-w-0 flex-1">
              <p className="text-sm font-bold text-text-primary">تنبيه بقرب انتهاء الاجتماع</p>
              <p className="mt-1 text-[13px] leading-relaxed text-text-secondary">
                يتبقى على انتهاء الاجتماع {formatMinutesLeft(info.minutesLeft)}، إذ ينتهي في تمام الساعة{' '}
                {formatTime(endAt)}، ويُغلق تلقائيًا عند انتهاء وقته.
              </p>
              {canExtend && (
                <>
                  <p className="mt-2 text-[13px] text-text-secondary">إذا رغبتم في تمديد الاجتماع، يُرجى الضغط على الزر أدناه.</p>
                  <button
                    type="button"
                    onClick={() => {
                      setDismissedKey(alertKey)
                      onExtend()
                    }}
                    className="mt-3 flex items-center gap-1.5 rounded-sm bg-brand-primary px-3 py-1.5 text-xs font-semibold text-white transition-all hover:brightness-110"
                  >
                    <CalendarClock size={14} />
                    تمديد الاجتماع
                  </button>
                </>
              )}
            </div>
            <button
              type="button"
              onClick={() => setDismissedKey(alertKey)}
              className="shrink-0 rounded-sm p-1 text-text-muted transition-colors hover:bg-bg-elevated hover:text-text-primary"
              aria-label="إغلاق التنبيه"
            >
              <X size={16} />
            </button>
          </div>
        </motion.div>
      )}
    </AnimatePresence>
  )
}
