/**
 * الهدف: أجزاء صغيرة مشتركة بين شاشات إسناد القرارات (وحدة الحوكمة — g0004).
 *
 * المسؤولية:
 * - FilePicker: اختيار حتى 5 ملفات مع إزالة أي ملف قبل الإرسال.
 * - TargetChecklist: اختيار جهة أو أكثر (checkbox).
 */
import { useRef } from 'react'
import { Paperclip, X } from 'lucide-react'
import { cn } from '@/lib/utils'
import { GOV_DECISION_LIMITS, GOV_ENTITY_TYPE_LABEL, type GovEntityBrief } from '../../types'

interface FilePickerProps {
  files: File[]
  onChange: (files: File[]) => void
  label?: string
  disabled?: boolean
}

/** اختيار ملفات متعددة (حتى GOV_DECISION_LIMITS.files) — الحجم يفحصه الخادم. */
export function FilePicker({ files, onChange, label = 'مرفقات (اختياري)', disabled }: FilePickerProps) {
  const input = useRef<HTMLInputElement>(null)
  const full = files.length >= GOV_DECISION_LIMITS.files
  return (
    <div className="flex flex-col gap-1.5">
      <span className="text-sm font-medium text-text-primary">{label}</span>
      <div className="flex flex-wrap items-center gap-2">
        <button
          type="button"
          disabled={disabled || full}
          onClick={() => input.current?.click()}
          className="inline-flex items-center gap-1.5 rounded-sm border border-dashed border-border-default px-3 py-1.5 text-xs font-semibold text-brand-primary transition-colors hover:bg-bg-app disabled:cursor-not-allowed disabled:opacity-50"
        >
          <Paperclip size={13} /> إضافة ملف
        </button>
        <span className="text-[11px] text-text-muted">حتى {GOV_DECISION_LIMITS.files} ملفات</span>
        <input
          ref={input}
          type="file"
          multiple
          className="hidden"
          onChange={(e) => {
            const picked = Array.from(e.target.files ?? [])
            onChange([...files, ...picked].slice(0, GOV_DECISION_LIMITS.files))
            e.target.value = ''
          }}
        />
      </div>
      {files.length > 0 && (
        <ul className="flex flex-col gap-1">
          {files.map((f, i) => (
            <li key={`${f.name}-${i}`} className="flex items-center justify-between gap-2 rounded-xs bg-bg-app px-2 py-1 text-xs">
              <span className="truncate">{f.name}</span>
              <button
                type="button"
                aria-label={`إزالة ${f.name}`}
                onClick={() => onChange(files.filter((_, j) => j !== i))}
                className="text-text-muted hover:text-danger"
              >
                <X size={13} />
              </button>
            </li>
          ))}
        </ul>
      )}
    </div>
  )
}

interface TargetChecklistProps {
  targets: GovEntityBrief[]
  selected: Set<string>
  onToggle: (entityId: string) => void
  error?: string | null
}

/** "إلى" — جهة أو أكثر. كل جهة = إسناد مستقل لكل قرار. */
export function TargetChecklist({ targets, selected, onToggle, error }: TargetChecklistProps) {
  return (
    <fieldset className="flex flex-col gap-1.5">
      <legend className="mb-1 text-sm font-medium text-text-primary">
        إلى (جهة أو أكثر)<span className="text-danger"> *</span>
      </legend>
      {targets.length === 0 ? (
        <p className="rounded-sm bg-bg-app px-3 py-2 text-xs text-text-muted">
          لا توجد جهات متاحة — المسارات تُضبط من صفحة "مسارات الإسناد"، أو سبق الإسناد لكل الجهات.
        </p>
      ) : (
        <div className="grid grid-cols-1 gap-1.5 sm:grid-cols-2">
          {targets.map((t) => {
            const checked = selected.has(t.entity_id)
            return (
              <label
                key={t.entity_id}
                className={cn(
                  'flex cursor-pointer items-center gap-2 rounded-sm border px-3 py-2 text-sm transition-colors',
                  checked ? 'border-brand-primary bg-brand-primary/5' : 'border-border-default hover:bg-bg-app',
                )}
              >
                <input type="checkbox" className="accent-brand-primary" checked={checked} onChange={() => onToggle(t.entity_id)} />
                <span className="min-w-0 flex-1 truncate font-medium text-text-primary">{t.name_ar}</span>
                <span className="text-[11px] text-text-muted">{GOV_ENTITY_TYPE_LABEL[t.entity_type]}</span>
              </label>
            )
          })}
        </div>
      )}
      {error && <p className="text-xs font-medium text-danger">{error}</p>}
    </fieldset>
  )
}
