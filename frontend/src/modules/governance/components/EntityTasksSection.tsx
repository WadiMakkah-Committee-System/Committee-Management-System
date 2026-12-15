/**
 * الهدف: قسم "مهام الجهات" داخل صفحة المهام الحالية (فتحة tasks.list.top) — المرحلة 2.
 *
 * المسؤولية:
 * - عرض المهام الواردة لجهتي والصادرة من لجنتي، بشكل مميّز عن المهام الشخصية
 *   (شريط أزرق + أيقونة مجموعة + سطر "من / إلى").
 * - زر "إسناد لجهة" يظهر فقط لمن يملك الإسناد عبر مسار نشط (من الباك-إند).
 * - لا يعرض شيئًا إطلاقًا إذا لم تكن لدى المستخدم مهام جهات ولا صلاحية إسناد،
 *   فتبقى صفحة المهام كما هي تمامًا لبقية المستخدمين.
 *
 * التأثيرات الجانبية: طلبان خفيفان (القائمة + خيارات الإسناد) عند فتح صفحة المهام.
 */
import { useMemo, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { ArrowLeft, CalendarDays, MessageSquare, Send, Users2 } from 'lucide-react'
import { Card } from '@/components/ui/Card'
import { Button } from '@/components/ui/Button'
import { TaskPriorityBadge, TaskStatusBadge } from '@/components/ui/StatusBadge'
import { cn, formatDate } from '@/lib/utils'
import { useGovAssignOptions, useGovTasks } from '../hooks'
import type { GovTask } from '../types'
import { AssignEntityTaskModal } from './AssignEntityTaskModal'

type Side = 'incoming' | 'outgoing'

interface Props {
  /** يصل عبر Slot من TasksPage.tsx — راجعي تعليق search أدناه. */
  context?: { search?: string }
}

export default function EntityTasksSection({ context }: Props) {
  const navigate = useNavigate()
  // بلاغ لجين 2026-12-13: مهمة يسندها مجلس الإدارة للجنة ما تظهر إلا
  // بريفرش يدوي — Polling كل 5 ثوانٍ بنفس نمط EntityTaskDetailPage.tsx تمامًا.
  const tasksQuery = useGovTasks({ refetchIntervalMs: 5_000 })
  const optionsQuery = useGovAssignOptions()
  const [side, setSide] = useState<Side | null>(null)
  const [assignOpen, setAssignOpen] = useState(false)

  const tasks = tasksQuery.data ?? []
  const options = optionsQuery.data ?? []
  // بلاغ لجين 2026-12: صندوق بحث صفحة المهام ("ابحث باسم المهمة...") كان
  // يفلتر مهام النواة فقط — هذا القسم (مهام الجهات) مستقل تمامًا عنه
  // فيعرض كل شي دائمًا بغض النظر عمّا يُكتَب. الحل: نفس منطق الفلترة
  // بالضبط (contains، غير حساس لحالة الأحرف) مطبَّق هنا أيضًا على العنوان.
  const search = context?.search?.trim().toLowerCase() ?? ''
  const bySide = useMemo(
    () => {
      const base = search ? tasks.filter((t) => t.title.toLowerCase().includes(search)) : tasks
      return {
        incoming: base.filter((t) => t.my_side === 'incoming'),
        outgoing: base.filter((t) => t.my_side === 'outgoing'),
      }
    },
    [tasks, search],
  )
  // التبويب الافتراضي (قبل أن يختار المستخدم): الصادرة لمن ليس لديه وارد.
  const activeSide: Side = side ?? (bySide.incoming.length === 0 && bySide.outgoing.length > 0 ? 'outgoing' : 'incoming')

  if (tasksQuery.isLoading || optionsQuery.isLoading) return null
  if (tasks.length === 0 && options.length === 0) return null

  const visible = bySide[activeSide]

  return (
    <Card className="flex flex-col gap-4 border-info/30 p-4">
      <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
        <div className="flex items-center gap-2">
          <span className="flex size-9 items-center justify-center rounded-sm bg-info-bg text-info">
            <Users2 size={18} />
          </span>
          <div>
            <h2 className="text-base font-bold text-text-primary">مهام الجهات</h2>
            <p className="text-xs text-text-muted">مهام مسندة بين اللجان والجهات — يطّلع عليها كل الأعضاء ويتابعها المسؤول</p>
          </div>
        </div>
        <div className="flex items-center gap-2">
          <div role="tablist" aria-label="اتجاه مهام الجهات" className="inline-flex items-center gap-0.5 rounded-sm border border-border-default bg-bg-surface p-0.5">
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
                {s === 'incoming' ? 'الوارد' : 'الصادر'} ({bySide[s].length})
              </button>
            ))}
          </div>
          {options.length > 0 && (
            <Button size="sm" icon={<Send size={14} />} onClick={() => setAssignOpen(true)}>
              إسناد مهمة
            </Button>
          )}
        </div>
      </div>

      {tasksQuery.isError ? (
        <p className="text-sm text-danger">تعذّر تحميل مهام الجهات</p>
      ) : visible.length === 0 ? (
        <p className="py-4 text-center text-sm text-text-muted">
          {search
            ? 'لا توجد نتائج مطابقة'
            : activeSide === 'incoming'
              ? 'لا توجد مهام واردة لجهتك'
              : 'لم تُسند أي مهمة من لجنتك بعد'}
        </p>
      ) : (
        <ul className="flex flex-col gap-2">
          {visible.map((task) => (
            <EntityTaskRow key={task.task_id} task={task} onOpen={() => navigate(`/tasks/entity/${task.task_id}`)} />
          ))}
        </ul>
      )}

      <AssignEntityTaskModal open={assignOpen} onClose={() => setAssignOpen(false)} options={options} />
    </Card>
  )
}

/** صف مهمة جهة: شريط أزرق، من/إلى بالأسماء، الحالة والأولوية والموعد وعدد الردود. */
function EntityTaskRow({ task, onOpen }: { task: GovTask; onOpen: () => void }) {
  return (
    <li>
      <button
        type="button"
        onClick={onOpen}
        className="flex w-full flex-col gap-2 rounded-sm border border-border-default border-r-4 border-r-info bg-bg-surface p-3 text-start transition-colors hover:bg-bg-app sm:flex-row sm:items-center sm:justify-between"
      >
        <div className="flex min-w-0 flex-col gap-1">
          <span className="flex items-center gap-1.5 truncate text-sm font-semibold text-text-primary">
            <Users2 size={14} className="shrink-0 text-info" />
            {task.title}
          </span>
          <span className="flex flex-wrap items-center gap-1 text-xs text-text-muted">
            <span>
              من: <b className="text-text-secondary">{task.from_entity.name_ar}</b>
              {task.sender && ` — ${task.sender.full_name}`}
            </span>
            <ArrowLeft size={12} />
            <span>
              إلى: <b className="text-text-secondary">{task.to_entity.name_ar}</b>
              {task.responsible && ` — ${task.responsible.full_name}`}
            </span>
          </span>
        </div>
        <div className="flex shrink-0 flex-wrap items-center gap-2">
          <TaskStatusBadge status={task.status} />
          <TaskPriorityBadge priority={task.priority} />
          {task.end_date && (
            <span className="flex items-center gap-1 text-xs text-text-muted">
              <CalendarDays size={12} /> {formatDate(task.end_date)}
            </span>
          )}
          {task.replies_count > 0 && (
            <span className="flex items-center gap-1 text-xs text-text-muted">
              <MessageSquare size={12} /> {task.replies_count}
            </span>
          )}
        </div>
      </button>
    </li>
  )
}
