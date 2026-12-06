/**
 * الهدف: تبويب "القرارات المسندة" في صفحة القرارات (وحدة الحوكمة — DEC-ASG-FR-050/051).
 *
 * المسؤولية:
 * - "الوارد": القرارات المسندة لجهتي (بحالتها) + المعمّمة لي (وسم "للاطلاع").
 * - "الصادر": ما أسندته لجنتي.
 * - زر "إسناد قرار" لمن يقدر يسند من لجنة واحدة على الأقل.
 * - تبويب مستقل (standalone): يظهر حتى لمن ما يملك قرارات اللجان (مثل الرئيس التنفيذي).
 */
import { useMemo, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { ArrowLeft, Forward, Inbox, MessageSquare, Paperclip, Send } from 'lucide-react'
import { Button } from '@/components/ui/Button'
import { EmptyState } from '@/components/ui/EmptyState'
import { ErrorState } from '@/components/ui/ErrorState'
import { CardSkeleton } from '@/components/ui/Skeleton'
import { TaskStatusBadge } from '@/components/ui/StatusBadge'
import { cn, formatDate } from '@/lib/utils'
import { useDecisionAssignOptions, useDecisionAssignments, useMyDecisionShares } from '../../hooks'
import type { GovDecisionAssignment, GovShare } from '../../types'
import { AssignDecisionModal } from '../../components/decisions/AssignDecisionModal'
import { senderText } from '../../components/decisions/utils'

type Side = 'incoming' | 'outgoing'
type Row = { kind: 'assignment'; item: GovDecisionAssignment } | { kind: 'share'; item: GovShare }

export default function AssignedDecisionsTab() {
  const navigate = useNavigate()
  const assignments = useDecisionAssignments()
  const shares = useMyDecisionShares()
  const options = useDecisionAssignOptions()
  const [side, setSide] = useState<Side | null>(null)
  const [assignOpen, setAssignOpen] = useState(false)

  const rows = useMemo(() => {
    const list = assignments.data ?? []
    const incoming: Row[] = [
      ...list.filter((a) => a.my_side === 'incoming').map((item) => ({ kind: 'assignment' as const, item })),
      ...(shares.data ?? []).map((item) => ({ kind: 'share' as const, item })),
    ].sort((a, b) => b.item.created_at.localeCompare(a.item.created_at))
    const outgoing: Row[] = list.filter((a) => a.my_side === 'outgoing').map((item) => ({ kind: 'assignment' as const, item }))
    return { incoming, outgoing }
  }, [assignments.data, shares.data])

  const canAssign = (options.data ?? []).some((o) => o.targets.length > 0)
  const activeSide: Side = side ?? (rows.incoming.length === 0 && rows.outgoing.length > 0 ? 'outgoing' : 'incoming')
  const visible = rows[activeSide]

  if (assignments.isLoading || shares.isLoading) {
    return (
      <div className="flex flex-col gap-3">
        {Array.from({ length: 3 }).map((_, i) => (
          <CardSkeleton key={i} />
        ))}
      </div>
    )
  }
  if (assignments.isError || shares.isError) {
    return <ErrorState onRetry={() => (assignments.refetch(), shares.refetch())} />
  }

  return (
    <div className="flex flex-col gap-4">
      <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
        <div role="tablist" aria-label="اتجاه القرارات المسندة" className="inline-flex w-fit items-center gap-0.5 rounded-sm border border-border-default bg-bg-surface p-0.5">
          {(['incoming', 'outgoing'] as const).map((s) => (
            <button
              key={s}
              type="button"
              role="tab"
              aria-selected={activeSide === s}
              onClick={() => setSide(s)}
              className={cn(
                'flex items-center gap-1.5 rounded-xs px-3 py-1.5 text-xs font-semibold transition-colors',
                activeSide === s ? 'bg-info text-white' : 'text-text-muted hover:text-text-primary',
              )}
            >
              {s === 'incoming' ? <Inbox size={13} /> : <Send size={13} />}
              {s === 'incoming' ? 'الوارد' : 'الصادر'} ({rows[s].length})
            </button>
          ))}
        </div>
        {canAssign && (
          <Button icon={<Forward size={16} />} onClick={() => setAssignOpen(true)}>
            إسناد قرار
          </Button>
        )}
      </div>

      {visible.length === 0 ? (
        <EmptyState
          icon={<Forward size={26} />}
          title={activeSide === 'incoming' ? 'ما وصلك أي قرار مسند' : 'ما أسندت لجانك أي قرار بعد'}
          description={
            activeSide === 'incoming'
              ? 'القرارات المسندة لجهتك والمعمّمة لك تظهر هنا'
              : canAssign
                ? 'استخدمي "إسناد قرار" لإرسال قرار لجهة أو أكثر'
                : undefined
          }
        />
      ) : (
        <ul className="flex flex-col gap-2">
          {visible.map((row) =>
            row.kind === 'assignment' ? (
              <li key={row.item.assignment_id}>
                <AssignmentRow item={row.item} onOpen={() => navigate(`/decisions/assigned/${row.item.assignment_id}`)} />
              </li>
            ) : (
              <li key={row.item.share_id}>
                <ShareRow item={row.item} onOpen={() => navigate(`/decisions/${row.item.decision.decision_id}`)} />
              </li>
            ),
          )}
        </ul>
      )}

      <AssignDecisionModal open={assignOpen} onClose={() => setAssignOpen(false)} />
    </div>
  )
}

function AssignmentRow({ item, onOpen }: { item: GovDecisionAssignment; onOpen: () => void }) {
  return (
    <button
      type="button"
      onClick={onOpen}
      className="flex w-full flex-col gap-2 rounded-sm border border-border-default border-r-4 border-r-info bg-bg-surface p-3 text-start transition-colors hover:bg-bg-app sm:flex-row sm:items-center sm:justify-between"
    >
      <span className="flex min-w-0 flex-col gap-1">
        <span className="truncate text-sm font-semibold text-text-primary">{item.decision.title}</span>
        <span className="flex flex-wrap items-center gap-1 text-xs text-text-muted">
          <span className="rounded-xs bg-info-bg px-1.5 py-0.5 font-semibold text-info">من: {item.from_entity.name_ar}</span>
          {item.sender && (
            <span className="text-text-secondary">{senderText(item.sender_role, item.sender.full_name)}</span>
          )}
          <ArrowLeft size={12} />
          <span>
            إلى: <b className="text-text-secondary">{item.to_entity.name_ar}</b>
          </span>
        </span>
      </span>
      <span className="flex shrink-0 items-center gap-3 text-xs text-text-muted">
        <TaskStatusBadge status={item.status} />
        {item.replies_count > 0 && (
          <span className="flex items-center gap-1">
            <MessageSquare size={12} /> {item.replies_count}
          </span>
        )}
        {item.attachments_count > 0 && (
          <span className="flex items-center gap-1">
            <Paperclip size={12} /> {item.attachments_count}
          </span>
        )}
        {formatDate(item.created_at)}
      </span>
    </button>
  )
}

function ShareRow({ item, onOpen }: { item: GovShare; onOpen: () => void }) {
  return (
    <button
      type="button"
      onClick={onOpen}
      className="flex w-full flex-col gap-2 rounded-sm border border-border-default border-r-4 border-r-neutral-border bg-bg-surface p-3 text-start transition-colors hover:bg-bg-app sm:flex-row sm:items-center sm:justify-between"
    >
      <span className="flex min-w-0 flex-col gap-1">
        <span className="truncate text-sm font-semibold text-text-primary">{item.decision.title}</span>
        <span className="text-xs text-text-muted">
          {item.decision.committee_name}
          {item.shared_by && ` — عمّمه ${item.shared_by.full_name}`}
        </span>
      </span>
      <span className="flex shrink-0 items-center gap-3 text-xs text-text-muted">
        <span className="rounded-xs bg-neutral-bg px-2 py-0.5 font-semibold text-neutral">للاطلاع</span>
        {formatDate(item.created_at)}
      </span>
    </button>
  )
}
