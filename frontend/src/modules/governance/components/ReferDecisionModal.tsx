/**
 * الهدف: نافذة "إحالة القرار لجهة" (وحدة الحوكمة — المرحلة 3).
 *
 * المدخلات (Props): open/onClose، decisionId، targets (الجهات المتبقية من الباك-إند).
 * التأثيرات الجانبية: POST /governance/referrals ثم رفع المرفق إن وُجد (اختياري).
 * قواعد العمل: الجهة تطّلع فقط (بلا تعديل ولا رد ولا تصويت) — موضّح للمستخدم في النافذة.
 */
import { useEffect, useState, type FormEvent } from 'react'
import { Forward } from 'lucide-react'
import { Modal } from '@/components/ui/Modal'
import { Select } from '@/components/ui/Select'
import { Textarea } from '@/components/ui/Textarea'
import { Button } from '@/components/ui/Button'
import { useToast } from '@/components/ui/Toast'
import { extractErrorMessage } from '@/lib/utils'
import { useCreateReferral } from '../hooks'
import type { GovEntityBrief } from '../types'

interface Props {
  open: boolean
  onClose: () => void
  decisionId: string
  targets: GovEntityBrief[]
}

export function ReferDecisionModal({ open, onClose, decisionId, targets }: Props) {
  const { showToast } = useToast()
  const create = useCreateReferral()
  const [targetId, setTargetId] = useState('')
  const [note, setNote] = useState('')
  const [file, setFile] = useState<File | null>(null)
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    if (!open) return
    setTargetId(targets.length === 1 ? targets[0].entity_id : '')
    setNote('')
    setFile(null)
    setError(null)
  }, [open, targets])

  function handleSubmit(e: FormEvent) {
    e.preventDefault()
    if (!targetId) return setError('اختاري الجهة')
    create.mutate(
      { payload: { decision_id: decisionId, to_entity_id: targetId, note: note.trim() || undefined }, file },
      {
        onSuccess: ({ referral, attachmentError }) => {
          if (attachmentError) {
            showToast(`تمت الإحالة، لكن تعذّر رفع المرفق: ${extractErrorMessage(attachmentError)}`, 'error')
          } else {
            showToast(`تمت إحالة القرار إلى ${referral.to_entity.name_ar}`, 'success')
          }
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
      title="إحالة القرار لجهة"
      description="تطّلع الجهة على القرار فقط — بلا تعديل ولا تصويت ولا رد"
      size="sm"
      footer={
        <>
          <Button variant="ghost" onClick={onClose} disabled={create.isPending}>
            إلغاء
          </Button>
          <Button form="gov-refer-form" type="submit" loading={create.isPending} icon={<Forward size={16} />}>
            إحالة
          </Button>
        </>
      }
    >
      <form id="gov-refer-form" onSubmit={handleSubmit} className="flex flex-col gap-4">
        <Select
          label="إلى (الجهة)"
          required
          value={targetId}
          onChange={(e) => {
            setTargetId(e.target.value)
            setError(null)
          }}
          placeholder="اختاري..."
          options={targets.map((t) => ({ value: t.entity_id, label: t.name_ar }))}
        />
        <Textarea label="ملاحظة (اختياري)" rows={3} maxLength={2000} value={note} onChange={(e) => setNote(e.target.value)} />
        <label className="flex flex-col gap-1 text-sm">
          <span className="font-medium text-text-primary">مرفق (اختياري)</span>
          <input type="file" onChange={(e) => setFile(e.target.files?.[0] ?? null)} className="text-xs text-text-secondary" />
        </label>
        {error && (
          <p className="rounded-sm border border-danger-border/30 bg-danger-bg px-3 py-2 text-sm font-medium text-danger">{error}</p>
        )}
      </form>
    </Modal>
  )
}
