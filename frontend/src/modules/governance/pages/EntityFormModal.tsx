/**
 * الهدف: نافذة إضافة جهة أو تعديلها (وحدة الحوكمة — المرحلة 1).
 *
 * المسؤولية:
 * - إضافة: اختيار النوع (لجنة دائمة / شخص / إدارة) ثم الهدف، واسم اختياري.
 * - تعديل: الاسم، وتغيير الشخص لجهة من نوع "شخص" (مثل تغيّر الرئيس التنفيذي).
 *
 * قواعد العمل: تُعرض اللجان الدائمة فقط، والمستخدمون النشطون فقط. والتحقق
 * النهائي في الباك-إند (هذه القوائم للعرض فقط).
 */
import { useEffect, useMemo, useState, type FormEvent } from 'react'
import { Save } from 'lucide-react'
import { Modal } from '@/components/ui/Modal'
import { Input } from '@/components/ui/Input'
import { Select } from '@/components/ui/Select'
import { Button } from '@/components/ui/Button'
import { useCommittees } from '@/hooks/useCommittees'
import { useUsers } from '@/hooks/useUsers'
import { useDepartments } from '@/hooks/useDepartments'
import { GOV_ENTITY_TYPE_LABEL, type GovEntity, type GovEntityCreatePayload, type GovEntityType, type GovEntityUpdatePayload } from '../types'

interface EntityFormModalProps {
  open: boolean
  onClose: () => void
  entity: GovEntity | null
  onCreate: (payload: GovEntityCreatePayload) => void
  onUpdate: (payload: GovEntityUpdatePayload) => void
  loading?: boolean
  serverError?: string | null
}

export function EntityFormModal({ open, onClose, entity, onCreate, onUpdate, loading, serverError }: EntityFormModalProps) {
  const isEdit = !!entity
  const [type, setType] = useState<GovEntityType>('committee')
  const [targetId, setTargetId] = useState('')
  const [name, setName] = useState('')
  const [error, setError] = useState<string | null>(null)

  const { data: committees } = useCommittees()
  const { data: users } = useUsers({ enabled: open })
  const { data: departments } = useDepartments({ enabled: open })

  useEffect(() => {
    if (!open) return
    setType(entity?.entity_type ?? 'committee')
    setTargetId(entity?.user_id ?? '')
    setName(entity?.name_ar ?? '')
    setError(null)
  }, [open, entity])

  const targetOptions = useMemo(() => {
    if (type === 'committee') {
      return (committees ?? [])
        .filter((c) => c.duration_type === 'permanent')
        .map((c) => ({ value: c.committee_id, label: c.name }))
    }
    if (type === 'user') {
      return (users ?? [])
        .filter((u) => u.status === 'active')
        .map((u) => ({ value: u.user_id, label: `${u.first_name} ${u.middle_name} ${u.last_name}` }))
    }
    return (departments ?? []).map((d) => ({ value: d.dep_id, label: d.name }))
  }, [type, committees, users, departments])

  function handleSubmit(e: FormEvent) {
    e.preventDefault()
    const trimmed = name.trim()
    if (trimmed && trimmed.length < 2) return setError('الاسم يجب أن يكون حرفين على الأقل')
    if (isEdit) {
      const payload: GovEntityUpdatePayload = {}
      if (trimmed && trimmed !== entity.name_ar) payload.name_ar = trimmed
      if (entity.entity_type === 'user' && targetId && targetId !== entity.user_id) payload.user_id = targetId
      return onUpdate(payload)
    }
    if (!targetId) return setError('يُرجى اختيار الجهة المطلوبة')
    const key = type === 'committee' ? 'committee_id' : type === 'user' ? 'user_id' : 'department_id'
    onCreate({ entity_type: type, [key]: targetId, ...(trimmed ? { name_ar: trimmed } : {}) })
  }

  const showTarget = !isEdit || entity?.entity_type === 'user'

  return (
    <Modal
      open={open}
      onClose={onClose}
      title={isEdit ? 'تعديل الجهة' : 'إضافة جهة'}
      description={isEdit ? `تعديل "${entity?.name_ar}"` : 'الجهة لجنة دائمة أو شخص أو إدارة، يُسند إليها أو منها'}
      size="sm"
      footer={
        <>
          <Button variant="ghost" onClick={onClose} disabled={loading}>
            إلغاء
          </Button>
          <Button form="gov-entity-form" type="submit" loading={loading} icon={<Save size={16} />}>
            {isEdit ? 'حفظ التعديلات' : 'إضافة الجهة'}
          </Button>
        </>
      }
    >
      <form id="gov-entity-form" onSubmit={handleSubmit} className="flex flex-col gap-4">
        {!isEdit && (
          <Select
            label="نوع الجهة"
            required
            value={type}
            onChange={(e) => {
              setType(e.target.value as GovEntityType)
              setTargetId('')
            }}
            options={(Object.keys(GOV_ENTITY_TYPE_LABEL) as GovEntityType[]).map((t) => ({
              value: t,
              label: GOV_ENTITY_TYPE_LABEL[t],
            }))}
          />
        )}
        {showTarget && (
          <Select
            label={type === 'committee' ? 'اللجنة الدائمة' : type === 'user' ? 'الشخص' : 'الإدارة'}
            required={!isEdit}
            value={targetId}
            onChange={(e) => {
              setTargetId(e.target.value)
              setError(null)
            }}
            placeholder="اختر..."
            options={targetOptions}
          />
        )}
        <Input
          label="الاسم الظاهر"
          placeholder={isEdit ? '' : 'اختياري — الافتراضي اسم اللجنة أو الشخص أو الإدارة'}
          value={name}
          onChange={(e) => setName(e.target.value)}
        />
        {(error || serverError) && (
          <p className="rounded-sm border border-danger-border/30 bg-danger-bg px-3 py-2 text-sm font-medium text-danger">
            {error ?? serverError}
          </p>
        )}
      </form>
    </Modal>
  )
}
