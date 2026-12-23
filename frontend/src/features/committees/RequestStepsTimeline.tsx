import { ArrowUpCircle, CheckCircle2, History, Send, Undo2, XCircle, type LucideIcon } from 'lucide-react'
import { Card } from '@/components/ui/Card'
import { cn, formatDateTime } from '@/lib/utils'
import { stepRoleLabel } from './requestPeople'
import type { CommitteeRequestStep } from '@/types'

const ACTION_META: Record<CommitteeRequestStep['action'], { label: string; icon: LucideIcon; tone: string }> = {
  sent_to_department: { label: 'أرسل الطلب إلى مدير الإدارة', icon: Send, tone: 'bg-brand-primary/10 text-brand-primary' },
  sent_to_office: { label: 'أرسل الطلب إلى المكتب التنفيذي', icon: Send, tone: 'bg-brand-primary/10 text-brand-primary' },
  escalated: { label: 'رفع الطلب إلى الرئيس التنفيذي', icon: ArrowUpCircle, tone: 'bg-brand-primary/10 text-brand-primary' },
  returned_to_requester: { label: 'أعاد الطلب إلى مقدّمه', icon: Undo2, tone: 'bg-warning-bg text-warning' },
  returned_to_department: { label: 'أعاد الطلب إلى مدير الإدارة', icon: Undo2, tone: 'bg-warning-bg text-warning' },
  returned_to_office: { label: 'أعاد الطلب إلى المكتب التنفيذي', icon: Undo2, tone: 'bg-warning-bg text-warning' },
  approved: { label: 'اعتمد الطلب', icon: CheckCircle2, tone: 'bg-success-bg text-success' },
  rejected: { label: 'رفض الطلب', icon: XCircle, tone: 'bg-danger-bg text-danger' },
}

/**
 * الهدف: تسلسل الطلب — من أرسله، ولمن، ومتى، وملاحظة كل خطوة (قرار 2026-12-23).
 * المدخلات: steps مرتبة من الأقدم للأحدث كما يرجعها الباك-إند. الباك-إند وحده يقرر
 * من يستلمها وأي ملاحظات تُخفى، فلا يوجد هنا أي منطق صلاحيات.
 */
export function RequestStepsTimeline({ steps }: { steps: CommitteeRequestStep[] }) {
  return (
    <Card>
      <h2 className="flex items-center gap-2 text-sm font-semibold text-text-primary">
        <History size={15} />
        تسلسل الطلب والملاحظات
      </h2>
      <ol className="mt-4 flex flex-col">
        {steps.map((step, i) => {
          const meta = ACTION_META[step.action]
          const Icon = meta.icon
          const isLast = i === steps.length - 1
          return (
            <li key={step.step_id} className="flex gap-3">
              <div className="flex flex-col items-center">
                <span className={cn('flex h-9 w-9 shrink-0 items-center justify-center rounded-full', meta.tone)}>
                  <Icon size={16} />
                </span>
                {!isLast && <span className="my-1 min-h-4 w-0.5 flex-1 rounded-full bg-border-default" />}
              </div>
              <div className={cn('min-w-0 flex-1', !isLast && 'pb-5')}>
                <div className="flex flex-col gap-0.5 sm:flex-row sm:items-baseline sm:justify-between sm:gap-3">
                  <p className="text-sm text-text-secondary">
                    <span className="font-semibold text-text-primary">
                      {step.actor.first_name} {step.actor.last_name}
                    </span>
                    {step.actor_role_name && <span className="text-text-muted"> ({stepRoleLabel(step.actor_role_name)})</span>}{' '}
                    {meta.label}
                  </p>
                  <time dateTime={step.created_at} className="shrink-0 text-xs text-text-muted">
                    {formatDateTime(step.created_at)}
                  </time>
                </div>
                {step.note && (
                  <p className="mt-2 whitespace-pre-wrap break-words rounded-sm bg-bg-elevated px-3 py-2 text-sm leading-relaxed text-text-secondary">
                    {step.note}
                  </p>
                )}
              </div>
            </li>
          )
        })}
      </ol>
    </Card>
  )
}
