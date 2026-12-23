import { useEffect, useState } from 'react'
import { Send } from 'lucide-react'
import { Modal } from './Modal'
import { Button } from './Button'
import { Textarea } from './Textarea'

interface NoteConfirmDialogProps {
  open: boolean
  onClose: () => void
  /** note = null لو تُركت فارغة. */
  onConfirm: (note: string | null) => void
  title: string
  description: string
  /** تسمية حقل الملاحظة. غيابها = تأكيد بلا حقل ملاحظة. */
  noteLabel?: string
  confirmLabel: string
  loading?: boolean
  errorMessage?: string | null
}

/**
 * الهدف: تأكيد إرسال مع ملاحظة اختيارية للمستلم (قرار 2026-12-23) — مثل إرسال
 * طلب تشكيل اللجنة. للسبب الإلزامي (إرجاع/رفض) راجعي ReasonConfirmDialog.
 * الحد 1000 حرف يطابق CommitteeRequestNote بالباك-إند.
 */
export function NoteConfirmDialog({
  open,
  onClose,
  onConfirm,
  title,
  description,
  noteLabel,
  confirmLabel,
  loading,
  errorMessage,
}: NoteConfirmDialogProps) {
  const [note, setNote] = useState('')

  useEffect(() => {
    if (open) setNote('')
  }, [open])

  return (
    <Modal
      open={open}
      onClose={onClose}
      title={title}
      size="sm"
      footer={
        <>
          <Button variant="ghost" onClick={onClose} disabled={loading}>
            إلغاء
          </Button>
          <Button onClick={() => onConfirm(note.trim() || null)} loading={loading}>
            {confirmLabel}
          </Button>
        </>
      }
    >
      <div className="flex gap-3">
        <div className="flex h-10 w-10 shrink-0 items-center justify-center rounded-full bg-brand-primary/10 text-brand-primary">
          <Send size={18} />
        </div>
        <div className="flex flex-1 flex-col gap-3">
          <p className="text-sm leading-relaxed text-text-secondary">{description}</p>
          {noteLabel && (
            <Textarea
              label={`${noteLabel} (اختيارية)`}
              value={note}
              onChange={(e) => setNote(e.target.value)}
              maxLength={1000}
              rows={3}
            />
          )}
          {errorMessage && (
            <p className="rounded-sm border border-danger-border/30 bg-danger-bg px-3 py-2 text-sm font-medium text-danger">
              {errorMessage}
            </p>
          )}
        </div>
      </div>
    </Modal>
  )
}
