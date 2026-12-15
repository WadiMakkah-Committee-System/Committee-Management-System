/**
 * الهدف: صفحة تفاصيل مهمة جهة (/tasks/entity/:taskId) — وحدة الحوكمة، المرحلة 2.
 *
 * المسؤولية:
 * - من (الجهة + المرسل) ← إلى (الجهة + المسؤول)، الحالة، الأولوية، التواريخ.
 * - المسؤول في الجهة المستلمة: يغيّر الحالة ويرفع مرفقات ويرد.
 * - الطرف المُسنِد: يرى ويرد فقط. بقية الأعضاء: عرض فقط.
 * - المحادثة (الردود) والمسار الزمني للمهمة.
 *
 * الأمان: كل الأزرار للعرض فقط حسب can_respond/can_reply القادمة من الباك-إند،
 * والفحص الفعلي في الخادم. مهمة غير مرئية = 404 ⇒ حالة "غير موجودة".
 */
import { useEffect, useRef, useState } from 'react'
import { useNavigate, useParams } from 'react-router-dom'
import {
  ArrowLeft,
  ArrowRight,
  Download,
  History,
  MessageSquare,
  Paperclip,
  Pencil,
  Send,
  Trash2,
  Upload,
  Users2,
} from 'lucide-react'
import { Card } from '@/components/ui/Card'
import { Button } from '@/components/ui/Button'
import { Select } from '@/components/ui/Select'
import { Textarea } from '@/components/ui/Textarea'
import { PageSpinner } from '@/components/ui/Spinner'
import { FilePreviewModal } from '@/components/ui/FilePreviewModal'
import { ErrorState } from '@/components/ui/ErrorState'
import { EmptyState } from '@/components/ui/EmptyState'
import { ConfirmDialog } from '@/components/ui/ConfirmDialog'
import { TASK_STATUS_META, TaskPriorityBadge, TaskStatusBadge } from '@/components/ui/StatusBadge'
import { useToast } from '@/components/ui/Toast'
import { cn, extractErrorMessage, formatDate, formatDateTime } from '@/lib/utils'
import { fetchGovTaskAttachmentBlob } from '../api'
import {
  useAddGovTaskReply,
  useDeleteGovTaskReply,
  useEditGovTaskReply,
  useGovTask,
  useUpdateGovTaskStatus,
  useUploadGovTaskAttachment,
} from '../hooks'
import { GOV_TASK_LIMITS, type GovTaskEvent, type GovTaskReply, type GovTaskStatus } from '../types'

const EVENT_LABELS: Record<GovTaskEvent['event_type'], string> = {
  created: 'أُسندت المهمة',
  status_changed: 'تغيّرت الحالة',
  replied: 'رد جديد',
  reply_edited: 'تعديل رد',
  reply_deleted: 'حذف رد',
  attachment_added: 'أُرفق ملف',
}

function isNotFound(error: unknown): boolean {
  return (error as { response?: { status?: number } } | null)?.response?.status === 404
}

/** يعيد الرسم كل 15 ثانية حتى تختفي أزرار التعديل والحذف لما تنتهي مهلة التعديل — نفس AssignmentDetailPage.tsx. */
function useNow(intervalMs = 15_000): number {
  const [now, setNow] = useState(() => Date.now())
  useEffect(() => {
    const id = window.setInterval(() => setNow(Date.now()), intervalMs)
    return () => window.clearInterval(id)
  }, [intervalMs])
  return now
}

export function EntityTaskDetailPage() {
  const { taskId = '' } = useParams()
  const navigate = useNavigate()
  const { showToast } = useToast()
  // بلاغ لجين 2026-12: ردود المحادثة لا تظهر للطرف الآخر إلا بتحديث
  // الصفحة يدويًا — Polling كل 5 ثوانٍ بنفس نمط MeetingRoom.tsx
  // (refetchIntervalMs) بالضبط، فقط أثناء بقاء هذه الصفحة مفتوحة.
  const { data: task, isLoading, isError, error, refetch } = useGovTask(taskId, { refetchIntervalMs: 5_000 })
  const updateStatus = useUpdateGovTaskStatus(taskId)
  const addReply = useAddGovTaskReply(taskId)
  const upload = useUploadGovTaskAttachment(taskId)
  const editReply = useEditGovTaskReply(taskId)
  const deleteReply = useDeleteGovTaskReply(taskId)
  const now = useNow()
  const [reply, setReply] = useState('')
  const [editing, setEditing] = useState<{ replyId: string; body: string } | null>(null)
  const [deleting, setDeleting] = useState<GovTaskReply | null>(null)
  const fileInput = useRef<HTMLInputElement>(null)
  // معاينة مرفق بدل إجباره على التحميل أولًا (طلب لجين 2026-12).
  const [previewAttachment, setPreviewAttachment] = useState<{ attachment_id: string; file_name: string; mime_type: string } | null>(null)

  if (isLoading) return <PageSpinner />
  if (isError && isNotFound(error)) {
    return <EmptyState icon={<Users2 size={26} />} title="المهمة غير موجودة" description="قد لا تكون لديك صلاحية الاطلاع عليها" />
  }
  if (isError || !task) return <ErrorState onRetry={() => refetch()} />

  async function download(attachmentId: string, fileName: string) {
    try {
      const blob = await fetchGovTaskAttachmentBlob(taskId, attachmentId)
      const url = URL.createObjectURL(blob)
      const link = document.createElement('a')
      link.href = url
      link.download = fileName
      link.click()
      URL.revokeObjectURL(url)
    } catch (err) {
      showToast(extractErrorMessage(err), 'error')
    }
  }

  function changeStatus(status: GovTaskStatus) {
    updateStatus.mutate(status, {
      onSuccess: () => showToast('تم تحديث الحالة', 'success'),
      onError: (err) => showToast(extractErrorMessage(err), 'error'),
    })
  }

  function sendReply() {
    if (!reply.trim()) return
    addReply.mutate(reply.trim(), {
      onSuccess: () => {
        setReply('')
        showToast('تم إرسال الرد', 'success')
      },
      onError: (err) => showToast(extractErrorMessage(err), 'error'),
    })
  }

  function saveEdit() {
    if (!editing) return
    editReply.mutate(
      { replyId: editing.replyId, body: editing.body.trim() },
      {
        onSuccess: () => {
          setEditing(null)
          showToast('تم تعديل الرد', 'success')
        },
        onError: (err) => showToast(extractErrorMessage(err), 'error'),
      },
    )
  }

  function confirmDelete() {
    if (!deleting) return
    deleteReply.mutate(deleting.reply_id, {
      onSuccess: () => {
        setDeleting(null)
        showToast('تم حذف الرد', 'success')
      },
      onError: (err) => {
        setDeleting(null)
        showToast(extractErrorMessage(err), 'error')
      },
    })
  }

  const canEditNow = (r: GovTaskReply) => r.can_edit && !!r.editable_until && now < new Date(r.editable_until).getTime()

  function onFile(file: File | undefined) {
    if (!file) return
    upload.mutate(file, {
      onSuccess: () => showToast('تم رفع المرفق', 'success'),
      onError: (err) => showToast(extractErrorMessage(err), 'error'),
    })
    if (fileInput.current) fileInput.current.value = ''
  }

  return (
    <div className="flex flex-col gap-6">
      <div className="flex items-start gap-3">
        <button
          type="button"
          onClick={() => navigate('/tasks')}
          aria-label="العودة إلى المهام"
          className="mt-1 rounded-sm p-1 text-text-muted hover:bg-bg-app hover:text-text-primary"
        >
          <ArrowRight size={18} />
        </button>
        <div className="min-w-0 flex-1">
          <span className="mb-1 inline-flex items-center gap-1 rounded-xs bg-info-bg px-2 py-0.5 text-[11px] font-semibold text-info">
            <Users2 size={12} /> مهمة جهة
          </span>
          <h1 className="text-xl font-bold tracking-tight text-text-primary">{task.title}</h1>
          <div className="mt-2 flex flex-wrap items-center gap-2">
            <TaskStatusBadge status={task.status} />
            <TaskPriorityBadge priority={task.priority} />
          </div>
        </div>
      </div>

      <div className="grid grid-cols-1 gap-4 lg:grid-cols-3">
        <Card className="flex flex-col gap-4 p-4 lg:col-span-2">
          <div className="grid grid-cols-1 gap-3 sm:grid-cols-[1fr_auto_1fr] sm:items-center">
            <div className="rounded-sm border border-border-default p-3">
              <p className="text-[11px] text-text-muted">من</p>
              <p className="font-semibold text-text-primary">{task.from_entity.name_ar}</p>
              <p className="text-xs text-text-secondary">{task.sender?.full_name ?? '—'}</p>
            </div>
            <ArrowLeft size={18} className="mx-auto hidden text-info sm:block" />
            <div className="rounded-sm border border-info/40 border-r-4 border-r-info p-3">
              <p className="text-[11px] text-text-muted">إلى</p>
              <p className="font-semibold text-text-primary">{task.to_entity.name_ar}</p>
              <p className="text-xs text-text-secondary">
                {task.responsible ? `المسؤول: ${task.responsible.full_name}` : 'المسؤول: موظفو الجهة المخوّلون'}
              </p>
            </div>
          </div>
          {task.description && <p className="whitespace-pre-wrap text-sm text-text-primary">{task.description}</p>}
          <dl className="grid grid-cols-2 gap-3 text-sm sm:grid-cols-3">
            <div>
              <dt className="text-xs text-text-muted">تاريخ الإسناد</dt>
              <dd>{formatDate(task.created_at)}</dd>
            </div>
            <div>
              <dt className="text-xs text-text-muted">البداية</dt>
              <dd>{task.start_date ? formatDate(task.start_date) : '—'}</dd>
            </div>
            <div>
              <dt className="text-xs text-text-muted">النهاية</dt>
              <dd>{task.end_date ? formatDate(task.end_date) : '—'}</dd>
            </div>
          </dl>
          {task.can_respond && (
            <div className="w-full sm:w-56">
              <Select
                label="تحديث الحالة"
                value={task.status}
                disabled={updateStatus.isPending}
                onChange={(e) => changeStatus(e.target.value as GovTaskStatus)}
                options={(Object.keys(TASK_STATUS_META) as GovTaskStatus[]).map((s) => ({
                  value: s,
                  label: TASK_STATUS_META[s].label,
                }))}
              />
            </div>
          )}
          {!task.can_respond && !task.can_reply && (
            <p className="rounded-sm bg-bg-app px-3 py-2 text-xs text-text-muted">للاطلاع فقط — يتابع المهمة المسؤول في الجهة.</p>
          )}
        </Card>

        <Card className="flex flex-col gap-3 p-4">
          <div className="flex items-center justify-between">
            <h2 className="flex items-center gap-2 text-sm font-semibold text-text-primary">
              <Paperclip size={15} /> المرفقات
            </h2>
            {/* إصلاح 2026-12 (بلاغ لجين): الرفع متاح لطرفي المهمة كلاهما (المُسنِد
                والمسؤول بالجهة المستلمة)، لا المستلم فقط — راجعي can_reply
                بالباك-إند (نفس شرط زر "رد" تحديدًا، عمدًا لا شرط منفصل). */}
            {task.can_reply && (
              <>
                <input ref={fileInput} type="file" className="hidden" onChange={(e) => onFile(e.target.files?.[0])} />
                <Button size="sm" variant="ghost" loading={upload.isPending} icon={<Upload size={14} />} onClick={() => fileInput.current?.click()}>
                  رفع
                </Button>
              </>
            )}
          </div>
          {task.attachments.length === 0 ? (
            <p className="text-xs text-text-muted">لا توجد مرفقات</p>
          ) : (
            <ul className="flex flex-col gap-2">
              {task.attachments.map((a) => (
                <li key={a.attachment_id} className="flex items-center justify-between gap-2 text-sm">
                  <button
                    type="button"
                    onClick={() => setPreviewAttachment(a)}
                    className="min-w-0 text-right hover:underline"
                    title="معاينة"
                  >
                    <span className="block truncate text-text-primary">{a.file_name}</span>
                    <span className="text-[11px] text-text-muted">{a.uploaded_by_name} · {formatDate(a.created_at)}</span>
                  </button>
                  <button
                    type="button"
                    onClick={() => download(a.attachment_id, a.file_name)}
                    className="flex shrink-0 items-center gap-1 text-xs text-brand-primary hover:underline"
                  >
                    <Download size={13} /> تحميل
                  </button>
                </li>
              ))}
            </ul>
          )}
        </Card>
      </div>

      <div className="grid grid-cols-1 gap-4 lg:grid-cols-3">
        <Card className="flex flex-col gap-3 p-4 lg:col-span-2">
          <h2 className="flex items-center gap-2 text-sm font-semibold text-text-primary">
            <MessageSquare size={15} /> الردود
          </h2>
          {task.replies.length === 0 ? (
            <p className="text-xs text-text-muted">لا توجد ردود بعد</p>
          ) : (
            <ul className="flex flex-col gap-2">
              {task.replies.map((r) => (
                <li
                  key={r.reply_id}
                  className={cn(
                    'rounded-sm border p-3 text-sm',
                    r.author_side === 'incoming' ? 'border-info/30 bg-info-bg/40' : 'border-border-default bg-bg-surface',
                  )}
                >
                  <div className="mb-1 flex flex-wrap items-center justify-between gap-2 text-xs text-text-muted">
                    <span className="font-semibold text-text-secondary">
                      {r.author?.full_name ?? '—'} · {r.author_side === 'incoming' ? task.to_entity.name_ar : task.from_entity.name_ar}
                    </span>
                    <span>
                      {formatDateTime(r.created_at)}
                      {r.is_edited && !r.is_deleted && ' · معدّل'}
                    </span>
                  </div>
                  {r.is_deleted ? (
                    <p className="italic text-text-muted">تم حذف هذا الرد</p>
                  ) : editing?.replyId === r.reply_id ? (
                    <div className="flex flex-col gap-2">
                      <Textarea
                        rows={3}
                        maxLength={GOV_TASK_LIMITS.reply}
                        value={editing.body}
                        onChange={(e) => setEditing({ replyId: r.reply_id, body: e.target.value })}
                      />
                      <div className="flex justify-end gap-2">
                        <Button size="sm" variant="ghost" onClick={() => setEditing(null)}>
                          إلغاء
                        </Button>
                        <Button size="sm" loading={editReply.isPending} onClick={saveEdit}>
                          حفظ
                        </Button>
                      </div>
                    </div>
                  ) : (
                    <>
                      <p className="whitespace-pre-wrap text-text-primary">{r.body}</p>
                      {canEditNow(r) && (
                        <div className="mt-2 flex items-center gap-3 text-xs">
                          <button
                            type="button"
                            onClick={() => setEditing({ replyId: r.reply_id, body: r.body ?? '' })}
                            className="inline-flex items-center gap-1 text-text-muted hover:text-brand-primary"
                          >
                            <Pencil size={12} /> تعديل
                          </button>
                          <button
                            type="button"
                            onClick={() => setDeleting(r)}
                            className="inline-flex items-center gap-1 text-text-muted hover:text-danger"
                          >
                            <Trash2 size={12} /> حذف
                          </button>
                          <span className="text-text-muted">
                            متاح حتى {new Date(r.editable_until as string).toLocaleTimeString('ar-SA-u-nu-latn', { hour: '2-digit', minute: '2-digit' })}
                          </span>
                        </div>
                      )}
                    </>
                  )}
                </li>
              ))}
            </ul>
          )}
          {task.can_reply && (
            <div className="flex flex-col gap-2">
              <Textarea rows={3} value={reply} maxLength={GOV_TASK_LIMITS.reply} placeholder="أدخل نص الرد..." onChange={(e) => setReply(e.target.value)} />
              <div className="flex justify-end">
                <Button size="sm" icon={<Send size={14} />} loading={addReply.isPending} disabled={!reply.trim()} onClick={sendReply}>
                  إرسال الرد
                </Button>
              </div>
              <p className="text-[11px] text-text-muted">تقدرين تعدّلين ردك أو تحذفينه خلال {GOV_TASK_LIMITS.editMinutes} دقائق من إرساله.</p>
            </div>
          )}
        </Card>

        <Card className="flex flex-col gap-3 p-4">
          <h2 className="flex items-center gap-2 text-sm font-semibold text-text-primary">
            <History size={15} /> مسار المهمة
          </h2>
          <ol className="flex flex-col gap-2 border-r border-border-default pr-3">
            {task.events.map((e, i) => (
              <li key={`${e.created_at}-${i}`} className="text-xs">
                <p className="font-semibold text-text-primary">
                  {EVENT_LABELS[e.event_type]}
                  {e.event_type === 'status_changed' && e.details.new && ` ← ${TASK_STATUS_META[e.details.new as GovTaskStatus]?.label ?? e.details.new}`}
                </p>
                <p className="text-text-muted">
                  {e.actor_name ?? '—'} · {formatDateTime(e.created_at)}
                </p>
              </li>
            ))}
          </ol>
        </Card>
      </div>

      {previewAttachment && (
        <FilePreviewModal
          open
          onClose={() => setPreviewAttachment(null)}
          fileName={previewAttachment.file_name}
          mimeType={previewAttachment.mime_type}
          fetchBlob={() => fetchGovTaskAttachmentBlob(taskId as string, previewAttachment.attachment_id)}
          onDownload={() => download(previewAttachment.attachment_id, previewAttachment.file_name)}
        />
      )}

      <ConfirmDialog
        open={!!deleting}
        onClose={() => setDeleting(null)}
        onConfirm={confirmDelete}
        title="حذف الرد"
        description="يختفي الرد من المحادثة، ويظهر مكانه «تم حذف هذا الرد»."
        confirmLabel="حذف"
        loading={deleteReply.isPending}
      />
    </div>
  )
}
