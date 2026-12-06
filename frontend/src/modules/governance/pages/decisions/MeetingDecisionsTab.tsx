/**
 * الهدف: تبويب "قرارات الاجتماعات" في صفحة القرارات (وحدة الحوكمة — DEC-ASG-FR-010..012).
 *
 * المسؤولية:
 * - كل القرارات اللي طلعت من الاجتماعات، مجمّعة حسب الاجتماع، مع فلتر اللجنة.
 *   الرؤية نفس قائمة القرارات في النواة (الخادم).
 * - الضغط على قرار يفتح صفحته (وفيها زرا "إسناد قرار" و"تعميم قرار" لمن يملكهما).
 * - زر "إسناد قرارات الاجتماع" لمن يقدر يسند من لجنة الاجتماع.
 */
import { useMemo, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { CalendarClock, ChevronLeft, Forward } from 'lucide-react'
import { Card } from '@/components/ui/Card'
import { Button } from '@/components/ui/Button'
import { Select } from '@/components/ui/Select'
import { EmptyState } from '@/components/ui/EmptyState'
import { ErrorState } from '@/components/ui/ErrorState'
import { CardSkeleton } from '@/components/ui/Skeleton'
import { DecisionStatusBadge } from '@/components/ui/StatusBadge'
import { formatDateTime } from '@/lib/utils'
import type { DecisionStatus } from '@/types'
import { useDecisionAssignOptions, useMeetingDecisions } from '../../hooks'
import { AssignDecisionModal } from '../../components/decisions/AssignDecisionModal'

export default function MeetingDecisionsTab() {
  const navigate = useNavigate()
  const { data, isLoading, isError, refetch } = useMeetingDecisions()
  const options = useDecisionAssignOptions()
  const [committeeId, setCommitteeId] = useState('')
  const [assignFor, setAssignFor] = useState<{ committeeId: string; meetingId: string } | null>(null)

  const groups = useMemo(() => data ?? [], [data])
  const committees = useMemo(() => {
    const seen = new Map<string, string>()
    groups.forEach((g) => seen.set(g.committee_id, g.committee_name))
    return [...seen.entries()].map(([value, label]) => ({ value, label }))
  }, [groups])
  const visible = committeeId ? groups.filter((g) => g.committee_id === committeeId) : groups
  const assignable = new Set((options.data ?? []).filter((o) => o.targets.length > 0).map((o) => o.committee_id))

  if (isLoading) {
    return (
      <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
        {Array.from({ length: 4 }).map((_, i) => (
          <CardSkeleton key={i} />
        ))}
      </div>
    )
  }
  if (isError) return <ErrorState onRetry={() => refetch()} />
  if (groups.length === 0) {
    return (
      <EmptyState
        icon={<CalendarClock size={26} />}
        title="لا توجد قرارات من الاجتماعات بعد"
        description="القرارات اللي تنعمل داخل الاجتماعات تظهر هنا مجمّعة حسب الاجتماع"
      />
    )
  }

  return (
    <div className="flex flex-col gap-4">
      {committees.length > 1 && (
        <div className="w-full sm:w-72">
          <Select
            label="اللجنة"
            value={committeeId}
            placeholder="كل اللجان"
            onChange={(e) => setCommitteeId(e.target.value)}
            options={committees}
          />
        </div>
      )}

      <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
        {visible.map((g) => {
          const approvedCount = g.decisions.filter((d) => d.selectable).length
          return (
            <Card key={g.meeting_id} className="flex flex-col gap-3 p-4">
              <div className="flex items-start justify-between gap-2">
                <div className="min-w-0">
                  <h3 className="truncate text-sm font-bold text-text-primary">{g.meeting_title}</h3>
                  <p className="mt-0.5 text-xs text-text-muted">
                    {g.committee_name} · {formatDateTime(g.scheduled_at)}
                  </p>
                </div>
                {assignable.has(g.committee_id) && approvedCount > 0 && (
                  <Button
                    size="sm"
                    variant="ghost"
                    icon={<Forward size={14} />}
                    onClick={() => setAssignFor({ committeeId: g.committee_id, meetingId: g.meeting_id })}
                  >
                    إسناد
                  </Button>
                )}
              </div>
              <ul className="flex flex-col divide-y divide-border-default rounded-sm border border-border-default">
                {g.decisions.map((d) => (
                  <li key={d.decision_id}>
                    <button
                      type="button"
                      onClick={() => navigate(`/decisions/${d.decision_id}`)}
                      className="flex w-full items-center justify-between gap-2 px-3 py-2.5 text-start text-sm transition-colors hover:bg-bg-app"
                    >
                      <span className="min-w-0 flex-1 truncate font-medium text-text-primary">{d.title}</span>
                      <span className="flex shrink-0 items-center gap-2">
                        {d.awaiting_approval ? (
                          <span className="rounded-xs bg-warning-bg px-2 py-0.5 text-[11px] font-semibold text-warning">
                            بانتظار الاعتماد
                          </span>
                        ) : (
                          <DecisionStatusBadge status={d.status as DecisionStatus} />
                        )}
                        <ChevronLeft size={14} className="text-text-muted" />
                      </span>
                    </button>
                  </li>
                ))}
              </ul>
            </Card>
          )
        })}
      </div>

      <AssignDecisionModal
        open={!!assignFor}
        onClose={() => setAssignFor(null)}
        initialCommitteeId={assignFor?.committeeId}
        initialMeetingId={assignFor?.meetingId}
      />
    </div>
  )
}
