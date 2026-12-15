import { useEffect, useState, type ReactNode } from 'react'
import { useNavigate, useParams } from 'react-router-dom'
import {
  ArrowRight,
  Building2,
  ChevronDown,
  ChevronUp,
  Download,
  Globe2,
  Pencil,
  Trash2,
  Users2,
  UserRound,
} from 'lucide-react'
import { useAuthStore } from '@/store/authStore'
import {
  useDeleteDocument,
  useDocumentDetail,
  useDocumentPublishTargets,
  useDownloadDocument,
  useUpdateDocument,
} from '@/hooks/useDocuments'
import { useDocumentCategories } from '@/hooks/useDocumentCategories'
import { useUsers } from '@/hooks/useUsers'
import { Card } from '@/components/ui/Card'
import { Button } from '@/components/ui/Button'
import { Skeleton } from '@/components/ui/Skeleton'
import { ErrorState } from '@/components/ui/ErrorState'
import { ConfirmDialog } from '@/components/ui/ConfirmDialog'
import { useToast } from '@/components/ui/Toast'
import { FileViewer } from '@/components/ui/FileViewer'
import { fetchDocumentBlob } from '@/api/documents'
import { DocumentFormModal, type DocumentFormSubmitValues } from './DocumentFormModal'
import { DocumentChatPanel } from './DocumentChatPanel'
import { useDocumentChatSession } from '@/hooks/useDocumentChat'
import { cn, extractErrorMessage, formatDateTime, formatFileSize } from '@/lib/utils'
import type { Document } from '@/types'

/**
 * صفحة وثيقة واحدة — الضغط على الوثيقة بالقائمة يفتح هذي الصفحة.
 *
 * التخطيط (طلب صاحب المشروع 2026-12-13): الوثيقة نفسها معروضة بأغلب الصفحة
 * (FileViewer: PDF والصور؛ Word/Excel وغيرها رسالة وزر تنزيل)، وجنبها عمود
 * فيه التفاصيل مختصرة ("عرض كل التفاصيل" للباقي) والمساعد الذكي تحتها. على
 * الجوال: الوثيقة أول، ثم التفاصيل، ثم المساعد.
 *
 * الأزرار (تنزيل/تعديل/حذف) كل واحد يظهر فقط حسب صلاحية المستخدم الفعلية
 * (بلا تجاوز تلقائي لـsuper_admin، مطابقةً للباك-إند)، وحالة التعديل/الحذف
 * محلية بالصفحة نفسها (نفس فكرة DepartmentDetailPage).
 *
 * العرض يجلب الملف من مسار التنزيل نفسه (الخادم يفحص صلاحية الوصول)، ويبقى
 * بالذاكرة دقيقتين عشان الرجوع للصفحة ما يعيد تنزيله.
 */
export function DocumentDetailPage() {
  const { documentId } = useParams<{ documentId: string }>()
  const navigate = useNavigate()
  const user = useAuthStore((s) => s.user)
  const { showToast } = useToast()

  const { data: doc, isLoading, isError, refetch } = useDocumentDetail(documentId)

  // الصفحة تبدأ من فوق: التنقّل داخل التطبيق يحتفظ بموضع التمرير من قائمة
  // الوثائق، فعلى الجوال كانت الوثيقة تنفتح وأعلاها (العنوان وأدوات العارض) مخفي.
  useEffect(() => {
    window.scrollTo(0, 0)
  }, [documentId])
  const chatSession = useDocumentChatSession(documentId)
  const [formOpen, setFormOpen] = useState(false)
  // بيانات نموذج التعديل فقط — تُجلب عند فتحه (تحسين أداء 2026-10-24).
  // إدارات ولجان الرفع مُصفَّاة مسبقًا حسب مبدأ أقل صلاحية ممكنة — راجعي
  // نفس التعليق في DocumentsPage.tsx.
  const { data: categories } = useDocumentCategories({ enabled: formOpen })
  const { data: publishTargets } = useDocumentPublishTargets({ enabled: formOpen })
  const { data: users } = useUsers({ enabled: formOpen })

  const updateMutation = useUpdateDocument()
  const deleteMutation = useDeleteDocument()
  const downloadMutation = useDownloadDocument()

  const [formError, setFormError] = useState<string | null>(null)
  const [deleteOpen, setDeleteOpen] = useState(false)
  const [deleteError, setDeleteError] = useState<string | null>(null)

  const permissions = user?.permissions ?? []
  const canUpdate = permissions.includes('documents.update')
  const canDelete = permissions.includes('documents.delete')
  const canDownload = permissions.includes('documents.download')
  // نفس صلاحية الباك-إند لـPOST /documents/{id}/ask (documents.view) — بلا
  // تجاوز تلقائي لـsuper_admin، مطابقةً لبقية أزرار الصفحة.
  const canAskDocument = permissions.includes('documents.view')

  function handleEdit(values: DocumentFormSubmitValues) {
    if (!doc) return
    setFormError(null)
    updateMutation.mutate(
      { documentId: doc.document_id, payload: values },
      {
        onSuccess: () => {
          setFormOpen(false)
          showToast('تم تحديث بيانات الوثيقة بنجاح', 'success')
        },
        onError: (err) => setFormError(extractErrorMessage(err)),
      },
    )
  }

  function handleDelete() {
    if (!doc) return
    setDeleteError(null)
    deleteMutation.mutate(doc.document_id, {
      onSuccess: () => {
        showToast('تم حذف الوثيقة بنجاح', 'success')
        navigate('/documents')
      },
      onError: (err) => setDeleteError(extractErrorMessage(err)),
    })
  }

  function handleDownload() {
    if (!doc) return
    downloadMutation.mutate(
      { documentId: doc.document_id, fileName: doc.file_name },
      { onError: (err) => showToast(extractErrorMessage(err), 'error') },
    )
  }

  if (isLoading) {
    return (
      <div className="flex flex-col gap-6">
        <Skeleton className="h-8 w-48" />
        <Skeleton className="h-40" />
      </div>
    )
  }

  if (isError || !doc) {
    return <ErrorState onRetry={() => refetch()} />
  }

  return (
    <div className="flex flex-col gap-5">
      <div className="flex flex-col items-start justify-between gap-4 sm:flex-row sm:items-center">
        <div className="flex min-w-0 items-start gap-3">
          <button
            onClick={() => navigate('/documents')}
            className="mt-1 flex h-8 w-8 shrink-0 items-center justify-center rounded-sm text-text-muted transition-colors hover:bg-bg-elevated hover:text-text-primary"
            aria-label="العودة إلى الوثائق"
          >
            <ArrowRight size={18} />
          </button>
          <div className="min-w-0">
            <h1 className="text-xl font-bold tracking-tight text-text-primary sm:text-[1.6rem] sm:leading-tight">{doc.title}</h1>
            <p className="mt-1 truncate text-sm text-text-muted">{doc.file_name}</p>
          </div>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          {canDownload && (
            <Button variant="secondary" icon={<Download size={16} />} onClick={handleDownload} loading={downloadMutation.isPending}>
              تنزيل
            </Button>
          )}
          {canUpdate && (
            <Button
              variant="secondary"
              icon={<Pencil size={16} />}
              onClick={() => {
                setFormError(null)
                setFormOpen(true)
              }}
            >
              تعديل
            </Button>
          )}
          {canDelete && (
            <Button variant="danger" icon={<Trash2 size={16} />} onClick={() => setDeleteOpen(true)}>
              حذف
            </Button>
          )}
        </div>
      </div>

      <div className="flex flex-col gap-5 lg:flex-row lg:items-start">
        <section aria-label="محتوى الوثيقة" className="h-[70vh] min-h-[360px] min-w-0 flex-1 lg:h-[calc(100vh-12rem)]">
          <FileViewer
            fill
            fileName={doc.file_name}
            mimeType={doc.mime_type}
            fileKey={`document-${doc.document_id}`}
            keepForMs={120_000}
            fetchBlob={() => fetchDocumentBlob(doc.document_id)}
            onDownload={canDownload ? handleDownload : undefined}
          />
        </section>

        <aside aria-label="تفاصيل الوثيقة" className="flex w-full shrink-0 flex-col gap-5 lg:sticky lg:top-6 lg:h-[calc(100vh-12rem)] lg:w-[380px] lg:overflow-y-auto">
          {/* بدون المساعد الذكي فيه مساحة، فالتفاصيل تنفتح كاملة من البداية. */}
          <DocumentInfoCard key={doc.document_id} doc={doc} defaultExpanded={!canAskDocument} />
          {canAskDocument && (
            <DocumentChatPanel session={chatSession} className="h-[520px] shrink-0 lg:h-auto lg:min-h-[340px] lg:flex-1" />
          )}
        </aside>
      </div>

      <DocumentFormModal
        open={formOpen}
        onClose={() => setFormOpen(false)}
        document={doc}
        categories={categories ?? []}
        departments={publishTargets?.departments ?? []}
        committees={publishTargets?.committees ?? []}
        users={users ?? []}
        onSubmitCreate={() => {}}
        onSubmitEdit={handleEdit}
        loading={updateMutation.isPending}
        serverError={formError}
      />

      <ConfirmDialog
        open={deleteOpen}
        onClose={() => setDeleteOpen(false)}
        onConfirm={handleDelete}
        title="حذف الوثيقة"
        description={`هل أنت متأكد من حذف "${doc.title}"؟ لا يمكن التراجع عن هذا الإجراء.`}
        confirmLabel="حذف الوثيقة"
        loading={deleteMutation.isPending}
        errorMessage={deleteError}
      />
    </div>
  )
}

/** حقل واحد بالتفاصيل: عنوان صغير وتحته القيمة. */
function InfoField({ label, children }: { label: string; children: ReactNode }) {
  return (
    <div className="min-w-0">
      <p className="text-xs font-bold text-text-secondary">{label}</p>
      <div className="mt-1 text-sm text-text-primary">{children}</div>
    </div>
  )
}

/**
 * تفاصيل الوثيقة بالعمود الجانبي (2026-12-13).
 * مختصرة افتراضيًا: الوصف بثلاث أسطر، والتصنيف والحجم والرافع وتاريخ الرفع،
 * وملخص نطاق الرؤية. "عرض كل التفاصيل" يكشف الوصف كامل وآخر تعديل ونطاق
 * الرؤية بالأسماء (إدارات/لجان/مستخدمون، مع شارة اللجنة المنتهية).
 *
 * المدخلات: doc — الوثيقة. defaultExpanded — تنفتح كاملة من البداية (لما ما
 * فيه مساعد ذكي بالعمود).
 */
function DocumentInfoCard({ doc, defaultExpanded }: { doc: Document; defaultExpanded: boolean }) {
  const [expanded, setExpanded] = useState(defaultExpanded)
  const hasRestrictedScope =
    doc.visible_departments.length > 0 || doc.visible_committees.length > 0 || doc.visible_users.length > 0

  return (
    <Card className="flex shrink-0 flex-col gap-4">
      <InfoField label="الوصف">
        <p className={cn(!expanded && 'line-clamp-3')}>{doc.description || 'لا يوجد وصف'}</p>
      </InfoField>

      <div className="grid grid-cols-2 gap-x-4 gap-y-3">
        <InfoField label="التصنيف">{doc.category?.name ?? 'بدون تصنيف'}</InfoField>
        <InfoField label="حجم الملف">{formatFileSize(doc.file_size_bytes)}</InfoField>
        <InfoField label="الرافع">
          <span className="flex items-center gap-1.5">
            <UserRound size={13} className="shrink-0" />
            <span className="truncate">
              {doc.uploader.first_name} {doc.uploader.last_name}
            </span>
          </span>
        </InfoField>
        <InfoField label="تاريخ الرفع">{formatDateTime(doc.created_at)}</InfoField>
        {expanded && <InfoField label="آخر تعديل">{formatDateTime(doc.updated_at)}</InfoField>}
      </div>

      <div className="border-t border-border-default pt-4">
        <p className="text-xs font-bold text-text-secondary">نطاق الرؤية</p>
        {doc.is_public ? (
          <p className="mt-2 flex items-center gap-1.5 text-sm font-medium text-success">
            <Globe2 size={15} />
            وثيقة عامة — يراها جميع المستخدمين
          </p>
        ) : !hasRestrictedScope ? (
          <p className="mt-2 text-sm text-text-muted">لا يوجد نطاق رؤية محدَّد بعد لهذه الوثيقة</p>
        ) : !expanded ? (
          <p className="mt-2 flex flex-wrap items-center gap-x-3 gap-y-1 text-sm text-text-primary">
            {doc.visible_departments.length > 0 && (
              <span className="flex items-center gap-1">
                <Building2 size={13} /> الإدارات: {doc.visible_departments.length}
              </span>
            )}
            {doc.visible_committees.length > 0 && (
              <span className="flex items-center gap-1">
                <Users2 size={13} /> اللجان: {doc.visible_committees.length}
              </span>
            )}
            {doc.visible_users.length > 0 && (
              <span className="flex items-center gap-1">
                <UserRound size={13} /> المستخدمون: {doc.visible_users.length}
              </span>
            )}
          </p>
        ) : (
          <div className="mt-2 flex flex-col gap-3">
            {doc.visible_departments.length > 0 && (
              <div>
                <p className="mb-1.5 flex items-center gap-1.5 text-xs font-semibold text-text-secondary">
                  <Building2 size={13} />
                  إدارات
                </p>
                <div className="flex flex-wrap gap-1.5">
                  {doc.visible_departments.map((d) => (
                    <span key={d.dep_id} className="rounded-xs bg-bg-elevated px-2 py-0.5 text-xs text-text-primary">
                      {d.name}
                    </span>
                  ))}
                </div>
              </div>
            )}
            {doc.visible_committees.length > 0 && (
              <div>
                <p className="mb-1.5 flex items-center gap-1.5 text-xs font-semibold text-text-secondary">
                  <Users2 size={13} />
                  لجان
                </p>
                <div className="flex flex-wrap gap-1.5">
                  {doc.visible_committees.map((c) => (
                    <span
                      key={c.committee_id}
                      className="flex items-center gap-1 rounded-xs bg-bg-elevated px-2 py-0.5 text-xs text-text-primary"
                    >
                      {c.name}
                      {c.lifecycle_state === 'ended' && (
                        <span className="rounded-xs bg-danger-bg px-1 py-0.5 text-[10px] font-semibold text-danger">
                          منتهية
                        </span>
                      )}
                      {c.lifecycle_state === 'upcoming' && (
                        <span className="rounded-xs bg-warning-bg px-1 py-0.5 text-[10px] font-semibold text-warning">
                          لم تبدأ بعد
                        </span>
                      )}
                    </span>
                  ))}
                </div>
                {/* قرار 2026-09-05: شارة صغيرة توضح انتهاء مدة اللجنة عند مشاركة وثيقة معها
                    (طلب لجين: "جنب الملف") — بدون توسيع لصفحات اللجان نفسها. */}
              </div>
            )}
            {doc.visible_users.length > 0 && (
              <div>
                <p className="mb-1.5 flex items-center gap-1.5 text-xs font-semibold text-text-secondary">
                  <UserRound size={13} />
                  مستخدمون
                </p>
                <div className="flex flex-wrap gap-1.5">
                  {doc.visible_users.map((u) => (
                    <span key={u.user_id} className="rounded-xs bg-bg-elevated px-2 py-0.5 text-xs text-text-primary">
                      {u.first_name} {u.last_name}
                    </span>
                  ))}
                </div>
              </div>
            )}
          </div>
        )}
      </div>

      <button
        type="button"
        onClick={() => setExpanded((v) => !v)}
        className="flex items-center gap-1 self-start text-xs font-semibold text-brand-primary hover:underline"
        aria-expanded={expanded}
      >
        {expanded ? <ChevronUp size={14} /> : <ChevronDown size={14} />}
        {expanded ? 'إخفاء التفاصيل' : 'عرض كل التفاصيل'}
      </button>
    </Card>
  )
}
