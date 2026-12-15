/**
 * الهدف: نافذة "تعميم قرار" (وحدة الحوكمة — DEC-ASG-FR-030..034).
 *
 * المسؤولية: اختيار عضو أو أكثر من لجنة القرار، أو "كل الأعضاء"، ليوصلهم القرار للاطلاع
 * (إشعار + يظهر عندهم في "الوارد" بوسم للاطلاع). اللي عُمّم له قبل يظهر معطّل.
 *
 * المدخلات (Props): open/onClose، decisionId، members (من لوحة صفحة القرار).
 * التأثيرات الجانبية: POST /governance/decision-shares. الخادم يفحص الصلاحية والعضوية.
 */
import { useEffect, useState, type FormEvent } from 'react'
import { Megaphone } from 'lucide-react'
import { Modal } from '@/components/ui/Modal'
import { Button } from '@/components/ui/Button'
import { useToast } from '@/components/ui/Toast'
import { cn, extractErrorMessage } from '@/lib/utils'
import { useShareDecision } from '../../hooks'
import type { GovMemberOption } from '../../types'

interface Props {
  open: boolean
  onClose: () => void
  decisionId: string
  members: GovMemberOption[]
}

export function ShareDecisionModal({ open, onClose, decisionId, members }: Props) {
  const { showToast } = useToast()
  const share = useShareDecision()
  const [allMembers, setAllMembers] = useState(false)
  const [selected, setSelected] = useState<Set<string>>(new Set())
  const [error, setError] = useState<string | null>(null)
  const pending = members.filter((m) => !m.already_shared)

  useEffect(() => {
    if (!open) return
    setAllMembers(false)
    setSelected(new Set())
    setError(null)
  }, [open])

  function toggle(id: string) {
    const next = new Set(selected)
    if (next.has(id)) next.delete(id)
    else next.add(id)
    setSelected(next)
    setError(null)
  }

  function handleSubmit(e: FormEvent) {
    e.preventDefault()
    if (!allMembers && selected.size === 0) return setError('يُرجى اختيار عضو واحد على الأقل أو جميع الأعضاء')
    share.mutate(
      { decision_id: decisionId, all_members: allMembers, user_ids: allMembers ? [] : [...selected] },
      {
        onSuccess: (result) => {
          showToast(`تم تعميم القرار على ${result.shared} ${result.shared === 1 ? 'عضو' : 'أعضاء'}`, 'success')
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
      title="تعميم قرار"
      description="يصل القرار إلى أعضاء اللجنة للاطلاع فقط — دون ردود أو حالة"
      size="sm"
      footer={
        <>
          <Button variant="ghost" onClick={onClose} disabled={share.isPending}>
            إلغاء
          </Button>
          <Button form="gov-share-decision" type="submit" loading={share.isPending} icon={<Megaphone size={16} />}>
            تعميم
          </Button>
        </>
      }
    >
      <form id="gov-share-decision" onSubmit={handleSubmit} className="flex flex-col gap-3">
        <label
          className={cn(
            'flex cursor-pointer items-center gap-2 rounded-sm border px-3 py-2 text-sm font-semibold',
            allMembers ? 'border-brand-primary bg-brand-primary/5' : 'border-border-default hover:bg-bg-app',
          )}
        >
          <input
            type="checkbox"
            className="accent-brand-primary"
            checked={allMembers}
            onChange={(e) => {
              setAllMembers(e.target.checked)
              setError(null)
            }}
          />
          كل أعضاء اللجنة ({pending.length})
        </label>
        <fieldset disabled={allMembers} className="flex max-h-72 flex-col gap-1.5 overflow-y-auto disabled:opacity-50">
          <legend className="sr-only">أعضاء محددون</legend>
          {members.map((m) => (
            <label
              key={m.user_id}
              className={cn(
                'flex items-center gap-2 rounded-sm border border-border-default px-3 py-2 text-sm',
                m.already_shared ? 'cursor-not-allowed opacity-60' : 'cursor-pointer hover:bg-bg-app',
              )}
            >
              <input
                type="checkbox"
                className="accent-brand-primary"
                disabled={m.already_shared}
                checked={m.already_shared || selected.has(m.user_id)}
                onChange={() => toggle(m.user_id)}
              />
              <span className="min-w-0 flex-1 truncate">{m.full_name}</span>
              {m.already_shared && <span className="text-[11px] text-text-muted">عُمّم له</span>}
            </label>
          ))}
        </fieldset>
        {error && (
          <p className="rounded-sm border border-danger-border/30 bg-danger-bg px-3 py-2 text-sm font-medium text-danger">{error}</p>
        )}
      </form>
    </Modal>
  )
}
