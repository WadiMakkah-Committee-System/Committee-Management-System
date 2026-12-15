/**
 * الهدف: نافذة "إسناد قرار" (وحدة الحوكمة — DEC-ASG-FR-020..027).
 *
 * المسؤولية:
 * - طريقتان: "قرارات الاجتماع" (أختار الاجتماع ثم قراراته كـ checkbox) أو "قرار جديد"
 *   (اسم القرار وتاريخين اختياريين — ينحفظ قرارًا نهائيًا معتمدًا في اللجنة ثم يُسند).
 * - من صفحة القرار (preset): القرار مختار مسبقًا، ويختار الجهات بس.
 * - جهة أو أكثر، وملاحظة ومرفقات اختيارية تظهر في كل الإسنادات الناتجة.
 *
 * المدخلات (Props): open/onClose، preset (قرار من صفحة القرار)، initialCommitteeId/initialMeetingId.
 * التأثيرات الجانبية: POST /governance/decision-assignments (multipart) ثم تحديث القوائم.
 * الأمان: الخيارات من الخادم، والخادم يفحص الصلاحية والمسار والاعتماد لكل قرار.
 */
import { useEffect, useMemo, useState, type FormEvent } from 'react'
import { CalendarClock, FilePlus2, Forward } from 'lucide-react'
import { Modal } from '@/components/ui/Modal'
import { Select } from '@/components/ui/Select'
import { Input } from '@/components/ui/Input'
import { Textarea } from '@/components/ui/Textarea'
import { DateField } from '@/components/ui/DateField'
import { Button } from '@/components/ui/Button'
import { Spinner } from '@/components/ui/Spinner'
import { useToast } from '@/components/ui/Toast'
import { cn, extractErrorMessage, formatDate } from '@/lib/utils'
import { useCreateDecisionAssignments, useDecisionAssignOptions, useMeetingDecisions } from '../../hooks'
import { GOV_DECISION_LIMITS, type GovEntityBrief } from '../../types'
import { FilePicker, TargetChecklist } from './shared'

export interface AssignPreset {
  decisionId: string
  decisionTitle: string
  committeeId: string
  /** الجهات المتبقية لهذا القرار (من لوحة صفحة القرار). */
  targets: GovEntityBrief[]
}

interface Props {
  open: boolean
  onClose: () => void
  preset?: AssignPreset | null
  initialCommitteeId?: string
  initialMeetingId?: string
}

type Mode = 'meeting' | 'new'

export function AssignDecisionModal({ open, onClose, preset, initialCommitteeId, initialMeetingId }: Props) {
  const { showToast } = useToast()
  const options = useDecisionAssignOptions()
  const create = useCreateDecisionAssignments()

  const [committeeId, setCommitteeId] = useState('')
  const [mode, setMode] = useState<Mode>('meeting')
  const [meetingId, setMeetingId] = useState('')
  const [decisionIds, setDecisionIds] = useState<Set<string>>(new Set())
  const [title, setTitle] = useState('')
  const [startDate, setStartDate] = useState('')
  const [endDate, setEndDate] = useState('')
  const [targetIds, setTargetIds] = useState<Set<string>>(new Set())
  const [note, setNote] = useState('')
  const [files, setFiles] = useState<File[]>([])
  const [error, setError] = useState<string | null>(null)

  const committees = useMemo(() => options.data ?? [], [options.data])
  const committee = committees.find((c) => c.committee_id === (preset?.committeeId ?? committeeId))
  const targets = preset ? preset.targets : (committee?.targets ?? [])
  const meetings = useMeetingDecisions(committeeId || undefined, open && !preset && mode === 'meeting' && !!committeeId)
  const meetingGroup = meetings.data?.find((g) => g.meeting_id === meetingId)

  useEffect(() => {
    if (!open) return
    const firstCommittee = initialCommitteeId ?? (committees.length === 1 ? committees[0].committee_id : '')
    setCommitteeId(preset?.committeeId ?? firstCommittee)
    setMode('meeting')
    setMeetingId(initialMeetingId ?? '')
    setDecisionIds(new Set())
    setTitle('')
    setStartDate('')
    setEndDate('')
    setTargetIds(new Set())
    setNote('')
    setFiles([])
    setError(null)
    // committees.length: لما توصل الخيارات بعد فتح النافذة نختار اللجنة الوحيدة تلقائيًا.
  }, [open, preset, initialCommitteeId, initialMeetingId, committees.length]) // eslint-disable-line react-hooks/exhaustive-deps

  function toggle(set: Set<string>, id: string, apply: (s: Set<string>) => void) {
    const next = new Set(set)
    if (next.has(id)) next.delete(id)
    else next.add(id)
    apply(next)
    setError(null)
  }

  const pairCount = (preset ? 1 : mode === 'new' ? 1 : decisionIds.size) * targetIds.size

  function handleSubmit(e: FormEvent) {
    e.preventDefault()
    const cid = preset?.committeeId ?? committeeId
    if (!cid) return setError('يُرجى اختيار اللجنة')
    if (!preset && mode === 'meeting' && decisionIds.size === 0) return setError('يُرجى اختيار قرار واحد على الأقل')
    if (!preset && mode === 'new' && title.trim().length < 2) return setError('يُرجى كتابة اسم القرار')
    if (startDate && endDate && endDate < startDate) return setError('تاريخ النهاية يجب أن يكون بعد تاريخ البداية أو يساويه')
    if (targetIds.size === 0) return setError('يُرجى اختيار جهة واحدة على الأقل')

    const isNew = !preset && mode === 'new'
    create.mutate(
      {
        payload: {
          committee_id: cid,
          mode: isNew ? 'new' : 'existing',
          decision_ids: isNew ? undefined : preset ? [preset.decisionId] : [...decisionIds],
          new_decision: isNew ? { title: title.trim(), start_date: startDate || null, end_date: endDate || null } : undefined,
          to_entity_ids: [...targetIds],
          note: note.trim() || null,
        },
        files,
      },
      {
        onSuccess: (result) => {
          const skipped = result.skipped ? ` — وتم تخطّي ${result.skipped} مُسند مسبقًا` : ''
          showToast(`تم إسناد القرار (${result.created.length} إسناد)${skipped}`, 'success')
          onClose()
        },
        onError: (err) => setError(extractErrorMessage(err)),
      },
    )
  }

  return (
    <Modal
      open={open}
      onClose={onClose}
      title="إسناد قرار"
      description="القرار المسند نهائي — الجهة تتابعه وترد عليه بدون تصويت"
      size="lg"
      footer={
        <>
          <Button variant="ghost" onClick={onClose} disabled={create.isPending}>
            إلغاء
          </Button>
          <Button form="gov-assign-decision" type="submit" loading={create.isPending} icon={<Forward size={16} />}>
            إسناد{pairCount > 1 ? ` (${pairCount})` : ''}
          </Button>
        </>
      }
    >
      {options.isLoading ? (
        <div className="flex justify-center py-8">
          <Spinner />
        </div>
      ) : (
        <form id="gov-assign-decision" onSubmit={handleSubmit} className="flex flex-col gap-4">
          {preset ? (
            <div className="rounded-sm border border-border-default bg-bg-app px-3 py-2 text-sm">
              <p className="text-[11px] text-text-muted">القرار</p>
              <p className="font-semibold text-text-primary">{preset.decisionTitle}</p>
            </div>
          ) : (
            <>
              {committees.length > 1 && (
                <Select
                  label="من (اللجنة)"
                  required
                  value={committeeId}
                  placeholder="اختر..."
                  onChange={(e) => {
                    setCommitteeId(e.target.value)
                    setMeetingId('')
                    setDecisionIds(new Set())
                    setTargetIds(new Set())
                  }}
                  options={committees.map((c) => ({ value: c.committee_id, label: c.committee_name }))}
                />
              )}
              <div role="tablist" aria-label="طريقة الإسناد" className="grid grid-cols-2 gap-1 rounded-sm border border-border-default p-1">
                {(
                  [
                    { key: 'meeting', label: 'قرارات الاجتماع', icon: CalendarClock, enabled: true },
                    { key: 'new', label: 'قرار جديد', icon: FilePlus2, enabled: !!committee?.can_create_new },
                  ] as const
                ).map((m) => (
                  <button
                    key={m.key}
                    type="button"
                    role="tab"
                    aria-selected={mode === m.key}
                    disabled={!m.enabled}
                    title={m.enabled ? undefined : 'تحتاج صلاحية إنشاء القرار واعتماده في هذه اللجنة'}
                    onClick={() => {
                      setMode(m.key)
                      setError(null)
                    }}
                    className={cn(
                      'flex items-center justify-center gap-1.5 rounded-xs px-3 py-2 text-sm font-semibold transition-colors disabled:cursor-not-allowed disabled:opacity-40',
                      mode === m.key ? 'bg-brand-primary text-white' : 'text-text-muted hover:bg-bg-app hover:text-text-primary',
                    )}
                  >
                    <m.icon size={15} /> {m.label}
                  </button>
                ))}
              </div>

              {mode === 'meeting' ? (
                <div className="flex flex-col gap-3">
                  <Select
                    label="الاجتماع"
                    required
                    value={meetingId}
                    disabled={!committeeId || meetings.isLoading}
                    placeholder={meetings.isLoading ? 'جاري التحميل...' : 'اختر الاجتماع...'}
                    onChange={(e) => {
                      setMeetingId(e.target.value)
                      setDecisionIds(new Set())
                    }}
                    options={(meetings.data ?? []).map((g) => ({
                      value: g.meeting_id,
                      label: `${g.meeting_title} — ${formatDate(g.scheduled_at)}`,
                    }))}
                  />
                  {committeeId && !meetings.isLoading && (meetings.data ?? []).length === 0 && (
                    <p className="rounded-sm bg-bg-app px-3 py-2 text-xs text-text-muted">لا توجد قرارات من اجتماعات لهذه اللجنة بعد.</p>
                  )}
                  {meetingGroup && (
                    <fieldset className="flex flex-col gap-1.5">
                      <legend className="mb-1 text-sm font-medium text-text-primary">
                        قرارات الاجتماع<span className="text-danger"> *</span>
                      </legend>
                      {meetingGroup.decisions.map((d) => (
                        <label
                          key={d.decision_id}
                          className={cn(
                            'flex items-center gap-2 rounded-sm border px-3 py-2 text-sm',
                            d.selectable ? 'cursor-pointer border-border-default hover:bg-bg-app' : 'cursor-not-allowed border-border-default opacity-50',
                          )}
                        >
                          <input
                            type="checkbox"
                            className="accent-brand-primary"
                            disabled={!d.selectable}
                            checked={decisionIds.has(d.decision_id)}
                            onChange={() => toggle(decisionIds, d.decision_id, setDecisionIds)}
                          />
                          <span className="min-w-0 flex-1 truncate">{d.title}</span>
                          {!d.selectable && (
                            <span className="shrink-0 text-[11px] text-text-muted">
                              {d.awaiting_approval ? 'بانتظار الاعتماد' : 'غير معتمد'}
                            </span>
                          )}
                        </label>
                      ))}
                    </fieldset>
                  )}
                </div>
              ) : (
                <div className="flex flex-col gap-3">
                  <Input label="اسم القرار" required value={title} maxLength={255} onChange={(e) => setTitle(e.target.value)} />
                  <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
                    <DateField label="تاريخ بداية التنفيذ (اختياري)" value={startDate} onChange={setStartDate} />
                    <DateField label="تاريخ نهاية التنفيذ (اختياري)" value={endDate} onChange={setEndDate} min={startDate || undefined} />
                  </div>
                  <p className="text-[11px] text-text-muted">يُحفظ قرارًا نهائيًا معتمدًا في قائمة قرارات اللجنة، ويُرسل إشعار به إلى أعضائها.</p>
                </div>
              )}
            </>
          )}

          <TargetChecklist targets={targets} selected={targetIds} onToggle={(id) => toggle(targetIds, id, setTargetIds)} />
          <Textarea
            label="ملاحظة الإسناد (اختياري)"
            rows={2}
            maxLength={GOV_DECISION_LIMITS.note}
            value={note}
            onChange={(e) => setNote(e.target.value)}
          />
          <FilePicker files={files} onChange={setFiles} />
          {error && (
            <p className="rounded-sm border border-danger-border/30 bg-danger-bg px-3 py-2 text-sm font-medium text-danger">{error}</p>
          )}
        </form>
      )}
    </Modal>
  )
}
