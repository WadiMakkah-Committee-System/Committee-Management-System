/**
 * الهدف: لوحة "إسناد وتعميم القرار" داخل صفحة القرار (فتحة decisions.detail.actions) —
 * وحدة الحوكمة، DEC-ASG-FR-012/027/034.
 *
 * المسؤولية:
 * - زر "إسناد قرار" (جهات المسار المتبقية) وزر "تعميم قرار" (أعضاء اللجنة) — يقررهم الخادم:
 *   القرار معتمد، والمستخدم يملك الصلاحية في لجنة القرار.
 * - قائمة "أُسند إلى" بحالة كل إسناد، و"عُمّم على".
 * - ما تعرض شيئًا لبقية المستخدمين — فتبقى صفحة القرار كما هي.
 *
 * المدخلات: context.decisionId من صفحة القرار.
 */
import { useState } from 'react'
import { Link } from 'react-router-dom'
import { Forward, Megaphone, Users } from 'lucide-react'
import { Card } from '@/components/ui/Card'
import { Button } from '@/components/ui/Button'
import { TaskStatusBadge } from '@/components/ui/StatusBadge'
import { formatDate } from '@/lib/utils'
import { useDecisionPanel } from '../../hooks'
import { AssignDecisionModal } from './AssignDecisionModal'
import { senderText } from './utils'
import { ShareDecisionModal } from './ShareDecisionModal'

export default function DecisionAssignPanel({ context }: { context?: Record<string, unknown> }) {
  const decisionId = typeof context?.decisionId === 'string' ? context.decisionId : undefined
  const { data } = useDecisionPanel(decisionId)
  const [assignOpen, setAssignOpen] = useState(false)
  const [shareOpen, setShareOpen] = useState(false)

  if (!decisionId || !data) return null
  const hasHistory = data.assignments.length > 0 || data.shared_with.length > 0
  if (!data.can_assign && !data.can_share && !hasHistory) return null

  return (
    <Card className="flex flex-col gap-3 border-info/30 p-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h2 className="flex items-center gap-2 text-sm font-semibold text-text-primary">
          <Forward size={15} className="text-info" /> إسناد وتعميم القرار
        </h2>
        <div className="flex flex-wrap gap-2">
          {data.can_share && (
            <Button size="sm" variant="ghost" icon={<Megaphone size={14} />} onClick={() => setShareOpen(true)}>
              تعميم قرار
            </Button>
          )}
          {data.can_assign && (
            <Button size="sm" icon={<Forward size={14} />} onClick={() => setAssignOpen(true)}>
              إسناد قرار
            </Button>
          )}
        </div>
      </div>

      {data.assignments.length > 0 && (
        <div className="flex flex-col gap-1.5">
          <p className="text-xs font-semibold text-text-secondary">أُسند إلى</p>
          <ul className="flex flex-col gap-1.5">
            {data.assignments.map((a) => (
              <li
                key={a.assignment_id}
                className="flex flex-wrap items-center justify-between gap-2 rounded-sm border border-border-default border-r-4 border-r-info px-3 py-2 text-xs"
              >
                <Link to={`/decisions/assigned/${a.assignment_id}`} className="font-semibold text-text-primary hover:underline">
                  {a.to_entity.name_ar}
                </Link>
                <span className="flex items-center gap-2 text-text-muted">
                  <TaskStatusBadge status={a.status} />
                  {a.sender ? senderText(a.sender_role, a.sender.full_name) : ''} · {formatDate(a.created_at)}
                </span>
              </li>
            ))}
          </ul>
        </div>
      )}

      {data.shared_with.length > 0 && (
        <div className="flex flex-col gap-1.5">
          <p className="flex items-center gap-1 text-xs font-semibold text-text-secondary">
            <Users size={13} /> عُمّم على
          </p>
          <div className="flex flex-wrap gap-1.5">
            {data.shared_with.map((m) => (
              <span key={m.user_id} className="rounded-xs bg-bg-app px-2 py-0.5 text-xs text-text-secondary">
                {m.full_name}
              </span>
            ))}
          </div>
        </div>
      )}

      {!hasHistory && <p className="text-xs text-text-muted">لم يُسند هذا القرار ولم يُعمَّم بعد</p>}

      {data.committee_id && (
        <AssignDecisionModal
          open={assignOpen}
          onClose={() => setAssignOpen(false)}
          preset={{
            decisionId,
            decisionTitle: data.decision_title ?? '',
            committeeId: data.committee_id,
            targets: data.targets,
          }}
        />
      )}
      <ShareDecisionModal open={shareOpen} onClose={() => setShareOpen(false)} decisionId={decisionId} members={data.members} />
    </Card>
  )
}
