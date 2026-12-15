import { useRef, useState, type DragEvent } from 'react'
import { useMutation } from '@tanstack/react-query'
import { ImageUp, Loader2, PenLine, RefreshCw } from 'lucide-react'
import { cleanSignatureImage } from '@/api/userSignature'
import { Button } from '@/components/ui/Button'
import { cn, extractErrorMessage } from '@/lib/utils'

export type SignatureMethod = 'draw' | 'upload'

const ACCEPTED_TYPES = ['image/png', 'image/jpeg', 'image/webp']
const MAX_BYTES = 10 * 1024 * 1024

/**
 * الهدف: اختيار طريقة التوقيع — رسم أو رفع صورة (طلب صاحب المشروع 2026-12-13).
 * يستخدمه نموذج التوقيع على المحضر وصفحة "توقيعي".
 */
export function SignatureMethodSwitch({
  value,
  onChange,
}: {
  value: SignatureMethod
  onChange: (method: SignatureMethod) => void
}) {
  const options: { key: SignatureMethod; label: string; icon: typeof PenLine }[] = [
    { key: 'draw', label: 'رسم التوقيع', icon: PenLine },
    { key: 'upload', label: 'رفع صورة التوقيع', icon: ImageUp },
  ]
  return (
    <div role="tablist" aria-label="طريقة التوقيع" className="inline-flex rounded-sm border border-border-default bg-bg-elevated p-0.5">
      {options.map(({ key, label, icon: Icon }) => (
        <button
          key={key}
          type="button"
          role="tab"
          aria-selected={value === key}
          onClick={() => onChange(key)}
          className={cn(
            'flex items-center gap-1.5 rounded-xs px-3 py-1.5 text-xs font-semibold transition-colors',
            value === key ? 'bg-bg-surface text-brand-primary shadow-xs' : 'text-text-muted hover:text-text-primary',
          )}
        >
          <Icon size={14} />
          {label}
        </button>
      ))}
    </div>
  )
}

/**
 * الهدف:
 * رفع صورة توقيع (من الجوال أو السكانر) وإزالة خلفيتها بالخادم، مع معاينة
 * قبل الحفظ (طلب صاحب المشروع 2026-12-13).
 *
 * المدخلات:
 * - value: التوقيع بعد التنظيف (PNG data URL) أو null.
 * - onChange: يُستدعى بالتوقيع بعد التنظيف، أو null عند اختيار صورة جديدة.
 *
 * السلوك: اختيار ملف بالضغط أو بالسحب والإفلات ← فحص سريع للنوع والحجم ←
 * POST /users/me/signature/clean ← المعاينة. الحفظ نفسه بيد المستدعي (زر "حفظ").
 * التأثيرات الجانبية: طلب للخادم فقط، ما يُحفظ شي.
 */
export function SignatureImageUpload({
  value,
  onChange,
}: {
  value: string | null
  onChange: (image: string | null) => void
}) {
  const inputRef = useRef<HTMLInputElement | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [dragging, setDragging] = useState(false)
  const cleanMutation = useMutation({ mutationFn: cleanSignatureImage })

  function pick(file: File | undefined) {
    if (!file) return
    setError(null)
    // بعض الأجهزة ما ترسل نوع الملف — الخادم يتحقق منه على أي حال.
    if (file.type && !ACCEPTED_TYPES.includes(file.type)) {
      setError('صيغة الصورة غير مدعومة. الصيغ المسموحة: PNG وJPG وWEBP.')
      return
    }
    if (file.size > MAX_BYTES) {
      setError('حجم الصورة يتجاوز 10 ميجابايت.')
      return
    }
    onChange(null)
    cleanMutation.mutate(file, {
      onSuccess: (image) => onChange(image),
      onError: (err) => setError(extractErrorMessage(err)),
    })
  }

  function onDrop(e: DragEvent<HTMLDivElement>) {
    e.preventDefault()
    setDragging(false)
    pick(e.dataTransfer.files?.[0])
  }

  const openPicker = () => inputRef.current?.click()

  return (
    <div>
      <input
        ref={inputRef}
        type="file"
        accept={ACCEPTED_TYPES.join(',')}
        className="hidden"
        aria-label="اختيار صورة التوقيع"
        onChange={(e) => {
          pick(e.target.files?.[0])
          e.target.value = ''
        }}
      />

      {cleanMutation.isPending ? (
        <div className="flex h-48 flex-col items-center justify-center gap-2 rounded-md border border-border-default bg-white text-[#6B7280]">
          <Loader2 size={22} className="animate-spin" />
          <p className="text-sm">جارٍ إزالة خلفية الصورة...</p>
        </div>
      ) : value ? (
        <div className="flex flex-col gap-2">
          <div className="flex h-48 items-center justify-center rounded-md border border-border-default bg-white p-3">
            <img src={value} alt="معاينة التوقيع بعد إزالة الخلفية" className="max-h-full max-w-full object-contain" />
          </div>
          <div className="flex flex-wrap items-center justify-between gap-2">
            <p className="text-xs text-text-muted">تمت إزالة الخلفية. يُرجى مراجعة التوقيع قبل حفظه.</p>
            <Button type="button" size="sm" variant="secondary" icon={<RefreshCw size={13} />} onClick={openPicker}>
              اختيار صورة أخرى
            </Button>
          </div>
        </div>
      ) : (
        <div
          role="button"
          tabIndex={0}
          onClick={openPicker}
          onKeyDown={(e) => {
            if (e.key === 'Enter' || e.key === ' ') {
              e.preventDefault()
              openPicker()
            }
          }}
          onDragOver={(e) => {
            e.preventDefault()
            setDragging(true)
          }}
          onDragLeave={() => setDragging(false)}
          onDrop={onDrop}
          className={cn(
            'flex h-48 cursor-pointer flex-col items-center justify-center gap-2 rounded-md border border-dashed px-4 text-center transition-colors',
            dragging ? 'border-brand-primary bg-brand-primary/[0.05]' : 'border-border-default hover:border-brand-primary/50',
          )}
        >
          <div className="flex h-10 w-10 items-center justify-center rounded-full bg-brand-primary/10 text-brand-primary">
            <ImageUp size={18} />
          </div>
          <p className="text-sm font-semibold text-text-primary">اختيار صورة التوقيع</p>
          <p className="max-w-sm text-xs text-text-muted">
            يُرجى تصوير التوقيع على ورقة بيضاء وبإضاءة جيدة. الصيغ المسموحة: PNG وJPG وWEBP، بحد أقصى 10 ميجابايت.
          </p>
        </div>
      )}

      {error && <p className="mt-2 text-xs text-danger">{error}</p>}
    </div>
  )
}
