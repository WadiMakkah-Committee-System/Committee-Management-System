/**
 * الهدف: نافذة إضافة مسار إسناد (وحدة الحوكمة — المرحلة 1).
 *
 * قواعد العمل (والتحقق النهائي في الباك-إند):
 * - "من" لجنة دائمة نشطة فقط (الإسناد يتم من داخل صفحة اللجنة).
 * - "إلى" أي جهة نشطة غير "من" نفسها.
 * - المسار باتجاه واحد، ويسمح بالمهام أو القرارات أو كليهما.
 */
import { useEffect, useMemo, useState, type FormEvent } from 'react'
import { Save } from 'lucide-react'
import { Modal } from '@/components/ui/Modal'
import { Select } from '@/components/ui/Select'
import { Button } from '@/components/ui/Button'
import type { GovEntity, GovRoutingRuleCreatePayload } from '../types'

interface RouteFormModalProps {
  open: boolean
  onClose: () => void
  entities: GovEntity[]
  onSubmit: (payload: GovRoutingRuleCreatePayload) => void
  loading?: boolean
  serverError?: string | null
}

export function RouteFormModal({ open, onClose, entities, onSubmit, loading, serverError }: RouteFormModalProps) {
  const [fromId, setFromId] = useState('')
  const [toId, setToId] = useState('')
  const [allowTask, setAllowTask] = useState(true)
  const [allowDecision, setAllowDecision] = useState(true)
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    if (!open) return
    setFromId('')
    setToId('')
    setAllowTask(true)
    setAllowDecision(true)
    setError(null)
  }, [open])

  const active = useMemo(() => entities.filter((e) => e.is_active), [entities])
  const fromOptions = active.filter((e) => e.entity_type === 'committee').map((e) => ({ value: e.entity_id, label: e.name_ar }))
  const toOptions = active.filter((e) => e.entity_id !== fromId).map((e) => ({ value: e.entity_id, label: e.name_ar }))

  function handleSubmit(e: FormEvent) {
    e.preventDefault()
    if (!fromId || !toId) return setError('يُرجى اختيار الجهة المرسِلة والجهة المستلمة')
    if (!allowTask && !allowDecision) return setError('المسار يجب أن يسمح بالمهام أو القرارات على الأقل')
    onSubmit({ from_entity_id: fromId, to_entity_id: toId, allow_task: allowTask, allow_decision: allowDecision })
  }

  return (
    <Modal
      open={open}
      onClose={onClose}
      title="إضافة مسار إسناد"
      description="المسار باتجاه واحد: من لجنة ← إلى جهة"
      size="sm"
      footer={
        <>
          <Button variant="ghost" onClick={onClose} disabled={loading}>
            إلغاء
          </Button>
          <Button form="gov-route-form" type="submit" loading={loading} icon={<Save size={16} />}>
            إضافة المسار
          </Button>
        </>
      }
    >
      <form id="gov-route-form" onSubmit={handleSubmit} className="flex flex-col gap-4">
        <Select
          label="من (اللجنة المرسِلة)"
          required
          value={fromId}
          onChange={(e) => {
            setFromId(e.target.value)
            setToId('')
            setError(null)
          }}
          placeholder="اختر..."
          options={fromOptions}
        />
        <Select
          label="إلى (الجهة المستلمة)"
          required
          value={toId}
          onChange={(e) => {
            setToId(e.target.value)
            setError(null)
          }}
          placeholder="اختر..."
          options={toOptions}
        />
        <fieldset className="flex flex-col gap-2">
          <legend className="mb-1 text-sm font-medium text-text-primary">يسمح بـ</legend>
          <label className="flex items-center gap-2 text-sm text-text-primary">
            <input type="checkbox" checked={allowTask} onChange={(e) => setAllowTask(e.target.checked)} />
            إسناد المهام
          </label>
          <label className="flex items-center gap-2 text-sm text-text-primary">
            <input type="checkbox" checked={allowDecision} onChange={(e) => setAllowDecision(e.target.checked)} />
            إحالة القرارات المعتمدة
          </label>
        </fieldset>
        {fromOptions.length === 0 && (
          <p className="text-xs text-text-muted">يُرجى إضافة لجنة دائمة كجهة أولًا لتظهر هنا.</p>
        )}
        {(error || serverError) && (
          <p className="rounded-sm border border-danger-border/30 bg-danger-bg px-3 py-2 text-sm font-medium text-danger">
            {error ?? serverError}
          </p>
        )}
      </form>
    </Modal>
  )
}
