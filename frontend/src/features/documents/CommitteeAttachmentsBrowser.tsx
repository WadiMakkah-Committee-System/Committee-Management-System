import { useMemo, useState } from 'react'
import { motion } from 'framer-motion'
import {
  CalendarDays,
  ChevronLeft,
  ClipboardList,
  Download,
  Eye,
  FileText,
  FolderOpen,
  Gavel,
  ListTodo,
  Paperclip,
  ScrollText,
  Users2,
} from 'lucide-react'
import { Card } from '@/components/ui/Card'
import { DecisionStatusBadge, TaskStatusBadge } from '@/components/ui/StatusBadge'
import { EmptyState } from '@/components/ui/EmptyState'
import { ErrorState } from '@/components/ui/ErrorState'
import { CardSkeleton } from '@/components/ui/Skeleton'
import { Spinner } from '@/components/ui/Spinner'
import { useToast } from '@/components/ui/Toast'
import { fetchDecisionAttachmentBlob } from '@/api/decisions'
import { fetchTaskAttachmentBlob } from '@/api/tasks'
import { fetchMeetingAttachmentBlob } from '@/api/meetings'
import { fetchMinutesPdfBlob } from '@/api/committeeAttachments'
import { useFilePreview } from '@/hooks/useFilePreview'
import {
  useAttachmentCommitteeDecisions,
  useAttachmentCommitteeGovTasks,
  useAttachmentCommitteeMeetings,
  useAttachmentCommitteeTasks,
  useAttachmentCommittees,
  useAttachmentMeetingBundle,
  useDownloadMinutesPdf,
} from '@/hooks/useCommitteeAttachments'
import { useDecisionAttachments } from '@/hooks/useDecisions'
import { useDownloadMeetingAttachment, useOpenMeetingAttachment } from '@/hooks/useMeetings'
import { useTaskAttachments } from '@/hooks/useTasks'
import { fetchGovTaskAttachmentBlob } from '@/modules/governance/api'
import { useGovTask } from '@/modules/governance/hooks'
import { cardToneClass, cn, extractErrorMessage, formatDate, formatDateTime, formatFileSize } from '@/lib/utils'
import type {
  CommitteeAttachmentsBundleFile,
  CommitteeAttachmentsCommittee,
  CommitteeAttachmentsDecision,
  CommitteeAttachmentsMeeting,
  CommitteeAttachmentsTask,
  DecisionAttachment,
  MeetingMinutesStage,
  TaskAttachment,
} from '@/types'

/**
 * مهمة بقسم "مهام" بصفحة الوثائق > مرفقات اللجنة — قد تكون مهمة نواة
 * عادية (kind='task') أو مهمة جهة بوحدة الحوكمة (kind='gov_task')، بعد
 * الدمج المطلوب من لجين 2026-12 ("مع بعض مو قسم جديد"). الحقول نفسها
 * مطابقة لـCommitteeAttachmentsTask في الحالتين — kind فقط يحدد مصدر
 * المرفقات بالمستوى التالي (TaskBundleLevel).
 */
type CommitteeAttachmentsAnyTask = CommitteeAttachmentsTask & { kind: 'task' | 'gov_task' }

type Section = 'meetings' | 'tasks' | 'decisions'

const SECTION_LABELS: Record<Section, string> = {
  meetings: 'مرفقات الاجتماعات',
  tasks: 'مرفقات المهام',
  decisions: 'مرفقات القرارات',
}

const MINUTES_STAGE_LABELS: Record<MeetingMinutesStage, string> = {
  none: 'لم يبدأ',
  preparing: 'قيد الإعداد',
  review: 'المراجعة',
  approval: 'الاعتماد',
  signature: 'التوقيع الإلكتروني',
  completed: 'مكتمل',
}

/**
 * الهدف:
 * تصنيف "مرفقات اللجنة" بصفحة الوثائق (طلب لاما 2026-11-01، ووسّعته طلب
 * لجين 2026-11-02): تصفّح هرمي لجنة ← قسم (اجتماعات/مهام/قرارات) ←
 * عنصر ← مرفقاته (+ محضر الاجتماع لقسم الاجتماعات).
 *
 * الأداء (شرط لجين الصريح، نفس شرط لاما الأصلي بالضبط: "لا تجيب بيانات
 * أنا لسه ما طلبتها"): كل مستوى يجلب بياناته فقط لما يُفتح —
 * - فتح التصنيف: طلب اللجان فقط.
 * - اختيار لجنة: لا طلب إطلاقًا (الأقسام ثابتة بالواجهة).
 * - فتح قسم: أسماء عناصره فقط (اجتماعات/مهام/قرارات — عمود العنوان
 *   والحالة/الموعد فقط، بلا مرفقات).
 * - اختيار عنصر: مرفقاته فقط — ونفس نقاط GET /tasks/{id}/attachments و
 *   /decisions/{id}/attachments الموجودتين أصلًا لصفحتي تفاصيل المهمة/
 *   القرار (لا نقطة جديدة لمستوى المرفقات نفسه).
 * الرجوع بالمسار (breadcrumb) يعيد استخدام الكاش (staleTime دقيقة) بلا طلب جديد.
 */
export function CommitteeAttachmentsBrowser() {
  const [committee, setCommittee] = useState<CommitteeAttachmentsCommittee | null>(null)
  const [section, setSection] = useState<Section | null>(null)
  const [meeting, setMeeting] = useState<CommitteeAttachmentsMeeting | null>(null)
  const [task, setTask] = useState<CommitteeAttachmentsAnyTask | null>(null)
  const [decision, setDecision] = useState<CommitteeAttachmentsDecision | null>(null)

  function resetToCommittee() {
    setCommittee(null)
    setSection(null)
    setMeeting(null)
    setTask(null)
    setDecision(null)
  }

  function resetToSection() {
    setSection(null)
    setMeeting(null)
    setTask(null)
    setDecision(null)
  }

  const selectedItemTitle = meeting?.title ?? task?.title ?? decision?.title ?? null

  const crumbs: { label: string; onClick?: () => void }[] = [
    { label: 'اللجان', onClick: committee ? resetToCommittee : undefined },
  ]
  if (committee) {
    crumbs.push({ label: committee.name, onClick: section ? resetToSection : undefined })
  }
  if (section) {
    crumbs.push({
      label: SECTION_LABELS[section],
      onClick: selectedItemTitle
        ? () => {
            setMeeting(null)
            setTask(null)
            setDecision(null)
          }
        : undefined,
    })
  }
  if (selectedItemTitle) crumbs.push({ label: selectedItemTitle })

  return (
    <div className="flex flex-col gap-4">
      <nav aria-label="مسار مرفقات اللجنة" className="flex flex-wrap items-center gap-1 text-sm">
        {crumbs.map((crumb, i) => (
          <span key={i} className="flex items-center gap-1">
            {i > 0 && <ChevronLeft size={14} className="text-text-muted" />}
            {crumb.onClick ? (
              <button
                type="button"
                onClick={crumb.onClick}
                className="rounded-xs px-1 font-semibold text-brand-primary hover:underline"
              >
                {crumb.label}
              </button>
            ) : (
              <span className="px-1 font-semibold text-text-primary">{crumb.label}</span>
            )}
          </span>
        ))}
      </nav>

      {!committee ? (
        <CommitteesLevel onSelect={setCommittee} />
      ) : !section ? (
        <SectionsLevel onSelect={setSection} />
      ) : section === 'meetings' ? (
        !meeting ? (
          <MeetingsLevel committeeId={committee.committee_id} onSelect={setMeeting} />
        ) : (
          <MeetingLevel meetingId={meeting.meeting_id} />
        )
      ) : section === 'tasks' ? (
        !task ? (
          <TasksLevel committeeId={committee.committee_id} onSelect={setTask} />
        ) : (
          <TaskBundleLevel task={task} />
        )
      ) : !decision ? (
        <DecisionsLevel committeeId={committee.committee_id} onSelect={setDecision} />
      ) : (
        <DecisionBundleLevel decisionId={decision.decision_id} />
      )}
    </div>
  )
}

function LevelGrid({ children }: { children: React.ReactNode }) {
  return <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-3">{children}</div>
}

function LevelSkeleton() {
  return (
    <LevelGrid>
      {Array.from({ length: 3 }).map((_, i) => (
        <CardSkeleton key={i} />
      ))}
    </LevelGrid>
  )
}

function FolderCard({
  index,
  icon,
  title,
  subtitle,
  badge,
  onClick,
}: {
  index: number
  icon: React.ReactNode
  title: string
  subtitle?: string
  badge?: React.ReactNode
  onClick: () => void
}) {
  return (
    <motion.div
      initial={{ opacity: 0, y: 10 }}
      animate={{ opacity: 1, y: 0 }}
      transition={{ duration: 0.2, delay: Math.min(index * 0.03, 0.3) }}
    >
      <Card interactive onClick={onClick} className={cn('flex h-full items-center gap-3', cardToneClass(index))}>
        <div className="flex h-10 w-10 shrink-0 items-center justify-center rounded-sm bg-brand-primary/10 text-brand-primary">
          {icon}
        </div>
        <div className="min-w-0 flex-1">
          <h3 className="truncate text-sm font-semibold text-text-primary">{title}</h3>
          {subtitle && <p className="mt-0.5 text-xs text-text-muted">{subtitle}</p>}
        </div>
        {badge}
        <ChevronLeft size={16} className="shrink-0 text-text-muted" />
      </Card>
    </motion.div>
  )
}

function CommitteesLevel({ onSelect }: { onSelect: (c: CommitteeAttachmentsCommittee) => void }) {
  const { data, isLoading, isError, refetch } = useAttachmentCommittees(true)
  const groups = useMemo(
    () => ({
      active: (data ?? []).filter((c) => !c.is_ended),
      ended: (data ?? []).filter((c) => c.is_ended),
    }),
    [data],
  )

  if (isLoading) return <LevelSkeleton />
  if (isError) return <ErrorState onRetry={() => refetch()} />
  if (!data || data.length === 0) {
    return (
      <EmptyState icon={<Users2 size={26} />} title="لا توجد لجان" description="تظهر هنا اللجان التي أنت عضو فيها" />
    )
  }

  return (
    <div className="flex flex-col gap-6">
      {(
        [
          ['active', 'لجان جارية'],
          ['ended', 'لجان منتهية'],
        ] as const
      ).map(([key, label]) =>
        groups[key].length === 0 ? null : (
          <section key={key} className="flex flex-col gap-3">
            <h2 className="text-sm font-bold text-text-secondary">
              {label} <span className="font-normal text-text-muted">({groups[key].length})</span>
            </h2>
            <LevelGrid>
              {groups[key].map((c, i) => (
                <FolderCard
                  key={c.committee_id}
                  index={i}
                  icon={<Users2 size={18} />}
                  title={c.name}
                  subtitle={c.end_date ? `${c.is_ended ? 'انتهت' : 'تنتهي'} ${formatDate(c.end_date)}` : 'لجنة دائمة'}
                  badge={
                    <span
                      className={cn(
                        'shrink-0 rounded-xs px-1.5 py-0.5 text-[11px] font-semibold',
                        c.is_ended ? 'bg-bg-elevated text-text-muted' : 'bg-success-bg text-success',
                      )}
                    >
                      {c.is_ended ? 'منتهية' : 'جارية'}
                    </span>
                  }
                  onClick={() => onSelect(c)}
                />
              ))}
            </LevelGrid>
          </section>
        ),
      )}
    </div>
  )
}

function SectionsLevel({ onSelect }: { onSelect: (s: Section) => void }) {
  return (
    <LevelGrid>
      <FolderCard
        index={0}
        icon={<CalendarDays size={18} />}
        title="مرفقات الاجتماعات"
        subtitle="ملفات الاجتماعات ومحاضرها"
        onClick={() => onSelect('meetings')}
      />
      <FolderCard
        index={1}
        icon={<ClipboardList size={18} />}
        title="مرفقات المهام"
        subtitle="ملفات مهام اللجنة"
        onClick={() => onSelect('tasks')}
      />
      <FolderCard
        index={2}
        icon={<Gavel size={18} />}
        title="مرفقات القرارات"
        subtitle="ملفات قرارات اللجنة"
        onClick={() => onSelect('decisions')}
      />
    </LevelGrid>
  )
}

function MeetingsLevel({
  committeeId,
  onSelect,
}: {
  committeeId: string
  onSelect: (m: CommitteeAttachmentsMeeting) => void
}) {
  const { data, isLoading, isError, refetch } = useAttachmentCommitteeMeetings(committeeId)
  if (isLoading) return <LevelSkeleton />
  if (isError) return <ErrorState onRetry={() => refetch()} />
  if (!data || data.length === 0) {
    return (
      <EmptyState
        icon={<CalendarDays size={26} />}
        title="لا توجد اجتماعات"
        description="لا توجد اجتماعات لهذه اللجنة حتى الآن"
      />
    )
  }
  return (
    <LevelGrid>
      {data.map((m, i) => (
        <FolderCard
          key={m.meeting_id}
          index={i}
          icon={<FolderOpen size={18} />}
          title={m.title}
          subtitle={formatDateTime(m.scheduled_at)}
          onClick={() => onSelect(m)}
        />
      ))}
    </LevelGrid>
  )
}

function TasksLevel({
  committeeId,
  onSelect,
}: {
  committeeId: string
  onSelect: (t: CommitteeAttachmentsAnyTask) => void
}) {
  // دمج مهام النواة العادية لهذه اللجنة مع مهام الجهات بوحدة الحوكمة
  // المرتبطة بها (مُسندة منها أو إليها) بقائمة واحدة — طلب لجين 2026-12
  // ("مع بعض مو قسم جديد"، لا قسم رابع منفصل). المصدران مستقلان تمامًا
  // بالباك-إند (جدولان مختلفان كليًا)، فالدمج هنا بالواجهة فقط؛ govTasks
  // فارغة بصمت دائمًا إن كانت وحدة الحوكمة معطّلة أو هذي اللجنة ليست جهة
  // حوكمة (راجعي fetchAttachmentCommitteeGovTasks).
  const coreTasks = useAttachmentCommitteeTasks(committeeId)
  const govTasks = useAttachmentCommitteeGovTasks(committeeId)
  const isLoading = coreTasks.isLoading || govTasks.isLoading
  const isError = coreTasks.isError

  const merged = useMemo<CommitteeAttachmentsAnyTask[]>(() => {
    const core = (coreTasks.data ?? []).map((t) => ({ ...t, kind: 'task' as const }))
    const gov = (govTasks.data ?? []).map((t) => ({ ...t, kind: 'gov_task' as const }))
    return [...core, ...gov].sort((a, b) => b.created_at.localeCompare(a.created_at))
  }, [coreTasks.data, govTasks.data])

  if (isLoading) return <LevelSkeleton />
  if (isError) return <ErrorState onRetry={() => coreTasks.refetch()} />
  if (merged.length === 0) {
    return <EmptyState icon={<ListTodo size={26} />} title="لا توجد مهام" description="لا توجد مهام لهذه اللجنة حتى الآن" />
  }
  return (
    <LevelGrid>
      {merged.map((t, i) => (
        <FolderCard
          key={`${t.kind}-${t.task_id}`}
          index={i}
          icon={<FolderOpen size={18} />}
          title={t.title}
          subtitle={formatDate(t.created_at)}
          badge={<TaskStatusBadge status={t.status} />}
          onClick={() => onSelect(t)}
        />
      ))}
    </LevelGrid>
  )
}

function DecisionsLevel({
  committeeId,
  onSelect,
}: {
  committeeId: string
  onSelect: (d: CommitteeAttachmentsDecision) => void
}) {
  const { data, isLoading, isError, refetch } = useAttachmentCommitteeDecisions(committeeId)
  if (isLoading) return <LevelSkeleton />
  if (isError) return <ErrorState onRetry={() => refetch()} />
  if (!data || data.length === 0) {
    return <EmptyState icon={<Gavel size={26} />} title="لا توجد قرارات" description="لا توجد قرارات لهذه اللجنة حتى الآن" />
  }
  return (
    <LevelGrid>
      {data.map((d, i) => (
        <FolderCard
          key={d.decision_id}
          index={i}
          icon={<FolderOpen size={18} />}
          title={d.title}
          subtitle={formatDate(d.created_at)}
          badge={<DecisionStatusBadge status={d.status} />}
          onClick={() => onSelect(d)}
        />
      ))}
    </LevelGrid>
  )
}

function MeetingLevel({ meetingId }: { meetingId: string }) {
  const { showToast } = useToast()
  const { data, isLoading, isError, refetch } = useAttachmentMeetingBundle(meetingId)
  const downloadMutation = useDownloadMeetingAttachment()
  const openMutation = useOpenMeetingAttachment()
  const minutesMutation = useDownloadMinutesPdf()
  const filePreview = useFilePreview()

  const groups = useMemo(() => {
    const general: CommitteeAttachmentsBundleFile[] = []
    const byItem = new Map<string, { title: string; files: CommitteeAttachmentsBundleFile[] }>()
    for (const file of data?.attachments ?? []) {
      if (file.kind === 'agenda' && file.agenda_item_id) {
        const group = byItem.get(file.agenda_item_id) ?? {
          title: file.agenda_item_title ?? 'بند',
          files: [],
        }
        group.files.push(file)
        byItem.set(file.agenda_item_id, group)
      } else {
        general.push(file)
      }
    }
    return { general, byItem: [...byItem.values()] }
  }, [data])

  if (isLoading) return <LevelSkeleton />
  if (isError || !data) return <ErrorState onRetry={() => refetch()} />

  const onError = (err: unknown) => showToast(extractErrorMessage(err), 'error')
  // "عرض" (2026-12-13): PDF والصور داخل المنصة، وبقية الأنواع على الفتح السابق.
  const previewFile = (file: CommitteeAttachmentsBundleFile) =>
    filePreview.openPreview({
      fileName: file.file_name,
      mimeType: file.mime_type,
      fileKey: file.document_id,
      fetchBlob: () => fetchMeetingAttachmentBlob(meetingId, file.document_id).then((r) => r.blob),
      onDownload: () => downloadMutation.mutate({ meetingId, documentId: file.document_id }, { onError }),
    })
  const fileRow = (file: CommitteeAttachmentsBundleFile) => {
    const previewable = filePreview.canPreview(file.file_name, file.mime_type)
    return (
      <li
        key={file.document_id}
        className="flex items-center justify-between gap-3 border-b border-border-default py-2 last:border-0"
      >
        <button
          type="button"
          onClick={() =>
            previewable ? previewFile(file) : openMutation.mutate({ meetingId, documentId: file.document_id }, { onError })
          }
          className="flex min-w-0 flex-1 items-center gap-2 text-start"
          title="فتح المرفق"
        >
          <FileText size={14} className="shrink-0 text-text-muted" />
          <div className="min-w-0">
            <p className="truncate text-sm text-text-primary hover:underline">{file.file_name}</p>
            <p className="text-[11px] text-text-muted">
              {file.kind === 'presentation' ? 'عرض تقديمي · ' : ''}
              {formatFileSize(file.file_size_bytes)} · {file.uploaded_by.first_name} {file.uploaded_by.last_name}
            </p>
          </div>
        </button>
        <button
          type="button"
          onClick={() => downloadMutation.mutate({ meetingId, documentId: file.document_id }, { onError })}
          className="rounded-sm p-1.5 text-text-muted transition-colors hover:bg-bg-elevated hover:text-text-primary"
          aria-label="تحميل المرفق"
          title="تحميل"
        >
          <Download size={14} />
        </button>
      </li>
    )
  }

  return (
    <div className="flex flex-col gap-4">
      {data.can_view_minutes && (
        <Card className="flex items-center gap-3">
          <div className="flex h-10 w-10 shrink-0 items-center justify-center rounded-sm bg-brand-primary/10 text-brand-primary">
            <ScrollText size={18} />
          </div>
          <div className="min-w-0 flex-1">
            <h3 className="text-sm font-semibold text-text-primary">محضر الاجتماع</h3>
            <p className="mt-0.5 text-xs text-text-muted">
              {data.minutes_available && data.minutes_stage
                ? `المرحلة: ${MINUTES_STAGE_LABELS[data.minutes_stage]} · PDF`
                : 'لم يبدأ إعداد المحضر بعد'}
            </p>
          </div>
          {data.minutes_available && (
            <button
              type="button"
              onClick={() =>
                filePreview.openPreview({
                  fileName: `محضر ${data.title}`,
                  mimeType: 'application/pdf',
                  fileKey: `minutes-${meetingId}`,
                  fetchBlob: () => fetchMinutesPdfBlob(meetingId).then((r) => r.blob),
                  onDownload: () => minutesMutation.mutate(meetingId, { onError }),
                })
              }
              className="flex items-center gap-1.5 rounded-sm border border-border-default px-3 py-1.5 text-xs font-semibold text-text-primary transition-colors hover:bg-bg-elevated"
            >
              <Eye size={13} />
              عرض المحضر
            </button>
          )}
          {data.minutes_available && (
            <button
              type="button"
              onClick={() => minutesMutation.mutate(meetingId, { onError })}
              disabled={minutesMutation.isPending}
              className="flex items-center gap-1.5 rounded-sm bg-brand-primary px-3 py-1.5 text-xs font-semibold text-white transition-opacity hover:opacity-90 disabled:opacity-60"
            >
              {minutesMutation.isPending ? <Spinner size={13} /> : <Download size={13} />}
              تحميل المحضر
            </button>
          )}
        </Card>
      )}

      {data.can_view_attachments &&
        (data.attachments.length === 0 ? (
          <EmptyState
            icon={<Paperclip size={26} />}
            title="لا توجد مرفقات"
            description="لا توجد ملفات مرفوعة لهذا الاجتماع"
          />
        ) : (
          <>
            {groups.general.length > 0 && (
              <Card className="flex flex-col gap-1">
                <h3 className="text-sm font-bold text-text-secondary">مرفقات الاجتماع</h3>
                <ul>{groups.general.map(fileRow)}</ul>
              </Card>
            )}
            {groups.byItem.map((group) => (
              <Card key={group.title + group.files[0].document_id} className="flex flex-col gap-1">
                <h3 className="flex items-center gap-1.5 text-sm font-bold text-text-secondary">
                  <Paperclip size={13} />
                  بند: {group.title}
                </h3>
                <ul>{group.files.map(fileRow)}</ul>
              </Card>
            ))}
          </>
        ))}
      {filePreview.modal}
    </div>
  )
}

/**
 * سطر مرفق عام لمهمة/قرار — نفس شكل TaskAttachment وDecisionAttachment
 * بالضبط (بلا kind/agenda_item_id مثل مرفقات الاجتماع)، فنوع واحد يكفي
 * الاثنين. التحميل Blob مباشر (نفس نمط صفحتي تفاصيل المهمة/القرار).
 */
function AttachmentFileRow({
  file,
  onDownload,
  onOpen,
}: {
  file: TaskAttachment | DecisionAttachment
  onDownload: () => void
  /** الضغط على الملف (2026-12-13): PDF والصور تنفتح بالعارض، وغيرها تنزل. */
  onOpen: () => void
}) {
  return (
    <li
      key={file.document_id}
      className="flex items-center justify-between gap-3 border-b border-border-default py-2 last:border-0"
    >
      <button type="button" onClick={onOpen} className="flex min-w-0 flex-1 items-center gap-2 text-start" title="فتح المرفق">
        <FileText size={14} className="shrink-0 text-text-muted" />
        <div className="min-w-0">
          <p className="truncate text-sm text-text-primary hover:underline">{file.title}</p>
          <p className="text-[11px] text-text-muted">
            {formatFileSize(file.file_size_bytes)} · {file.uploaded_by.first_name} {file.uploaded_by.last_name}
          </p>
        </div>
      </button>
      <button
        type="button"
        onClick={onDownload}
        className="rounded-sm p-1.5 text-text-muted transition-colors hover:bg-bg-elevated hover:text-text-primary"
        aria-label="تحميل المرفق"
        title="تحميل"
      >
        <Download size={14} />
      </button>
    </li>
  )
}

function TaskBundleLevel({ task }: { task: CommitteeAttachmentsAnyTask }) {
  // تفريع بسيط حسب مصدر المهمة — راجعي docstring TasksLevel أعلاه لسبب
  // الدمج. مهمة النواة تستخدم مسارها القائم (/tasks/{id}/attachments)،
  // ومهمة الجهة تستخدم GET /governance/tasks/{id} الموجودة أصلًا
  // (تتضمن مرفقاتها ضمن التفاصيل — لا نقطة جديدة لمستوى المرفقات نفسه).
  if (task.kind === 'gov_task') return <GovTaskBundleLevel taskId={task.task_id} />
  return <CoreTaskBundleLevel taskId={task.task_id} />
}

function CoreTaskBundleLevel({ taskId }: { taskId: string }) {
  const { showToast } = useToast()
  const { data, isLoading, isError, refetch } = useTaskAttachments(taskId)
  const filePreview = useFilePreview()

  if (isLoading) return <LevelSkeleton />
  if (isError) return <ErrorState onRetry={() => refetch()} />
  if (!data || data.length === 0) {
    return (
      <EmptyState icon={<Paperclip size={26} />} title="لا توجد مرفقات" description="لا توجد ملفات مرفوعة لهذه المهمة" />
    )
  }

  async function handleDownload(documentId: string) {
    try {
      const { blob, fileName } = await fetchTaskAttachmentBlob(taskId, documentId)
      const url = URL.createObjectURL(blob)
      const link = document.createElement('a')
      link.href = url
      link.download = fileName
      link.click()
      URL.revokeObjectURL(url)
    } catch (err) {
      showToast(extractErrorMessage(err), 'error')
    }
  }

  return (
    <Card className="flex flex-col gap-1">
      <h3 className="text-sm font-bold text-text-secondary">مرفقات المهمة</h3>
      <ul>
        {data.map((file) => (
          <AttachmentFileRow
            key={file.document_id}
            file={file}
            onDownload={() => handleDownload(file.document_id)}
            onOpen={() =>
              filePreview.canPreview(file.file_name, file.mime_type)
                ? filePreview.openPreview({
                    fileName: file.file_name,
                    mimeType: file.mime_type,
                    fileKey: file.document_id,
                    fetchBlob: () => fetchTaskAttachmentBlob(taskId, file.document_id).then((r) => r.blob),
                    onDownload: () => void handleDownload(file.document_id),
                  })
                : void handleDownload(file.document_id)
            }
          />
        ))}
      </ul>
      {filePreview.modal}
    </Card>
  )
}

function GovTaskBundleLevel({ taskId }: { taskId: string }) {
  const { showToast } = useToast()
  const { data, isLoading, isError, refetch } = useGovTask(taskId)
  const filePreview = useFilePreview()

  if (isLoading) return <LevelSkeleton />
  if (isError) return <ErrorState onRetry={() => refetch()} />
  if (!data || data.attachments.length === 0) {
    return (
      <EmptyState icon={<Paperclip size={26} />} title="لا توجد مرفقات" description="لا توجد ملفات مرفوعة لهذه المهمة" />
    )
  }

  async function handleDownload(attachmentId: string, fileName: string) {
    try {
      const blob = await fetchGovTaskAttachmentBlob(taskId, attachmentId)
      const url = URL.createObjectURL(blob)
      const link = document.createElement('a')
      link.href = url
      link.download = fileName
      link.click()
      URL.revokeObjectURL(url)
    } catch (err) {
      showToast(extractErrorMessage(err), 'error')
    }
  }

  return (
    <Card className="flex flex-col gap-1">
      <h3 className="text-sm font-bold text-text-secondary">مرفقات المهمة</h3>
      <ul>
        {data.attachments.map((file) => (
          <li
            key={file.attachment_id}
            className="flex items-center justify-between gap-3 border-b border-border-default py-2 last:border-0"
          >
            <button
              type="button"
              onClick={() =>
                filePreview.canPreview(file.file_name, file.mime_type)
                  ? filePreview.openPreview({
                      fileName: file.file_name,
                      mimeType: file.mime_type,
                      fileKey: file.attachment_id,
                      fetchBlob: () => fetchGovTaskAttachmentBlob(taskId, file.attachment_id),
                      onDownload: () => void handleDownload(file.attachment_id, file.file_name),
                    })
                  : void handleDownload(file.attachment_id, file.file_name)
              }
              className="flex min-w-0 flex-1 items-center gap-2 text-start"
              title="فتح المرفق"
            >
              <FileText size={14} className="shrink-0 text-text-muted" />
              <div className="min-w-0">
                <p className="truncate text-sm text-text-primary hover:underline">{file.file_name}</p>
                <p className="text-[11px] text-text-muted">
                  {formatFileSize(file.size_bytes)}
                  {file.uploaded_by_name ? ` · ${file.uploaded_by_name}` : ''}
                </p>
              </div>
            </button>
            <button
              type="button"
              onClick={() => handleDownload(file.attachment_id, file.file_name)}
              className="rounded-sm p-1.5 text-text-muted transition-colors hover:bg-bg-elevated hover:text-text-primary"
              aria-label="تحميل المرفق"
            >
              <Download size={16} />
            </button>
          </li>
        ))}
      </ul>
      {filePreview.modal}
    </Card>
  )
}

function DecisionBundleLevel({ decisionId }: { decisionId: string }) {
  const { showToast } = useToast()
  const { data, isLoading, isError, refetch } = useDecisionAttachments(decisionId)
  const filePreview = useFilePreview()

  if (isLoading) return <LevelSkeleton />
  if (isError) return <ErrorState onRetry={() => refetch()} />
  if (!data || data.length === 0) {
    return (
      <EmptyState icon={<Paperclip size={26} />} title="لا توجد مرفقات" description="لا توجد ملفات مرفوعة لهذا القرار" />
    )
  }

  async function handleDownload(documentId: string) {
    try {
      const { blob, fileName } = await fetchDecisionAttachmentBlob(decisionId, documentId)
      const url = URL.createObjectURL(blob)
      const link = document.createElement('a')
      link.href = url
      link.download = fileName
      link.click()
      URL.revokeObjectURL(url)
    } catch (err) {
      showToast(extractErrorMessage(err), 'error')
    }
  }

  return (
    <Card className="flex flex-col gap-1">
      <h3 className="text-sm font-bold text-text-secondary">مرفقات القرار</h3>
      <ul>
        {data.map((file) => (
          <AttachmentFileRow
            key={file.document_id}
            file={file}
            onDownload={() => handleDownload(file.document_id)}
            onOpen={() =>
              filePreview.canPreview(file.file_name, file.mime_type)
                ? filePreview.openPreview({
                    fileName: file.file_name,
                    mimeType: file.mime_type,
                    fileKey: file.document_id,
                    fetchBlob: () => fetchDecisionAttachmentBlob(decisionId, file.document_id).then((r) => r.blob),
                    onDownload: () => void handleDownload(file.document_id),
                  })
                : void handleDownload(file.document_id)
            }
          />
        ))}
      </ul>
      {filePreview.modal}
    </Card>
  )
}
