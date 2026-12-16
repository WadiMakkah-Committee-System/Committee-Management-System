/**
 * الهدف: صفحة القرار المسند (/decisions/assigned/:assignmentId) — وحدة الحوكمة، DEC-ASG-FR-040..044.
 *
 * المسؤولية:
 * - القرار (اسمه ولجنته وتاريخ اعتماده وتواريخه ومرفقاته) ومن ← إلى، وملاحظة الإسناد ومرفقاته.
 * - الحالة: يغيّرها المسؤول في الجهة المستلمة فقط (can_respond).
 * - المحادثة للطرفين مع مرفقات. صاحب الرد يعدّله أو يحذفه خلال 10 دقائق (مثل الواتساب).
 * - مسار الإسناد (من غيّر الحالة أو رد، ومتى).
 * الأمان: الخادم يرجع 404 لمن لا يرى الإسناد، ويفحص كل إجراء.
 */
import { useEffect, useRef, useState } from 'react'
import { useNavigate, useParams } from 'react-router-dom'
import {
  ArrowLeft,
  ArrowRight,
  Download,
  FileText,
  Forward,
  History,
  MessageSquare,
  Paperclip,
  Pencil,
  Send,
  Trash2,
  Upload,
} from 'lucide-react'
import { Card } from '@/components/ui/Card'
import { Button } from '@/components/ui/Button'
import { Select } from '@/components/ui/Select'
import { Textarea } from '@/components/ui/Textarea'
import { PageSpinner } from '@/components/ui/Spinner'
import { ErrorState } from '@/components/ui/ErrorState'
import { EmptyState } from '@/components/ui/EmptyState'
import { ConfirmDialog } from '@/components/ui/ConfirmDialog'
import { TASK_STATUS_META, TaskStatusBadge } from '@/components/ui/StatusBadge'
import { useToast } from '@/components/ui/Toast'
import { FilePreviewModal } from '@/components/ui/FilePreviewModal'
import { cn, extractErrorMessage, formatDate, formatDateTime } from '@/lib/utils'
import { fetchAssignmentFileBlob } from '../../api'
import {
  useAddAssignmentAttachment,
  useAddAssignmentReply,
  useDecisionAssignment,
  useDeleteAssignmentReply,
  useEditAssignmentReply,
  useUpdateAssignmentStatus,
} from '../../hooks'
import { GOV_DECISION_LIMITS, type GovAssignmentEvent, type GovAssignmentStatus, type GovReply } from '../../types'
import { FilePicker } from '../../components/decisions/shared'
import { decisionDatesText, downloadBlob, senderText } from '../../components/decisions/utils'

const EVENT_LABELS: Record<GovAssignmentEvent['event_type'], string> = {
  created: 'أُسند القرار',
  status_changed: 'تغيّرت الحالة',
  replied: 'رد جديد',
  reply_edited: 'تعديل رد',
  reply_deleted: 'حذف رد',
  attachment_added: 'أُرفق ملف',
}

function isNotFound(error: unknown): boolean {
  return (error as { response?: { status?: number } } | null)?.response?.status === 404
}

/** يعيد الرسم كل 15 ثانية حتى تختفي أزرار التعديل والحذف لما تنتهي مهلة الـ 10 دقائق. */
function useNow(intervalMs = 15_000): number {
  const [now, setNow] = useState(() => Date.now())
  useEffect(() => {
    const id = window.setInterval(() => setNow(Date.now()), intervalMs)
    return () => window.clearInterval(id)
  }, [intervalMs])
  return now
}

export function AssignmentDetailPage() {
  const { assignmentId = '' } = useParams()
  const navigate = useNavigate()
  const { showToast } = useToast()
  const { data: a, isLoading, isError, error, refetch } = useDecisionAssignment(assignmentId, {
    refetchIntervalMs: 5_000,
  })
  const updateStatus = useUpdateAssignmentStatus(assignmentId)
  const addReply = useAddAssignmentReply(assignmentId)
  const addAttachment = useAddAssignmentAttachment(assignmentId)
  const editReply = useEditAssignmentReply(assignmentId)
  const deleteReply = useDeleteAssignmentReply(assignmentId)
  const now = useNow()

  const [body, setBody] = useState('')
  const [files, setFiles] = useState<File[]>([])
  const [editing, setEditing] = useState<{ replyId: string; body: string } | null>(null)
  const [deleting, setDeleting] = useState<GovReply | null>(null)
  const fileInput = useRef<HTMLInputElement>(null)
  // معاينة مرفق بالنقر عليه بدل التحميل الإجباري (طلب لجين 2026-12-08 — نفس مهام الجهات).
  const [previewFile, setPreviewFile] = useState<
    { kind: 'attachments' | 'decision-documents'; fileId: string; fileName: string; mimeType: string } | null
  >(null)

  if (isLoading) return <PageSpinner />
  if (isError && isNotFound(error)) {
    return <EmptyState icon={<Forward size={26} />} title="القرار المسند غير موجود" description="قد لا تكون لديك صلاحية الاطلاع عليه" />
  }
  if (isError || !a) return <ErrorState onRetry={() => refetch()} />
  const assignment = a

  async function download(kind: 'attachments' | 'decision-documents', fileId: string, fileName: string) {
    try {
      downloadBlob(await fetchAssignmentFileBlob(assignmentId, kind, fileId), fileName)
    } catch (err) {
      showToast(extractErrorMessage(err), 'error')
    }
  }

  function onFile(file: File | undefined) {
    if (!file) return
    addAttachment.mutate(file, {
      onSuccess: () => showToast('تم رفع المرفق', 'success'),
      onError: (err) => showToast(extractErrorMessage(err), 'error'),
    })
    if (fileInput.current) fileInput.current.value = ''
  }

  function changeStatus(status: GovAssignmentStatus) {
    updateStatus.mutate(status, {
      onSuccess: () => showToast('تم تحديث الحالة', 'success'),
      onError: (err) => showToast(extractErrorMessage(err), 'error'),
    })
  }

  function send() {
    if (!body.trim() && files.length === 0) return
    addReply.mutate(
      { body: body.trim(), files },
      {
        onSuccess: () => {
          setBody('')
          setFiles([])
        },
        onError: (err) => showToast(extractErrorMessage(err), 'error'),
      },
    )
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

  const d = assignment.decision
  const sideName = (r: GovReply) => (r.author_side === 'incoming' ? assignment.to_entity.name_ar : assignment.from_entity.name_ar)
  const canEditNow = (r: GovReply) => r.can_edit && !!r.editable_until && now < new Date(r.editable_until).getTime()

  return (
    <div className="flex flex-col gap-6">
      <div className="flex items-start gap-3">
        <button
          type="button"
          onClick={() => navigate('/decisions')}
          aria-label="العودة إلى القرارات المسندة"
          className="mt-1 rounded-sm p-1 text-text-muted hover:bg-bg-app hover:text-text-primary"
        >
          <ArrowRight size={18} />
        </button>
        <div className="min-w-0 flex-1">
          <span className="mb-1 inline-flex items-center gap-1 rounded-xs bg-info-bg px-2 py-0.5 text-[11px] font-semibold text-info">
            <Forward size={12} /> قرار مسند — نهائي
          </span>
          <h1 className="text-xl font-bold tracking-tight text-text-primary">{d.title}</h1>
          <div className="mt-2 flex flex-wrap items-center gap-2">
            <TaskStatusBadge status={assignment.status} />
            {assignment.completed_at && <span className="text-xs text-text-muted">اكتمل {formatDate(assignment.completed_at)}</span>}
          </div>
        </div>
      </div>

      <div className="grid grid-cols-1 gap-4 lg:grid-cols-3">
        <Card className="flex flex-col gap-4 p-4 lg:col-span-2">
          <div className="grid grid-cols-1 gap-3 sm:grid-cols-[1fr_auto_1fr] sm:items-center">
            <div className="rounded-sm border border-border-default p-3">
              <p className="text-[11px] text-text-muted">من</p>
              <p className="font-semibold text-text-primary">{assignment.from_entity.name_ar}</p>
              <p className="text-xs text-text-secondary">
                {assignment.sender ? senderText(assignment.sender_role, assignment.sender.full_name) : '—'}
              </p>
            </div>
            <ArrowLeft size={18} className="mx-auto hidden text-info sm:block" />
            <div className="rounded-sm border border-info/40 border-r-4 border-r-info p-3">
              <p className="text-[11px] text-text-muted">إلى</p>
              <p className="font-semibold text-text-primary">{assignment.to_entity.name_ar}</p>
              <p className="text-xs text-text-secondary">
                {assignment.responsible ? `المسؤول: ${assignment.responsible.full_name}` : 'المسؤول: المخوّلون في الجهة'}
              </p>
            </div>
          </div>
          <dl className="grid grid-cols-2 gap-3 text-sm sm:grid-cols-4">
            <div>
              <dt className="text-xs text-text-muted">اللجنة</dt>
              <dd>{d.committee_name}</dd>
            </div>
            <div>
              <dt className="text-xs text-text-muted">تاريخ الاعتماد</dt>
              <dd>{formatDate(d.approved_at)}</dd>
            </div>
            <div>
              <dt className="text-xs text-text-muted">فترة التنفيذ</dt>
              <dd>{decisionDatesText(d.start_date, d.end_date)}</dd>
            </div>
            <div>
              <dt className="text-xs text-text-muted">تاريخ الإسناد</dt>
              <dd>{formatDate(assignment.created_at)}</dd>
            </div>
          </dl>
          {d.meeting_title && <p className="text-xs text-text-muted">من اجتماع: {d.meeting_title}</p>}
          {assignment.note && (
            <div className="rounded-sm bg-bg-app p-3">
              <p className="mb-1 text-xs text-text-muted">ملاحظة الإسناد</p>
              <p className="whitespace-pre-wrap text-sm text-text-primary">{assignment.note}</p>
            </div>
          )}
          {assignment.can_respond && (
            <div className="w-full sm:w-56">
              <Select
                label="تحديث الحالة"
                value={assignment.status}
                disabled={updateStatus.isPending}
                onChange={(e) => changeStatus(e.target.value as GovAssignmentStatus)}
                options={(Object.keys(TASK_STATUS_META) as GovAssignmentStatus[]).map((s) => ({
                  value: s,
                  label: TASK_STATUS_META[s].label,
                }))}
              />
            </div>
          )}
          {!assignment.can_respond && !assignment.can_reply && (
            <p className="rounded-sm bg-bg-app px-3 py-2 text-xs text-text-muted">للاطلاع فقط — يتابع القرار المسؤول في الجهة.</p>
          )}
        </Card>

        <Card className="flex flex-col gap-3 p-4">
          <div className="flex items-center justify-between">
            <h2 className="flex items-center gap-2 text-sm font-semibold text-text-primary">
              <Paperclip size={15} /> المرفقات
            </h2>
            {/* رفع مرفق إداري مستقل بلا رد (طلب لجين 2026-12-08، نفس can_reply بالضبط). */}
            {assignment.can_reply && (
              <>
                <input ref={fileInput} type="file" className="hidden" onChange={(e) => onFile(e.target.files?.[0])} />
                <Button
                  size="sm"
                  variant="ghost"
                  loading={addAttachment.isPending}
                  icon={<Upload size={14} />}
                  onClick={() => fileInput.current?.click()}
                >
                  رفع
                </Button>
              </>
            )}
          </div>
          {assignment.decision_documents.length === 0 && assignment.attachments.length === 0 ? (
            <p className="text-xs text-text-muted">لا توجد مرفقات</p>
          ) : (
            <ul className="flex flex-col gap-2">
              {assignment.decision_documents.map((doc) => (
                <li key={doc.document_id} className="flex items-center justify-between gap-2 text-sm">
                  <button
                    type="button"
                    onClick={() => setPreviewFile({ kind: 'decision-documents', fileId: doc.document_id, fileName: doc.file_name, mimeType: doc.mime_type })}
                    className="flex min-w-0 items-center gap-1.5 text-right hover:underline"
                    title="معاينة"
                  >
                    <FileText size={13} className="shrink-0 text-text-muted" />
                    <span className="truncate">{doc.file_name}</span>
                    <span className="shrink-0 text-[11px] text-text-muted">(مرفق القرار)</span>
                  </button>
                  <button
                    type="button"
                    onClick={() => download('decision-documents', doc.document_id, doc.file_name)}
                    className="flex shrink-0 items-center gap-1 text-xs text-brand-primary hover:underline"
                  >
                    <Download size={13} /> تحميل
                  </button>
                </li>
              ))}
              {assignment.attachments.map((f) => (
                <li key={f.attachment_id} className="flex items-center justify-between gap-2 text-sm">
                  <button
                    type="button"
                    onClick={() => setPreviewFile({ kind: 'attachments', fileId: f.attachment_id, fileName: f.file_name, mimeType: f.mime_type })}
                    className="min-w-0 text-right hover:underline"
                    title="معاينة"
                  >
                    <span className="block truncate text-text-primary">{f.file_name}</span>
                    <span className="text-[11px] text-text-muted">
                      {f.uploaded_by_name} · {formatDate(f.created_at)}
                    </span>
                  </button>
                  <button
                    type="button"
                    onClick={() => download('attachments', f.attachment_id, f.file_name)}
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
            <MessageSquare size={15} /> المحادثة
          </h2>
          {assignment.replies.length === 0 ? (
            <p className="text-xs text-text-muted">لا توجد ردود بعد</p>
          ) : (
            <ul className="flex flex-col gap-2">
              {assignment.replies.map((r) => (
                <li
                  key={r.reply_id}
                  className={cn(
                    'rounded-sm border p-3 text-sm',
                    r.is_deleted
                      ? 'border-dashed border-border-default bg-bg-app'
                      : r.author_side === 'incoming'
                        ? 'border-info/30 bg-info-bg/40'
                        : 'border-border-default bg-bg-surface',
                  )}
                >
                  <div className="mb-1 flex flex-wrap items-center justify-between gap-2 text-xs text-text-muted">
                    <span className="font-semibold text-text-secondary">
                      {r.author?.full_name ?? '—'} · {sideName(r)}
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
                        maxLength={GOV_DECISION_LIMITS.reply}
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
                      {r.body && <p className="whitespace-pre-wrap text-text-primary">{r.body}</p>}
                      {r.attachments.length > 0 && (
                        <ul className="mt-2 flex flex-col gap-1">
                          {r.attachments.map((f) => (
                            <li key={f.attachment_id}>
                              <button
                                type="button"
                                onClick={() => setPreviewFile({ kind: 'attachments', fileId: f.attachment_id, fileName: f.file_name, mimeType: f.mime_type })}
                                className="inline-flex items-center gap-1 text-xs text-brand-primary hover:underline"
                                title="معاينة"
                              >
                                <Paperclip size={12} /> {f.file_name}
                              </button>
                            </li>
                          ))}
                        </ul>
                      )}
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
          {assignment.can_reply && (
            <div className="flex flex-col gap-2 border-t border-border-default pt-3">
              <Textarea
                rows={3}
                value={body}
                maxLength={GOV_DECISION_LIMITS.reply}
                placeholder="أدخل نص الرد..."
                onChange={(e) => setBody(e.target.value)}
              />
              <FilePicker files={files} onChange={setFiles} label="مرفقات الرد (اختياري)" disabled={addReply.isPending} />
              <div className="flex justify-end">
                <Button
                  size="sm"
                  icon={<Send size={14} />}
                  loading={addReply.isPending}
                  disabled={!body.trim() && files.length === 0}
                  onClick={send}
                >
                  إرسال
                </Button>
              </div>
              <p className="text-[11px] text-text-muted">يمكن تعديل الرد أو حذفه خلال {GOV_DECISION_LIMITS.editMinutes} دقائق من إرساله.</p>
            </div>
          )}
        </Card>

        <Card className="flex flex-col gap-3 p-4">
          <h2 className="flex items-center gap-2 text-sm font-semibold text-text-primary">
            <History size={15} /> مسار الإسناد
          </h2>
          <ol className="flex flex-col gap-2 border-r border-border-default pr-3">
            {assignment.events.map((e, i) => (
              <li key={`${e.created_at}-${i}`} className="text-xs">
                <p className="font-semibold text-text-primary">
                  {EVENT_LABELS[e.event_type] ?? e.event_type}
                  {e.event_type === 'status_changed' &&
                    typeof e.details.new === 'string' &&
                    ` ← ${TASK_STATUS_META[e.details.new as GovAssignmentStatus]?.label ?? e.details.new}`}
                  {e.event_type === 'attachment_added' && typeof e.details.file_name === 'string' && `: ${e.details.file_name}`}
                </p>
                <p className="text-text-muted">
                  {e.actor_name ?? '—'} · {formatDateTime(e.created_at)}
                </p>
              </li>
            ))}
          </ol>
        </Card>
      </div>

      <ConfirmDialog
        open={!!deleting}
        onClose={() => setDeleting(null)}
        onConfirm={confirmDelete}
        title="حذف الرد"
        description="يختفي الرد ومرفقاته من المحادثة، ويظهر مكانه «تم حذف هذا الرد»."
        confirmLabel="حذف"
        loading={deleteReply.isPending}
      />

      {previewFile && (
        <FilePreviewModal
          open
          onClose={() => setPreviewFile(null)}
          fileName={previewFile.fileName}
          mimeType={previewFile.mimeType}
          fetchBlob={() => fetchAssignmentFileBlob(assignmentId, previewFile.kind, previewFile.fileId)}
          onDownload={() => download(previewFile.kind, previewFile.fileId, previewFile.fileName)}
        />
      )}
    </div>
  )
}
