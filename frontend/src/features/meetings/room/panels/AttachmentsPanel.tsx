import { useRef, useState } from 'react'
import { Download, FileText, Loader2, MonitorUp, Paperclip, Square, Trash2, Upload } from 'lucide-react'
import { Button } from '@/components/ui/Button'
import { EmptyState } from '@/components/ui/EmptyState'
import { Spinner } from '@/components/ui/Spinner'
import { useToast } from '@/components/ui/Toast'
import {
  useDeleteMeetingAttachment,
  useDownloadMeetingAttachment,
  useMeetingAttachmentPermissions,
  useMeetingAttachments,
  useOpenMeetingAttachment,
  useUploadMeetingAttachment,
} from '@/hooks/useMeetings'
import { cn, extractErrorMessage, formatFileSize } from '@/lib/utils'
import type { MeetingAttachment } from '@/types'
import { presentableKind, type PresentControls } from '../presentable'

/** ملف قيد الرفع فعليًا — يُعرض كصف مؤقت بقائمة المرفقات مع مؤشر تحميل،
 * لأن الرفع (خصوصًا لملفات كبيرة) قد يأخذ وقتًا محسوسًا ولا يوجد أي
 * تغذية راجعة مرئية أثناءه غير زر "إضافة" نفسه (بلاغ المستخدمة
 * 2026-09-21: ما يظهر شيء يدل إن العملية شغالة أثناء رفع الملف). */
interface UploadingFile {
  localId: string
  name: string
  size: number
}

/**
 * مرفقات الاجتماع داخل غرفة الاجتماع (رفع/فتح/تنزيل/حذف).
 * أُزيل زر "مشاركة الشاشة" 2026-11-02 مع إزالة Agora — مشاركة الشاشة تتم
 * الآن من داخل Microsoft Teams نفسه (افتحي المرفق ثم شاركيه من تيمز).
 * تحديث 2026-11-30: زر "اعرض" لعرض المرفق على شاشات كل الحاضرين داخل المنصة
 * (present — اجتماعات Agora فقط؛ غير مُمرَّر ⇒ ما يظهر الزر).
 */
export function AttachmentsPanel({ meetingId, present }: { meetingId: string; present?: PresentControls }) {
  // بلاغ لاما 2026-11-03: زر "إضافة" كان يظهر لكل الأعضاء — الحين حسب الصلاحية
  // الفعلية من الباك-إند (نظامية + دور اللجنة)، ونفس الشي لزر الحذف.
  const permissionsQuery = useMeetingAttachmentPermissions(meetingId)
  const canAdd = permissionsQuery.data?.can_add ?? false
  const canDelete = permissionsQuery.data?.can_delete ?? false
  const { showToast } = useToast()
  const attachmentsQuery = useMeetingAttachments(meetingId)
  const uploadMutation = useUploadMeetingAttachment()
  const downloadMutation = useDownloadMeetingAttachment()
  const openMutation = useOpenMeetingAttachment()
  const deleteMutation = useDeleteMeetingAttachment()
  const fileInputRef = useRef<HTMLInputElement | null>(null)
  const [uploadingFiles, setUploadingFiles] = useState<UploadingFile[]>([])
  const [presentBusyId, setPresentBusyId] = useState<string | null>(null)

  async function handlePresent(attachment: MeetingAttachment, isPresenting: boolean) {
    if (!present) return
    setPresentBusyId(attachment.document_id)
    try {
      await (isPresenting ? present.onStopPresenting() : present.onPresent(attachment))
    } finally {
      setPresentBusyId(null)
    }
  }

  function handleFilesSelected(files: FileList | null) {
    if (!files || files.length === 0) return
    Array.from(files).forEach((file) => {
      const localId = `${Date.now()}-${Math.random().toString(36).slice(2)}`
      setUploadingFiles((prev) => [...prev, { localId, name: file.name, size: file.size }])

      uploadMutation.mutate(
        { meetingId, file, kind: 'attachment', title: file.name },
        {
          onError: (err) => {
            setUploadingFiles((prev) => prev.filter((f) => f.localId !== localId))
            showToast(extractErrorMessage(err), 'error')
          },
          onSuccess: () => {
            setUploadingFiles((prev) => prev.filter((f) => f.localId !== localId))
            showToast(`تمت إضافة ${file.name}`)
          },
        },
      )
    })
  }

  async function handleOpen(documentId: string) {
    try {
      await openMutation.mutateAsync({ meetingId, documentId })
    } catch (err) {
      showToast(extractErrorMessage(err), 'error')
    }
  }

  async function handleDownload(documentId: string) {
    try {
      await downloadMutation.mutateAsync({ meetingId, documentId })
    } catch (err) {
      showToast(extractErrorMessage(err), 'error')
    }
  }

  async function handleDelete(documentId: string) {
    try {
      await deleteMutation.mutateAsync({ meetingId, documentId })
      showToast('تم حذف المرفق')
    } catch (err) {
      showToast(extractErrorMessage(err), 'error')
    }
  }

  const attachments = attachmentsQuery.data ?? []

  return (
    <div className="flex h-full flex-col">
      <div className="flex items-center justify-between border-b border-border-default p-3">
        <p className="text-[13px] font-semibold text-text-primary">المرفقات ({attachments.length})</p>
        {canAdd && (
        <Button
          size="sm"
          variant="secondary"
          icon={<Upload size={14} />}
          loading={uploadingFiles.length > 0}
          onClick={() => fileInputRef.current?.click()}
        >
          {uploadingFiles.length > 0 ? `جارٍ رفع ${uploadingFiles.length} ملف...` : 'إضافة'}
        </Button>
        )}
        <input
          ref={fileInputRef}
          type="file"
          multiple
          className="hidden"
          onChange={(e) => {
            handleFilesSelected(e.target.files)
            e.target.value = ''
          }}
        />
      </div>

      <div className="flex-1 overflow-y-auto p-3">
        {attachmentsQuery.isLoading && uploadingFiles.length === 0 ? (
          <div className="flex justify-center py-8">
            <Spinner />
          </div>
        ) : attachments.length === 0 && uploadingFiles.length === 0 ? (
          <EmptyState icon={<Paperclip size={22} />} title="لا توجد مرفقات بعد" />
        ) : (
          <ul className="flex flex-col gap-2">
            {uploadingFiles.map((f) => (
              <li
                key={f.localId}
                className="flex items-center gap-2.5 rounded-md border border-dashed border-border-default bg-bg-elevated p-2.5"
              >
                <div className="flex h-9 w-9 shrink-0 items-center justify-center rounded-sm bg-brand-primary/10 text-brand-primary">
                  <Spinner size={15} />
                </div>
                <div className="min-w-0 flex-1">
                  <p className="truncate text-[12px] font-semibold text-text-primary">{f.name}</p>
                  <p className="text-[10px] text-text-muted">{formatFileSize(f.size)} · جارٍ الرفع...</p>
                </div>
              </li>
            ))}
            {attachments.map((attachment) => (
              <li
                key={attachment.document_id}
                className="flex items-center gap-2.5 rounded-md border border-border-default bg-bg-surface p-2.5"
              >
                <div className="flex h-9 w-9 shrink-0 items-center justify-center rounded-sm bg-brand-primary/10 text-brand-primary">
                  <FileText size={15} />
                </div>
                <button
                  type="button"
                  onClick={() => handleOpen(attachment.document_id)}
                  className="min-w-0 flex-1 text-right"
                  title="فتح للمعاينة"
                >
                  <p className="truncate text-[12px] font-semibold text-text-primary hover:underline">
                    {attachment.file_name}
                  </p>
                  <p className="text-[10px] text-text-muted">
                    {formatFileSize(attachment.file_size_bytes)} · {attachment.uploaded_by.first_name}{' '}
                    {attachment.uploaded_by.last_name}
                  </p>
                </button>
                <div className="flex shrink-0 items-center gap-0.5">
                  {present?.canPresent && presentableKind(attachment.file_name, attachment.mime_type) && (
                    <button
                      type="button"
                      disabled={presentBusyId === attachment.document_id}
                      onClick={() =>
                        void handlePresent(attachment, present.presentingDocumentId === attachment.document_id)
                      }
                      className={cn(
                        'ml-1 flex h-7 items-center gap-1 rounded-full px-2.5 text-[11px] font-semibold transition-all active:scale-95 disabled:opacity-60',
                        present.presentingDocumentId === attachment.document_id
                          ? 'bg-danger/10 text-danger hover:bg-danger/20'
                          : 'bg-brand-primary text-white hover:brightness-110',
                      )}
                      title={
                        present.presentingDocumentId === attachment.document_id
                          ? 'إنهاء العرض عند الكل'
                          : 'عرض الملف على شاشات كل الحاضرين'
                      }
                    >
                      {presentBusyId === attachment.document_id ? (
                        <Loader2 size={12} className="animate-spin" />
                      ) : present.presentingDocumentId === attachment.document_id ? (
                        <Square size={10} className="fill-current" />
                      ) : (
                        <MonitorUp size={12} />
                      )}
                      {present.presentingDocumentId === attachment.document_id ? 'إنهاء' : 'اعرض'}
                    </button>
                  )}
                  <button
                    onClick={() => handleDownload(attachment.document_id)}
                    className="rounded-sm p-1.5 text-text-muted transition-colors hover:bg-bg-elevated hover:text-text-primary"
                    aria-label="تحميل"
                    title="تحميل"
                  >
                    <Download size={13} />
                  </button>
                  {canDelete && (
                  <button
                    onClick={() => handleDelete(attachment.document_id)}
                    className="rounded-sm p-1.5 text-text-muted transition-colors hover:bg-danger-bg hover:text-danger"
                    aria-label="حذف"
                    title="حذف"
                  >
                    <Trash2 size={13} />
                  </button>
                  )}
                </div>
              </li>
            ))}
          </ul>
        )}
      </div>
    </div>
  )
}
