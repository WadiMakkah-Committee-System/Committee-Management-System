import type { ReactNode } from 'react'
import {
  CheckCircle2,
  PauseCircle,
  ShieldCheck,
  User2,
  Crown,
  NotebookPen,
  Briefcase,
  Sparkles,
  FileEdit,
  Send,
  Eye,
  Undo2,
  Clock3,
  XCircle,
  CalendarClock,
  Video,
  Archive,
  Vote,
  PlayCircle,
  ListTodo,
  ArrowUp,
  ArrowDown,
  Minus,
  Building2,
  AlertTriangle,
} from 'lucide-react'
import { assignedRoles, cn, roleLabel } from '@/lib/utils'
import type {
  Committee,
  CommitteeRequestStatus,
  CommitteeRoleSlug,
  DecisionStatus,
  MeetingStatus,
  RoleSummary,
  SystemRoleName,
  Task,
  TaskPriority,
  TaskStatus,
  UserStatus,
} from '@/types'

export type BadgeTone = 'success' | 'warning' | 'danger' | 'info' | 'neutral'

const TONE_CLASSES: Record<BadgeTone, string> = {
  success: 'bg-success-bg text-success border-success-border/30',
  warning: 'bg-warning-bg text-warning border-warning-border/30',
  danger: 'bg-danger-bg text-danger border-danger-border/30',
  info: 'bg-info-bg text-info border-info-border/30',
  neutral: 'bg-neutral-bg text-neutral border-neutral-border/30',
}

/**
 * الشارة الأساسية الموحّدة (لون حالة + أيقونة + نص) — مُصدَّرة لشارات الوحدات
 * اللي لها ملف خاص (مثل features/tickets/TicketBadges.tsx) بدل تكرار الألوان.
 */
export function Badge({ tone, icon, children }: { tone: BadgeTone; icon?: ReactNode; children: ReactNode }) {
  return (
    <span
      className={cn(
        'inline-flex w-fit items-center gap-1.5 rounded-xs border px-2 py-1 text-xs font-semibold',
        TONE_CLASSES[tone],
      )}
    >
      {icon}
      {children}
    </span>
  )
}

export function UserStatusBadge({ status }: { status: UserStatus }) {
  return status === 'active' ? (
    <Badge tone="success" icon={<CheckCircle2 size={13} />}>
      نشط
    </Badge>
  ) : (
    <Badge tone="neutral" icon={<PauseCircle size={13} />}>
      موقوف
    </Badge>
  )
}

const SYSTEM_ROLE_TONE: Record<SystemRoleName, BadgeTone> = {
  super_admin: 'danger',
  admin: 'info',
  executive_president: 'warning',
  executive_office_manager: 'neutral',
  executive_office_secretary: 'neutral',
}

const SYSTEM_ROLE_ICON: Record<SystemRoleName, ReactNode> = {
  super_admin: <ShieldCheck size={13} />,
  admin: <User2 size={13} />,
  executive_president: <Crown size={13} />,
  executive_office_manager: <Briefcase size={13} />,
  executive_office_secretary: <Briefcase size={13} />,
}

/** شارة الدور — تدعم الأدوار النظامية (ألوان/أيقونات ثابتة) والمخصَّصة (لون محايد + أيقونة عامة). */
export function RoleBadge({ role }: { role: RoleSummary | null }) {
  // مراجعة لاما 2026-08-30: مستخدم بلا دور مُعيَّن (role=null) حالة صالحة الآن.
  if (!role) {
    return (
      <Badge tone="neutral" icon={<Sparkles size={13} />}>
        {roleLabel(null)}
      </Badge>
    )
  }
  const tone = SYSTEM_ROLE_TONE[role.name as SystemRoleName] ?? 'info'
  const icon = SYSTEM_ROLE_ICON[role.name as SystemRoleName] ?? <Sparkles size={13} />
  return (
    <Badge tone={tone} icon={icon}>
      {roleLabel(role)}
    </Badge>
  )
}

/**
 * الهدف: عرض أدوار مستخدم في الجداول والتفاصيل — تعدد الأدوار (migration 0046).
 *
 * المدخلات:
 * - user: الدور الحالي (role) وكل الأدوار المسندة (roles، قد تغيب).
 * - compact: للجداول — الدور الحالي + شارة "+N" (أسماء البقية بتلميح)؛ بدونه
 *   (صفحات التفاصيل) تُعرض كل الأدوار، والحالي أولًا وموسوم "الحالي".
 *
 * مستخدم بدور واحد (أو بلا دور) يظهر بالضبط كما كان قبل الميزة (RoleBadge).
 */
export function UserRolesBadges({
  user,
  compact = false,
}: {
  user: { role: RoleSummary | null; roles?: RoleSummary[] | null }
  compact?: boolean
}) {
  const roles = assignedRoles(user)
  if (roles.length <= 1) return <RoleBadge role={user.role ?? roles[0] ?? null} />

  const currentId = user.role?.role_id
  const others = roles.filter((r) => r.role_id !== currentId)

  if (compact) {
    const othersLabel = others.map((r) => roleLabel(r)).join('، ')
    return (
      <span className="inline-flex items-center gap-1.5">
        <RoleBadge role={user.role} />
        <span
          title={`أدوار أخرى: ${othersLabel}`}
          aria-label={`و${others.length} أدوار أخرى: ${othersLabel}`}
          className="rounded-xs border border-border-default px-1.5 py-1 text-xs font-semibold text-text-secondary"
        >
          +{others.length}
        </span>
      </span>
    )
  }

  return (
    <span className="flex flex-wrap items-center gap-1.5">
      {user.role && (
        <span className="inline-flex items-center gap-1">
          <RoleBadge role={user.role} />
          <span className="text-[11px] font-medium text-text-muted">(الحالي)</span>
        </span>
      )}
      {others.map((role) => (
        <RoleBadge key={role.role_id} role={role} />
      ))}
    </span>
  )
}

/** تسميات وألوان حالات طلب تشكيل اللجنة — تطابق CommitteeRequestStatus (راجعي types/index.ts). */
const COMMITTEE_REQUEST_STATUS_META: Record<
  CommitteeRequestStatus,
  { label: string; tone: BadgeTone; icon: ReactNode }
> = {
  draft: { label: 'مسودة', tone: 'neutral', icon: <FileEdit size={13} /> },
  department_review: { label: 'لدى مدير الإدارة', tone: 'info', icon: <Building2 size={13} /> },
  submitted: { label: 'مُرسَل', tone: 'info', icon: <Send size={13} /> },
  under_review: { label: 'قيد المراجعة', tone: 'info', icon: <Eye size={13} /> },
  returned: { label: 'مُعاد للتعديل', tone: 'warning', icon: <Undo2 size={13} /> },
  pending_approval: { label: 'بانتظار الاعتماد', tone: 'warning', icon: <Clock3 size={13} /> },
  approved: { label: 'معتمد', tone: 'success', icon: <CheckCircle2 size={13} /> },
  rejected: { label: 'مرفوض', tone: 'danger', icon: <XCircle size={13} /> },
}

export function CommitteeRequestStatusBadge({ status }: { status: CommitteeRequestStatus }) {
  const meta = COMMITTEE_REQUEST_STATUS_META[status]
  return (
    <Badge tone={meta.tone} icon={meta.icon}>
      {meta.label}
    </Badge>
  )
}

/**
 * دور اللجنة (رئيس/عضو) — مراجعة لاما 2026-09-01: "لما الشخص يدخل لجنته
 * يعرف اذا هو رئيس لجنة او عضو لجنة". تُستخدم بصفحة تفاصيل اللجنة لكل
 * من: شارة بارزة بأعلى الصفحة توضّح دور المستخدم الحالي نفسه، وشارة بجانب
 * كل عضو بقائمة الأعضاء.
 */
const COMMITTEE_ROLE_META: Record<'chair' | 'member' | 'secretary', { label: string; tone: BadgeTone; icon: ReactNode }> = {
  chair: { label: 'رئيس اللجنة', tone: 'warning', icon: <Crown size={13} /> },
  member: { label: 'عضو اللجنة', tone: 'info', icon: <User2 size={13} /> },
  secretary: { label: 'أمين سر اللجنة', tone: 'neutral', icon: <NotebookPen size={13} /> },
}

export function CommitteeRoleBadge({ slug }: { slug: CommitteeRoleSlug }) {
  if (!slug) return null
  const meta = COMMITTEE_ROLE_META[slug]
  return (
    <Badge tone={meta.tone} icon={meta.icon}>
      {meta.label}
    </Badge>
  )
}

/**
 * الحالة الزمنية للجنة (قادمة/نشطة/منتهية) — قاعدة فترة اللجنة (طلب
 * صاحبة المشروع 2026-09-13): "يجب أن يكون هناك فرق بين اللجنة نشطة
 * ولجنة انتهت". محسوبة بالباك-إند (Committee.lifecycle_state_today)،
 * وليس بحساب تاريخ بالواجهة — مصدر حقيقة واحد.
 */
const COMMITTEE_LIFECYCLE_META: Record<
  Committee['lifecycle_state'],
  { label: string; tone: BadgeTone; icon: ReactNode }
> = {
  upcoming: { label: 'قادمة', tone: 'info', icon: <CalendarClock size={13} /> },
  ongoing: { label: 'نشطة', tone: 'success', icon: <CheckCircle2 size={13} /> },
  ended: { label: 'منتهية', tone: 'neutral', icon: <Archive size={13} /> },
}

export function CommitteeLifecycleBadge({ state }: { state: Committee['lifecycle_state'] }) {
  const meta = COMMITTEE_LIFECYCLE_META[state]
  return (
    <Badge tone={meta.tone} icon={meta.icon}>
      {meta.label}
    </Badge>
  )
}

/** تسميات وألوان حالات الاجتماع — تطابق MeetingStatus (راجعي types/index.ts). */
const MEETING_STATUS_META: Record<MeetingStatus, { label: string; tone: BadgeTone; icon: ReactNode }> = {
  upcoming: { label: 'قادم', tone: 'info', icon: <CalendarClock size={13} /> },
  ongoing: { label: 'جارٍ', tone: 'success', icon: <Video size={13} /> },
  finished: { label: 'منتهٍ', tone: 'neutral', icon: <CheckCircle2 size={13} /> },
  recorded: { label: 'مسجَّل', tone: 'warning', icon: <Archive size={13} /> },
}

export function MeetingStatusBadge({ status }: { status: MeetingStatus }) {
  const meta = MEETING_STATUS_META[status]
  return (
    <Badge tone={meta.tone} icon={meta.icon}>
      {meta.label}
    </Badge>
  )
}

/** تسميات وألوان حالات القرار — تطابق DecisionStatus (راجعي types/index.ts). */
const DECISION_STATUS_META: Record<DecisionStatus, { label: string; tone: BadgeTone; icon: ReactNode }> = {
  pending: { label: 'بانتظار الاعتماد', tone: 'neutral', icon: <Clock3 size={13} /> },
  voting: { label: 'قيد التصويت', tone: 'info', icon: <Vote size={13} /> },
  approved: { label: 'معتمَد', tone: 'success', icon: <CheckCircle2 size={13} /> },
  rejected: { label: 'مرفوض', tone: 'danger', icon: <XCircle size={13} /> },
}

export function DecisionStatusBadge({ status }: { status: DecisionStatus }) {
  const meta = DECISION_STATUS_META[status]
  return (
    <Badge tone={meta.tone} icon={meta.icon}>
      {meta.label}
    </Badge>
  )
}

/** تسميات وألوان حالات المهمة — تطابق TaskStatus (راجعي types/index.ts). */
export const TASK_STATUS_META: Record<TaskStatus, { label: string; tone: BadgeTone; icon: ReactNode }> = {
  todo: { label: 'لم تبدأ', tone: 'neutral', icon: <ListTodo size={13} /> },
  in_progress: { label: 'قيد التنفيذ', tone: 'info', icon: <PlayCircle size={13} /> },
  on_hold: { label: 'معلّقة', tone: 'warning', icon: <PauseCircle size={13} /> },
  completed: { label: 'مكتملة', tone: 'success', icon: <CheckCircle2 size={13} /> },
}

export function TaskStatusBadge({ status }: { status: TaskStatus }) {
  const meta = TASK_STATUS_META[status]
  return (
    <Badge tone={meta.tone} icon={meta.icon}>
      {meta.label}
    </Badge>
  )
}

/** تسميات وألوان أولوية المهمة — تطابق TaskPriority (راجعي types/index.ts). */
export const TASK_PRIORITY_META: Record<TaskPriority, { label: string; tone: BadgeTone; icon: ReactNode }> = {
  low: { label: 'منخفضة', tone: 'neutral', icon: <ArrowDown size={13} /> },
  medium: { label: 'متوسطة', tone: 'info', icon: <Minus size={13} /> },
  high: { label: 'عالية', tone: 'danger', icon: <ArrowUp size={13} /> },
}

export function TaskPriorityBadge({ priority }: { priority: TaskPriority }) {
  const meta = TASK_PRIORITY_META[priority]
  return (
    <Badge tone={meta.tone} icon={meta.icon}>
      {meta.label}
    </Badge>
  )
}

/**
 * "متأخرة" محسوبة وليست مخزَّنة (بحث في الأنظمة العالمية — راجعي
 * db/migrations/0031_task_priority_reminder.sql): end_date فات + الحالة
 * لسه غير completed. تُستخدم بقائمة المهام وصفحة التفاصيل معًا.
 */
export function isTaskOverdue(task: Pick<Task, 'status' | 'end_date'>): boolean {
  if (task.status === 'completed') return false
  const today = new Date()
  today.setHours(0, 0, 0, 0)
  return new Date(task.end_date) < today
}

export function TaskOverdueBadge() {
  return (
    <Badge tone="danger" icon={<AlertTriangle size={13} />}>
      متأخرة
    </Badge>
  )
}
