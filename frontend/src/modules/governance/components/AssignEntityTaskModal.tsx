/**
 * الهدف: نافذة "إسناد مهمة لجهة" (وحدة الحوكمة — المرحلة 2).
 *
 * المدخلات (Props): open/onClose، options (لجاني التي أُسند منها + جهاتها المسموحة).
 * التأثيرات الجانبية: POST /governance/tasks ثم تحديث قوائم مهام الجهات.
 *
 * قواعد العمل (والتحقق النهائي في الباك-إند):
 * - الجهات المعروضة = المسارات النشطة فقط (لا إسناد للأعلى).
 * - تاريخا البداية والنهاية اختياريان، والنهاية لا تسبق البداية.
 * - مرفق اختياري عند الإسناد (طلب لجين 2026-12): إنشاء المهمة أولًا ثم رفع
 *   المرفق في خطوة ثانية إن وُجد — نفس نمط useCreateReferral بالمرحلة 3
 *   بالضبط (فشل رفع المرفق لا يفشّل الإسناد نفسه، فقط تحذير بالتوست).
 */
import { useEffect, useState, type FormEvent } from 'react'
import { Paperclip, Send } from 'lucide-react'
import { Modal } from '@/components/ui/Modal'
import { Select } from '@/components/ui/Select'
import { Input } from '@/components/ui/Input'
import { Textarea } from '@/components/ui/Textarea'
import { DateField } from '@/components/ui/DateField'
import { Button } from '@/components/ui/Button'
import { useToast } from '@/components/ui/Toast'
import { extractErrorMessage } from '@/lib/utils'
import { useCreateGovTask } from '../hooks'
import type { GovAssignOption, GovTaskPriority } from '../types'

interface Props {
  open: boolean
  onClose: () => void
  options: GovAssignOption[]
}

export function AssignEntityTaskModal({ open, onClose, options }: Props) {
  const { showToast } = useToast()
  const create = useCreateGovTask()
  const [committeeId, setCommitteeId] = useState('')
  const [targetId, setTargetId] = useState('')
  const [title, setTitle] = useState('')
  const [description, setDescription] = useState('')
  const [priority, setPriority] = useState<GovTaskPriority>('medium')
  const [startDate, setStartDate] = useState('')
  const [endDate, setEndDate] = useState('')
  const [file, setFile] = useState<File | null>(null)
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    if (!open) return
    setCommitteeId(options.length === 1 ? options[0].committee_id : '')
    setTargetId('')
    setTitle('')
    setDescription('')
    setPriority('medium')
    setStartDate('')
    setEndDate('')
    setFile(null)
    setError(null)
  }, [open, options])

  const targets = options.find((o) => o.committee_id === committeeId)?.targets ?? []

  function handleSubmit(e: FormEvent) {
    e.preventDefault()
    if (!committeeId || !targetId) return setError('يُرجى اختيار اللجنة المُسنِدة والجهة المستلمة')
    if (title.trim().length < 2) return setError('عنوان المهمة قصير جدًا')
    if (startDate && endDate && endDate < startDate) return setError('تاريخ النهاية قبل تاريخ البداية')
    create.mutate(
      {
        payload: {
          from_committee_id: committeeId,
          to_entity_id: targetId,
          title: title.trim(),
          description: description.trim() || undefined,
          priority,
          start_date: startDate || null,
          end_date: endDate || null,
        },
        file,
      },
      {
        onSuccess: ({ task, attachmentError }) => {
          if (attachmentError) {
            showToast(`تم إسناد المهمة، لكن تعذّر رفع المرفق: ${extractErrorMessage(attachmentError)}`, 'error')
          } else {
            showToast(`تم إسناد المهمة إلى ${task.to_entity.name_ar}`, 'success')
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
      title="إسناد مهمة لجهة"
      description="تصل المهمة لكل أعضاء الجهة للاطلاع، ويتابعها المسؤول فيها"
      footer={
        <>
          <Button variant="ghost" onClick={onClose} disabled={create.isPending}>
            إلغاء
          </Button>
          <Button form="gov-assign-form" type="submit" loading={create.isPending} icon={<Send size={16} />}>
            إسناد
          </Button>
        </>
      }
    >
      <form id="gov-assign-form" onSubmit={handleSubmit} className="flex flex-col gap-4">
        {options.length > 1 && (
          <Select
            label="من (اللجنة المُسنِدة)"
            required
            value={committeeId}
            onChange={(e) => {
              setCommitteeId(e.target.value)
              setTargetId('')
              setError(null)
            }}
            placeholder="اختر..."
            options={options.map((o) => ({ value: o.committee_id, label: o.committee_name }))}
          />
        )}
        <Select
          label="إلى (الجهة)"
          required
          value={targetId}
          onChange={(e) => {
            setTargetId(e.target.value)
            setError(null)
          }}
          placeholder="اختر..."
          options={targets.map((t) => ({ value: t.entity_id, label: t.name_ar }))}
        />
        <Input label="عنوان المهمة" required value={title} maxLength={255} onChange={(e) => setTitle(e.target.value)} />
        <Textarea label="الوصف (اختياري)" rows={3} value={description} maxLength={5000} onChange={(e) => setDescription(e.target.value)} />
        <Select
          label="الأولوية"
          value={priority}
          onChange={(e) => setPriority(e.target.value as GovTaskPriority)}
          options={[
            { value: 'low', label: 'منخفضة' },
            { value: 'medium', label: 'متوسطة' },
            { value: 'high', label: 'عالية' },
          ]}
        />
        <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
          <DateField label="تاريخ البداية (اختياري)" value={startDate} onChange={setStartDate} />
          <DateField label="تاريخ النهاية (اختياري)" value={endDate} onChange={setEndDate} min={startDate || undefined} />
        </div>
        <div className="flex flex-col gap-2">
          <label className="flex items-center gap-1.5 text-sm font-medium text-text-primary">
            <Paperclip size={14} />
            مرفق (اختياري)
          </label>
          <input
            type="file"
            onChange={(e) => setFile(e.target.files?.[0] ?? null)}
            className="text-sm text-text-secondary file:ml-3 file:rounded-sm file:border-0 file:bg-brand-primary/10 file:px-3 file:py-1.5 file:text-xs file:font-semibold file:text-brand-primary"
          />
          {file && <p className="text-xs text-text-muted">تم اختيار: {file.name}</p>}
        </div>
        {error && (
          <p className="rounded-sm border border-danger-border/30 bg-danger-bg px-3 py-2 text-sm font-medium text-danger">{error}</p>
        )}
      </form>
    </Modal>
  )
}
