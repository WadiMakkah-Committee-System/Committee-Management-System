/**
 * الهدف: قسم "القرارات المسندة" داخل صفحة القرارات (فتحة decisions.list.top) —
 * إسناد القرارات (g0004).
 *
 * المسؤولية:
 * - "الوارد": القرارات المسندة لجهتي (بحالتها) + المعمّمة لي (وسم "للاطلاع").
 * - "الصادر": ما أسندته لجنتي.
 * - زر "إسناد قرار" لمن يقدر يسند من لجنة واحدة على الأقل.
 *
 * تعديل 2026-12-08 (طلب لجين): كان هذا القسم تبويبًا مستقلًا منفصلًا
 * (decisions.page pageTabs) بنفس فكرة "standalone" — الآن أصبح فتحة
 * (Slot) مضمّنة أعلى صفحة القرارات تمامًا، بنفس البنية والمنطق المستخدَمين
 * في "مهام الجهات" (EntityTasksSection — tasks.list.top):
 * - نفس تصميم البطاقة (شريط أزرق + أيقونة + عنوان ووصف + تبويب وارد/صادر).
 * - يختفي كليًا إن لم تكن لدى المستخدم قرارات مسندة ولا صلاحية إسناد —
 *   فتبقى صفحة القرارات كما هي تمامًا لبقية المستخدمين (بدل تبويب فارغ).
 * - صندوق بحث صفحة القرارات يفلتر هذا القسم أيضًا (نفس إصلاح بلاغ مهام
 *   الجهات — contains غير حساس لحالة الأحرف على عنوان القرار).
 *
 * تعديل 2026-12-15 (طلب صاحبة المشروع): القسم يظهر بس لمن له علاقة بالإسناد:
 * - يقدر يسند فعلًا (لجنته معرّفة كجهة ولها مسار نشط يسمح بالقرارات)،
 * - أو جهة مستلمة (feature_flags.decisions_inbox)،
 * - أو عنده قرارات مسندة أو معمّمة.
 *   (كان يظهر لأي رئيس أو أمين لجنة حتى لو لجنته مو جهة.)
 * و"الصادر" يظهر بس لمن يقدر يسند أو عنده صادر سابق؛ غيرهم يشوف "الوارد" بلا تبديل.
 */
import { useMemo, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { ArrowLeft, Forward, Inbox, MessageSquare, Paperclip, Send } from 'lucide-react'
import { Card } from '@/components/ui/Card'
import { Button } from '@/components/ui/Button'
import { EmptyState } from '@/components/ui/EmptyState'
import { TaskStatusBadge } from '@/components/ui/StatusBadge'
import { cn, formatDate } from '@/lib/utils'
import { useAuthStore } from '@/store/authStore'
import { useDecisionAssignOptions, useDecisionAssignments, useMyDecisionShares } from '../../hooks'
import type { GovDecisionAssignment, GovShare } from '../../types'
import { AssignDecisionModal } from '../../components/decisions/AssignDecisionModal'
import { senderText } from '../../components/decisions/utils'

type Side = 'incoming' | 'outgoing'
type Row = { kind: 'assignment'; item: GovDecisionAssignment } | { kind: 'share'; item: GovShare }

interface Props {
  /** يصل عبر Slot من DecisionsPage.tsx — نفس نمط EntityTasksSection. */
  context?: { search?: string }
}

export default function AssignedDecisionsTab({ context }: Props) {
  const navigate = useNavigate()
  const isRecipient = useAuthStore((s) => !!s.user?.feature_flags?.decisions_inbox)
  // بلاغ لجين 2026-12-13: نفس polling مهام الجهات بالضبط.
  const assignments = useDecisionAssignments({ refetchIntervalMs: 5_000 })
  const shares = useMyDecisionShares()
  const options = useDecisionAssignOptions()
  const [side, setSide] = useState<Side | null>(null)
  const [assignOpen, setAssignOpen] = useState(false)

  const search = context?.search?.trim().toLowerCase() ?? ''
  const rows = useMemo(() => {
    const matches = (title: string) => !search || title.toLowerCase().includes(search)
    const list = (assignments.data ?? []).filter((a) => matches(a.decision.title))
    const incoming: Row[] = [
      ...list.filter((a) => a.my_side === 'incoming').map((item) => ({ kind: 'assignment' as const, item })),
      ...(shares.data ?? [])
        .filter((s) => matches(s.decision.title))
        .map((item) => ({ kind: 'share' as const, item })),
    ].sort((a, b) => b.item.created_at.localeCompare(a.item.created_at))
    const outgoing: Row[] = list.filter((a) => a.my_side === 'outgoing').map((item) => ({ kind: 'assignment' as const, item }))
    return { incoming, outgoing }
  }, [assignments.data, shares.data, search])

  const optionsData = options.data ?? []
  const canAssign = optionsData.some((o) => o.targets.length > 0)
  const hasOutgoing = (assignments.data ?? []).some((a) => a.my_side === 'outgoing')
  const showOutgoing = canAssign || hasOutgoing
  const sides: Side[] = showOutgoing ? ['incoming', 'outgoing'] : ['incoming']
  const preferred: Side = rows.incoming.length === 0 && rows.outgoing.length > 0 ? 'outgoing' : 'incoming'
  const activeSide: Side = side && sides.includes(side) ? side : sides.includes(preferred) ? preferred : 'incoming'
  const visible = rows[activeSide]

  if (assignments.isLoading || shares.isLoading || options.isLoading) return null
  const totalAssignments = (assignments.data ?? []).length + (shares.data ?? []).length
  if (totalAssignments === 0 && !canAssign && !isRecipient) return null

  return (
    <Card className="flex flex-col gap-4 border-info/30 p-4">
      <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
        <div className="flex items-center gap-2">
          <span className="flex size-9 items-center justify-center rounded-sm bg-info-bg text-info">
            <Forward size={18} />
          </span>
          <div>
            <h2 className="text-base font-bold text-text-primary">القرارات المسندة</h2>
            <p className="text-xs text-text-muted">قرارات مسندة ومعمَّمة بين اللجان والجهات — يطّلع عليها كل الأعضاء ويتابعها المسؤول</p>
          </div>
        </div>
        <div className="flex items-center gap-2">
          {sides.length > 1 && (
          <div role="tablist" aria-label="اتجاه القرارات المسندة" className="inline-flex items-center gap-0.5 rounded-sm border border-border-default bg-bg-surface p-0.5">
            {sides.map((s) => (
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
          )}
          {canAssign && (
            <Button size="sm" icon={<Send size={14} />} onClick={() => setAssignOpen(true)}>
              إسناد قرار
            </Button>
          )}
        </div>
      </div>

      {assignments.isError || shares.isError ? (
        <p className="text-sm text-danger">تعذّر تحميل القرارات المسندة</p>
      ) : visible.length === 0 ? (
        <EmptyState
          icon={<Forward size={26} />}
          title={search ? 'لا توجد نتائج مطابقة' : activeSide === 'incoming' ? 'ما وصلك أي قرار مسند' : 'لم تُسند لجانك أي قرار حتى الآن'}
          description={
            search
              ? 'جرّب كلمات بحث مختلفة'
              : activeSide === 'incoming'
                ? 'القرارات المسندة لجهتك والمعمّمة لك تظهر هنا'
                : canAssign
                  ? 'استخدم "إسناد قرار" لإرسال قرار إلى جهة أو أكثر'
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
    </Card>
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
