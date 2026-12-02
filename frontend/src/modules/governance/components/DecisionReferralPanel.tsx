/**
 * الهدف: لوحة الإحالة داخل صفحة القرار (فتحة decisions.detail.actions) — المرحلة 3.
 *
 * المسؤولية:
 * - زر "إحالة لجهة" لمن يملك gov.decisions.refer في لجنة القرار، والقرار معتمد،
 *   وفيه جهات لم يُحَل لها بعد (كله يقرره الباك-إند).
 * - قائمة "أُحيل إلى" للإحالات السابقة (لطرف المُحيل فقط).
 * - لا تعرض شيئًا إطلاقًا لبقية المستخدمين — فتبقى صفحة القرار كما هي.
 *
 * المدخلات: context.decisionId من صفحة القرار.
 */
import { useState } from 'react'
import { Link } from 'react-router-dom'
import { Forward } from 'lucide-react'
import { Card } from '@/components/ui/Card'
import { Button } from '@/components/ui/Button'
import { formatDate } from '@/lib/utils'
import { useDecisionReferralPanel } from '../hooks'
import { ReferDecisionModal } from './ReferDecisionModal'

export default function DecisionReferralPanel({ context }: { context?: Record<string, unknown> }) {
  const decisionId = typeof context?.decisionId === 'string' ? context.decisionId : undefined
  const { data } = useDecisionReferralPanel(decisionId)
  const [open, setOpen] = useState(false)

  if (!decisionId || !data || (!data.can_refer && data.referrals.length === 0)) return null

  return (
    <Card className="flex flex-col gap-3 border-info/30 p-4">
      <div className="flex items-center justify-between gap-2">
        <h2 className="flex items-center gap-2 text-sm font-semibold text-text-primary">
          <Forward size={15} className="text-info" /> إحالة القرار للجهات
        </h2>
        {data.can_refer && (
          <Button size="sm" icon={<Forward size={14} />} onClick={() => setOpen(true)}>
            إحالة لجهة
          </Button>
        )}
      </div>
      {data.referrals.length === 0 ? (
        <p className="text-xs text-text-muted">لم يُحَل هذا القرار لأي جهة بعد</p>
      ) : (
        <ul className="flex flex-col gap-1.5">
          {data.referrals.map((r) => (
            <li key={r.referral_id} className="flex items-center justify-between gap-2 rounded-sm border border-border-default border-r-4 border-r-info px-3 py-2 text-xs">
              <Link to={`/decisions/referred/${r.referral_id}`} className="font-semibold text-text-primary hover:underline">
                أُحيل إلى: {r.to_entity.name_ar}
              </Link>
              <span className="text-text-muted">
                {r.referrer?.full_name} · {formatDate(r.created_at)}
              </span>
            </li>
          ))}
        </ul>
      )}
      <ReferDecisionModal open={open} onClose={() => setOpen(false)} decisionId={decisionId} targets={data.targets} />
    </Card>
  )
}
