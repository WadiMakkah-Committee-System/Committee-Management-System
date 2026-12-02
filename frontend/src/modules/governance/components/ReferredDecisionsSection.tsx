/**
 * الهدف: قسم "قرارات محالة" داخل صفحة القرارات (فتحة decisions.list.top) — المرحلة 3.
 *
 * المسؤولية: عرض القرارات المحالة لجهتي (واردة) وما أحالته لجنتي (صادرة)
 * بشكل مميّز (شريط أزرق + وسم "محال من"). لا يعرض شيئًا إن لم توجد إحالات.
 */
import { useMemo, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { ArrowLeft, Forward, Paperclip } from 'lucide-react'
import { Card } from '@/components/ui/Card'
import { cn, formatDate } from '@/lib/utils'
import { useReferrals } from '../hooks'

type Side = 'incoming' | 'outgoing'

export default function ReferredDecisionsSection() {
  const navigate = useNavigate()
  const { data, isLoading, isError } = useReferrals()
  const [side, setSide] = useState<Side | null>(null)
  const referrals = useMemo(() => data ?? [], [data])
  const bySide = useMemo(
    () => ({
      incoming: referrals.filter((r) => r.my_side === 'incoming'),
      outgoing: referrals.filter((r) => r.my_side === 'outgoing'),
    }),
    [referrals],
  )

  if (isLoading || isError || referrals.length === 0) return null
  const activeSide: Side = side ?? (bySide.incoming.length === 0 ? 'outgoing' : 'incoming')
  const visible = bySide[activeSide]

  return (
    <Card className="flex flex-col gap-4 border-info/30 p-4">
      <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
        <div className="flex items-center gap-2">
          <span className="flex size-9 items-center justify-center rounded-sm bg-info-bg text-info">
            <Forward size={18} />
          </span>
          <div>
            <h2 className="text-base font-bold text-text-primary">قرارات محالة</h2>
            <p className="text-xs text-text-muted">قرارات معتمدة أُحيلت بين اللجان والجهات — للاطلاع فقط</p>
          </div>
        </div>
        <div role="tablist" aria-label="اتجاه القرارات المحالة" className="inline-flex items-center gap-0.5 rounded-sm border border-border-default bg-bg-surface p-0.5">
          {(['incoming', 'outgoing'] as const).map((s) => (
            <button
              key={s}
              type="button"
              role="tab"
              aria-selected={activeSide === s}
              onClick={() => setSide(s)}
              className={cn(
                'rounded-xs px-3 py-1.5 text-xs font-semibold transition-colors',
                activeSide === s ? 'bg-info text-white' : 'text-text-muted hover:text-text-primary',
              )}
            >
              {s === 'incoming' ? 'محالة لجهتي' : 'أحالتها لجنتي'} ({bySide[s].length})
            </button>
          ))}
        </div>
      </div>

      {visible.length === 0 ? (
        <p className="py-4 text-center text-sm text-text-muted">لا توجد قرارات هنا</p>
      ) : (
        <ul className="flex flex-col gap-2">
          {visible.map((r) => (
            <li key={r.referral_id}>
              <button
                type="button"
                onClick={() => navigate(`/decisions/referred/${r.referral_id}`)}
                className="flex w-full flex-col gap-1.5 rounded-sm border border-border-default border-r-4 border-r-info bg-bg-surface p-3 text-start transition-colors hover:bg-bg-app sm:flex-row sm:items-center sm:justify-between"
              >
                <span className="flex min-w-0 flex-col gap-1">
                  <span className="truncate text-sm font-semibold text-text-primary">{r.decision.title}</span>
                  <span className="flex flex-wrap items-center gap-1 text-xs text-text-muted">
                    <span className="rounded-xs bg-info-bg px-1.5 py-0.5 font-semibold text-info">
                      محال من: {r.from_entity.name_ar}
                      {r.referrer && ` — ${r.referrer.full_name}`}
                    </span>
                    <ArrowLeft size={12} />
                    <span>
                      إلى: <b className="text-text-secondary">{r.to_entity.name_ar}</b>
                    </span>
                  </span>
                </span>
                <span className="flex shrink-0 items-center gap-3 text-xs text-text-muted">
                  {r.attachments_count > 0 && (
                    <span className="flex items-center gap-1">
                      <Paperclip size={12} /> {r.attachments_count}
                    </span>
                  )}
                  {formatDate(r.created_at)}
                </span>
              </button>
            </li>
          ))}
        </ul>
      )}
    </Card>
  )
}
