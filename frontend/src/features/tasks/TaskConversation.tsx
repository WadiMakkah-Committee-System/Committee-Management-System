/**
 * الهدف: محادثات المهمة (migration 0055 — طلب صاحب المشروع 2026-12-13) بنفس
 * تصميم وسلوك محادثة إسناد القرارات في وحدة الحوكمة (AssignmentDetailPage).
 *
 * المسؤولية:
 * - المحادثة مربوطة بالشخص المكلّف (2026-12-14): لكل مكلّف محادثته. الرئيس والأمين
 *   يتنقّلون بين محادثات المكلّفين (الحالي والسابقين)، والمكلّف يشوف محادثته فقط.
 *   محادثات المكلّفين السابقين للقراءة فقط.
 * - عرض الردود بالترتيب الزمني: طرف اللجنة (الرئيس وأمين السر) بلون، والمكلّف بلون آخر.
 * - الرد نص أو مرفقات (حتى 5) أو الاثنين. صاحب الرد يعدّله أو يحذفه خلال 10 دقائق.
 * - المهمة المكتملة: المحادثة للقراءة فقط، مع توضيح السبب.
 * - مرفقات الرد: الضغط عليها يفتح PDF والصور بالعارض، وغيرها يُنزَّل.
 *
 * المدخلات: taskId. الصفحة تعرض المكوّن للأطراف فقط (الرئيس، أمين السر، المكلّف الحالي أو السابق).
 * الأمان: الخادم يفحص المشاركة والمهلة والقفل في كل طلب (والقاعدة تفرضها أيضًا).
 */
import { useEffect, useState } from 'react'
import { MessageSquare, Paperclip, Pencil, Send, Trash2 } from 'lucide-react'
import { Card } from '@/components/ui/Card'
import { Button } from '@/components/ui/Button'
import { Textarea } from '@/components/ui/Textarea'
import { Skeleton } from '@/components/ui/Skeleton'
import { ConfirmDialog } from '@/components/ui/ConfirmDialog'
import { FilePicker } from '@/components/ui/FilePicker'
import { useToast } from '@/components/ui/Toast'
import { useFilePreview } from '@/hooks/useFilePreview'
import { useAddTaskReply, useDeleteTaskReply, useEditTaskReply, useTaskConversation } from '@/hooks/useTasks'
import { fetchTaskReplyAttachmentBlob } from '@/api/tasks'
import { cn, extractErrorMessage, formatDateTime, formatTime } from '@/lib/utils'
import type { TaskReply, TaskReplyAttachment } from '@/types'

/** يعيد الرسم كل 15 ثانية حتى تختفي أزرار التعديل والحذف عند انتهاء المهلة. */
function useNow(intervalMs = 15_000): number {
  const [now, setNow] = useState(() => Date.now())
  useEffect(() => {
    const id = window.setInterval(() => setNow(Date.now()), intervalMs)
    return () => window.clearInterval(id)
  }, [intervalMs])
  return now
}

/** ينزّل الملف باسمه الأصلي. */
function saveBlob(blob: Blob, fileName: string) {
  const url = URL.createObjectURL(blob)
  const link = document.createElement('a')
  link.href = url
  link.download = fileName
  link.click()
  URL.revokeObjectURL(url)
}

export function TaskConversation({ taskId }: { taskId: string }) {
  const { showToast } = useToast()
  const filePreview = useFilePreview()
  // null = المحادثة الافتراضية (المكلّف الحالي، أو محادثة المكلّف السابق نفسه له).
  const [selected, setSelected] = useState<string | null>(null)
  const { data: convo, isLoading, isError, refetch } = useTaskConversation(taskId, selected, true)
  const addReply = useAddTaskReply(taskId, selected)
  const editReply = useEditTaskReply(taskId, selected)
  const deleteReply = useDeleteTaskReply(taskId, selected)
  const now = useNow()

  const [body, setBody] = useState('')
  const [files, setFiles] = useState<File[]>([])
  const [editing, setEditing] = useState<{ replyId: string; body: string } | null>(null)
  const [deleting, setDeleting] = useState<TaskReply | null>(null)

  async function download(file: TaskReplyAttachment) {
    try {
      const { blob, fileName } = await fetchTaskReplyAttachmentBlob(taskId, file.attachment_id)
      saveBlob(blob, fileName || file.file_name)
    } catch (err) {
      showToast(extractErrorMessage(err), 'error')
    }
  }

  function openFile(file: TaskReplyAttachment) {
    if (filePreview.canPreview(file.file_name, file.mime_type)) {
      filePreview.openPreview({
        fileName: file.file_name,
        mimeType: file.mime_type,
        fileKey: `task-reply-${file.attachment_id}`,
        fetchBlob: () => fetchTaskReplyAttachmentBlob(taskId, file.attachment_id).then((r) => r.blob),
        onDownload: () => void download(file),
      })
    } else {
      void download(file)
    }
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

  function selectThread(assigneeId: string, isCurrent: boolean) {
    setEditing(null)
    setSelected(isCurrent ? null : assigneeId)
  }

  const canEditNow = (r: TaskReply) =>
    r.can_edit && !!r.editable_until && now < new Date(r.editable_until).getTime()

  return (
    <Card className="flex flex-col gap-3" aria-label="محادثة المهمة">
      <div>
        <h2 className="flex items-center gap-2 text-sm font-semibold text-text-primary">
          <MessageSquare size={15} /> المحادثة
        </h2>
        <p className="mt-1 text-xs text-text-muted">بين رئيس اللجنة وأمين سرها والمكلّف بالمهمة. لكل مكلّف محادثته الخاصة.</p>
      </div>

      {convo && convo.threads.length > 1 && (
        <div className="flex flex-wrap gap-2" role="tablist" aria-label="محادثات المكلّفين">
          {convo.threads.map((t) => {
            const active = t.assignee.user_id === convo.thread.assignee.user_id
            return (
              <button
                key={t.assignee.user_id}
                type="button"
                role="tab"
                aria-selected={active}
                onClick={() => selectThread(t.assignee.user_id, t.is_current)}
                className={cn(
                  'inline-flex items-center gap-1.5 rounded-full border px-3 py-1 text-xs transition-colors',
                  active
                    ? 'border-brand-primary bg-brand-primary/10 font-semibold text-brand-primary'
                    : 'border-border-default text-text-secondary hover:bg-bg-app',
                )}
              >
                <span>{t.assignee.full_name}</span>
                <span className={cn('text-[11px]', active ? 'text-brand-primary/80' : 'text-text-muted')}>
                  · {t.is_current ? 'المكلّف الحالي' : 'مكلّف سابق'}
                </span>
              </button>
            )
          })}
        </div>
      )}

      {isLoading ? (
        <div className="flex flex-col gap-2">
          <Skeleton className="h-16 w-full" />
          <Skeleton className="h-16 w-4/5" />
        </div>
      ) : isError || !convo ? (
        <div className="flex items-center justify-between gap-2 rounded-sm bg-danger-bg px-3 py-2 text-xs text-danger">
          <span>تعذّر تحميل المحادثة.</span>
          <button type="button" onClick={() => refetch()} className="font-semibold underline">
            إعادة المحاولة
          </button>
        </div>
      ) : (
        <>
          {convo.replies.length === 0 ? (
            <p className="text-xs text-text-muted">لا توجد ردود حتى الآن.</p>
          ) : (
            <ul className="flex flex-col gap-2">
              {convo.replies.map((r) => (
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
                      {r.author?.full_name ?? '—'}
                      {r.author?.role_label && ` · ${r.author.role_label}`}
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
                        aria-label="تعديل نص الرد"
                        maxLength={convo.max_chars}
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
                      {r.body && <p className="whitespace-pre-wrap break-words text-text-primary">{r.body}</p>}
                      {r.attachments.length > 0 && (
                        <ul className="mt-2 flex flex-col gap-1">
                          {r.attachments.map((f) => (
                            <li key={f.attachment_id}>
                              <button
                                type="button"
                                onClick={() => openFile(f)}
                                className="inline-flex max-w-full items-center gap-1 text-xs text-brand-primary hover:underline"
                                title={f.file_name}
                              >
                                <Paperclip size={12} className="shrink-0" />
                                <span className="truncate">{f.file_name}</span>
                              </button>
                            </li>
                          ))}
                        </ul>
                      )}
                      {canEditNow(r) && (
                        <div className="mt-2 flex flex-wrap items-center gap-3 text-xs">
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
                          <span className="text-text-muted">متاح حتى الساعة {formatTime(r.editable_until)}</span>
                        </div>
                      )}
                    </>
                  )}
                </li>
              ))}
            </ul>
          )}

          {convo.can_reply ? (
            <div className="flex flex-col gap-2 border-t border-border-default pt-3">
              <Textarea
                rows={3}
                aria-label="نص الرد"
                value={body}
                maxLength={convo.max_chars}
                placeholder="أدخل نص الرد..."
                disabled={addReply.isPending}
                onChange={(e) => setBody(e.target.value)}
              />
              <FilePicker
                files={files}
                onChange={setFiles}
                maxFiles={convo.max_files}
                label="مرفقات الرد (اختياري)"
                disabled={addReply.isPending}
              />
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
              <p className="text-[11px] text-text-muted">
                يمكن تعديل الرد أو حذفه خلال {convo.edit_window_minutes} دقائق من إرساله.
              </p>
            </div>
          ) : (
            convo.read_only_reason && (
              <p className="rounded-sm bg-bg-app px-3 py-2 text-xs text-text-muted">{convo.read_only_reason}</p>
            )
          )}
        </>
      )}

      <ConfirmDialog
        open={!!deleting}
        onClose={() => setDeleting(null)}
        onConfirm={confirmDelete}
        title="حذف الرد"
        description="سيُزال الرد ومرفقاته من المحادثة، ويظهر مكانه «تم حذف هذا الرد»."
        confirmLabel="حذف"
        loading={deleteReply.isPending}
      />
      {filePreview.modal}
    </Card>
  )
}
