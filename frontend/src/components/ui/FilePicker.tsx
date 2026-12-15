/**
 * الهدف: اختيار عدة ملفات قبل إرسالها مع إمكانية إزالة أي ملف (نسخة النواة من
 * FilePicker وحدة الحوكمة — النواة ما تستورد من الوحدات).
 *
 * المدخلات: files (المختارة حاليًا)، onChange، maxFiles (الحد الأقصى)، label، disabled.
 * المخرجات: قائمة الملفات بعد الإضافة أو الإزالة عبر onChange (لا تتجاوز maxFiles).
 * ملاحظة: حجم الملف ونوعه يفحصهما الخادم.
 */
import { useRef } from 'react'
import { Paperclip, X } from 'lucide-react'

interface FilePickerProps {
  files: File[]
  onChange: (files: File[]) => void
  maxFiles: number
  label?: string
  disabled?: boolean
}

export function FilePicker({ files, onChange, maxFiles, label = 'المرفقات (اختياري)', disabled }: FilePickerProps) {
  const input = useRef<HTMLInputElement>(null)
  const full = files.length >= maxFiles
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
        <span className="text-[11px] text-text-muted">بحد أقصى {maxFiles} ملفات</span>
        <input
          ref={input}
          type="file"
          multiple
          className="hidden"
          aria-label={label}
          onChange={(e) => {
            const picked = Array.from(e.target.files ?? [])
            onChange([...files, ...picked].slice(0, maxFiles))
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
                disabled={disabled}
                onClick={() => onChange(files.filter((_, j) => j !== i))}
                className="text-text-muted hover:text-danger disabled:opacity-50"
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
