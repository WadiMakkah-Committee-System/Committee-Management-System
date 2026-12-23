import { useState } from 'react'
import { useNavigate, useParams } from 'react-router-dom'
import { motion } from 'framer-motion'
import {
  ArrowRight,
  ArrowUpCircle,
  CalendarDays,
  CheckCircle2,
  Crown,
  NotebookPen,
  FileText,
  Mail,
  Pencil,
  Send,
  Undo2,
  UserRound,
  Users as UsersIcon,
  XCircle,
} from 'lucide-react'
import {
  useApproveCommitteeRequest,
  useCommitteeRequestDetail,
  useEscalateCommitteeRequest,
  useForwardCommitteeRequest,
  useRejectCommitteeRequest,
  useReturnCommitteeRequestToAdmin,
  useReturnCommitteeRequestToOffice,
  useReturnCommitteeRequestToRequester,
  useSubmitCommitteeRequest,
  useUpdateCommitteeRequest,
} from '@/hooks/useCommitteeRequests'
import { useAuthStore } from '@/store/authStore'
import { Card } from '@/components/ui/Card'
import { Button } from '@/components/ui/Button'
import { ErrorState } from '@/components/ui/ErrorState'
import { Skeleton, TableSkeleton } from '@/components/ui/Skeleton'
import { Avatar } from '@/components/ui/Avatar'
import { CommitteeRequestStatusBadge } from '@/components/ui/StatusBadge'
import { ConfirmDialog } from '@/components/ui/ConfirmDialog'
import { NoteConfirmDialog } from '@/components/ui/NoteConfirmDialog'
import { ReasonConfirmDialog } from '@/components/ui/ReasonConfirmDialog'
import { useToast } from '@/components/ui/Toast'
import { CommitteeRequestFormModal, type CommitteeRequestFormSubmitValues } from './CommitteeRequestFormModal'
import { requestSubmitter } from './requestPeople'
import { RequestPipeline } from './RequestPipeline'
import { RequestStepsTimeline } from './RequestStepsTimeline'
import type { CommitteeFormationRequest } from '@/types'
import { cn, extractErrorMessage, formatDateTime, scopeFor } from '@/lib/utils'
import { formatCommitteePeriod } from '@/features/committees/committeePeriod'

type BannerTone = 'warning' | 'danger' | 'success'

const BANNER_TONE_CLASSES: Record<BannerTone, { border: string; bg: string; text: string; iconBg: string }> = {
  warning: { border: 'border-warning-border/30', bg: 'bg-warning-bg', text: 'text-warning', iconBg: 'bg-bg-surface' },
  danger: { border: 'border-danger-border/30', bg: 'bg-danger-bg', text: 'text-danger', iconBg: 'bg-bg-surface' },
  success: { border: 'border-success-border/30', bg: 'bg-success-bg', text: 'text-success', iconBg: 'bg-bg-surface' },
}

/**
 * شريط تنبيه حالة الطلب (إرجاع/رفض/اعتماد) — بنمط أيقونة داخل دائرة
 * يطابق لغة التصميم المستخدمة في ErrorState/ConfirmDialog/ReasonConfirmDialog
 * بدل نص عادي فقط، لتحسين التسلسل البصري (Hierarchy) ووضوح الرسالة
 * لمستخدم غير تقني.
 */
function StatusBanner({
  tone,
  icon,
  title,
  description,
}: {
  tone: BannerTone
  icon: React.ReactNode
  title: string
  description?: string | null
}) {
  const classes = BANNER_TONE_CLASSES[tone]
  return (
    <motion.div
      initial={{ opacity: 0, y: -6 }}
      animate={{ opacity: 1, y: 0 }}
      transition={{ duration: 0.2 }}
      className={cn('flex items-start gap-3 rounded-md border px-4 py-3', classes.border, classes.bg)}
    >
      <div className={cn('flex h-9 w-9 shrink-0 items-center justify-center rounded-full', classes.iconBg, classes.text)}>
        {icon}
      </div>
      <div className="flex flex-col gap-0.5 pt-1">
        <p className={cn('text-sm font-semibold', classes.text)}>{title}</p>
        {description && <p className="text-sm leading-relaxed text-text-secondary">{description}</p>}
      </div>
    </motion.div>
  )
}

/**
 * صفحة تفاصيل طلب تشكيل لجنة واحد — عرض كامل + كل إجراءات دورة الحياة
 * حسب القواعد الموثّقة بـ committee_service.py بالضبط (راجعي
 * project_memory: phase2-committee-formation-requests.md لآلة الحالة
 * الكاملة). Phase 3 (تعديل/إرسال لصاحب الطلب) + Phase 4 (واجهات المراجعة
 * والاعتماد: إرجاع مع سبب، رفع، اعتماد/رفض مع سبب) مبنيّتان معًا هنا —
 * نفس الصفحة، لأن كل الإجراءات تتشارك نفس بيانات الطلب وتُفرَّق فقط
 * بالحالة + صلاحية الفاعل، تمامًا كما في الباك-إند.
 */
export function CommitteeRequestDetailPage() {
  const { requestId } = useParams<{ requestId: string }>()
  const navigate = useNavigate()
  const user = useAuthStore((s) => s.user)
  const { data: request, isLoading, isError, refetch } = useCommitteeRequestDetail(requestId)
  const updateMutation = useUpdateCommitteeRequest()
  const submitMutation = useSubmitCommitteeRequest()
  const returnToAdminMutation = useReturnCommitteeRequestToAdmin()
  const forwardMutation = useForwardCommitteeRequest()
  const returnToRequesterMutation = useReturnCommitteeRequestToRequester()
  const escalateMutation = useEscalateCommitteeRequest()
  const returnToOfficeMutation = useReturnCommitteeRequestToOffice()
  const approveMutation = useApproveCommitteeRequest()
  const rejectMutation = useRejectCommitteeRequest()
  const { showToast } = useToast()

  const [formOpen, setFormOpen] = useState(false)
  const [formError, setFormError] = useState<string | null>(null)
  const [sending, setSending] = useState(false)
  const [submitConfirmOpen, setSubmitConfirmOpen] = useState(false)
  const [submitError, setSubmitError] = useState<string | null>(null)
  const [returnToAdminOpen, setReturnToAdminOpen] = useState(false)
  const [returnToAdminError, setReturnToAdminError] = useState<string | null>(null)
  const [forwardOpen, setForwardOpen] = useState(false)
  const [forwardError, setForwardError] = useState<string | null>(null)
  const [returnToRequesterOpen, setReturnToRequesterOpen] = useState(false)
  const [returnToRequesterError, setReturnToRequesterError] = useState<string | null>(null)
  const [escalateConfirmOpen, setEscalateConfirmOpen] = useState(false)
  const [escalateError, setEscalateError] = useState<string | null>(null)
  const [returnToOfficeOpen, setReturnToOfficeOpen] = useState(false)
  const [returnToOfficeError, setReturnToOfficeError] = useState<string | null>(null)
  const [approveConfirmOpen, setApproveConfirmOpen] = useState(false)
  const [approveError, setApproveError] = useState<string | null>(null)
  const [rejectOpen, setRejectOpen] = useState(false)
  const [rejectError, setRejectError] = useState<string | null>(null)

  if (isLoading) {
    return (
      <div className="flex flex-col gap-6">
        <Skeleton className="h-8 w-56" />
        <div className="hidden items-center gap-2 rounded-md border border-border-default bg-bg-surface p-5 sm:flex">
          {Array.from({ length: 4 }).map((_, i) => (
            <div key={i} className="flex flex-1 items-center gap-2">
              <Skeleton className="h-11 w-11 shrink-0 rounded-full" />
              {i < 3 && <Skeleton className="h-0.5 flex-1" />}
            </div>
          ))}
        </div>
        <div className="grid grid-cols-1 gap-4 sm:grid-cols-3">
          <Skeleton className="h-24" />
          <Skeleton className="h-24" />
          <Skeleton className="h-24" />
        </div>
        <div className="overflow-hidden rounded-md border border-border-default bg-bg-surface">
          <TableSkeleton />
        </div>
      </div>
    )
  }

  if (isError || !request) {
    return <ErrorState onRetry={() => refetch()} />
  }

  const isSuperAdmin = !!user?.role?.is_super_admin
  const permissions = user?.permissions ?? []
  const submitter = requestSubmitter(request)
  const isOwner = user?.user_id === request.requester.user_id
  const isDraftLike = request.status === 'draft' || request.status === 'returned'
  const isPendingOfficeStage = request.status === 'submitted' || request.status === 'under_review'
  // قرار لاما 2026-12-03: الدائمة تُنشأ مباشرة بلا مكتب ولا رئيس تنفيذي.
  const isPermanent = request.duration_type === 'permanent'
  // مسار الإنشاء المباشر بالعرض: دائمة لم تُرسل بعد، أو أُنشئت بدون رفع للمكتب
  // (الطلبات الدائمة القديمة اللي مرت بالاعتماد تبقى بمسارها الكامل).
  const isDirectCreate =
    !request.department &&
    isPermanent &&
    (request.status === 'draft' || request.status === 'returned' || (request.status === 'approved' && !request.escalated_at))
  // طلب مرفوع عن طريق مدير الإدارة (قرار 2026-12-23) — راجعي committee_request_flow.py.
  const viaDepartment = !!request.department
  const isPendingApproval = request.status === 'pending_approval'

  // ملاحظة: isSuperAdmin هنا يبقى فقط كتجاوز *ملكية* (يقدر super_admin يتصرف
  // بطلب مو طلبه، مطابقةً لنفس المنطق بـcommittee_service.py بالباك-إند) —
  // لا يوجد أي تجاوز لفحص الصلاحية نفسها بعد الآن (قرار موثّق 2026-08-27):
  // حتى super_admin يحتاج الصلاحية الفعلية ليقدر يعدّل/يرسل/يقرر.
  //
  // مراجعة لاما 2026-08-30: توحيد صلاحية تعديل طلب اللجنة — الباك-إند
  // صار يتحقق من committees.request.update فقط لكل تعديل (مسودة/معاد
  // بنطاق own، أو مُرسَل/تحت المراجعة بنطاق أوسع)، بدل الخلط السابق بين
  // .create (ملكية المسودة) و.update (المكتب التنفيذي). الفرونت يتبع نفس
  // الصلاحية الآن؛ الفرق الفعلي بين "أنا صاحب الطلب" و"أنا المكتب
  // التنفيذي" يبقى isDraftLike/isPendingOfficeStage (حالة الطلب)، تمامًا
  // كما يفرضه الباك-إند فعليًا (وليس الفرونت مصدر الحقيقة أبدًا).
  // الطلب المباشر لا يُعدَّل بدور "الرفع لمدير الإدارة" فقط (can_work_as_owner بالباك-إند).
  const proposerOnly =
    permissions.includes('committees.request.propose') && !permissions.includes('committees.request.create')
  const canWorkAsOwner = viaDepartment
    ? permissions.includes('committees.request.propose') || permissions.includes('committees.request.update')
    : permissions.includes('committees.request.update') && !proposerOnly
  const canEditAsOwner = isDraftLike && (isOwner || isSuperAdmin) && canWorkAsOwner
  // إجراءات مدير الإدارة: الطلب لديه الآن، والباك-إند أكد أنه مدير هذه الإدارة.
  const canReviewDepartment = request.status === 'department_review' && request.can_department_review

  // مراجعة لاما 2026-08-31 (بلاغ خطأ): "تعديل الطلب بعد إرساله" و"إرجاعه
  // لمقدّمه" فعلًا مراجع (Executive Office) حصرًا — يطابقان تمامًا فحص
  // النطاق الفعلي في committee_service.py (update_request فرع
  // submitted/under_review، وreturn_to_admin_request): نطاق department أو
  // all على committees.request.update، أو super_admin. الاكتفاء بفحص
  // "هل يملك الصلاحية" (permissions.includes) كان يُظهر الزرّين خطأً
  // للادمن نفسه (يملك نفس الصلاحية بنطاق own فقط ليقدر يعدّل مسودته) على
  // طلبه هو — يعني "يرجع الطلب لنفسه"، وهذا ما رفضته لاما صراحة.
  const requestUpdateScope = scopeFor(user, 'committees.request.update')
  const hasOfficeReviewScope =
    isSuperAdmin ||
    requestUpdateScope === 'department' ||
    requestUpdateScope === 'department_tree' ||
    requestUpdateScope === 'all'
  const canEditAsOffice = isPendingOfficeStage && hasOfficeReviewScope
  const canEdit = canEditAsOwner || canEditAsOffice || canReviewDepartment
  const canSubmit = canEditAsOwner

  // Phase 4 — إجراءات المكتب التنفيذي (submitted/under_review فقط):
  const canReturnToAdmin = isPendingOfficeStage && hasOfficeReviewScope
  const canEscalate = isPendingOfficeStage && permissions.includes('committees.request.escalate')

  // Phase 4 — إجراءات الرئيس التنفيذي (pending_approval فقط، القرار الثلاثي):
  const canDecide = isPendingApproval && permissions.includes('committees.request.approve')

  function handleEdit(values: CommitteeRequestFormSubmitValues) {
    if (!requestId) return
    setFormError(null)
    updateMutation.mutate(
      { requestId, payload: values },
      {
        onSuccess: () => {
          setFormOpen(false)
          showToast('تم حفظ تعديلات الطلب بنجاح', 'success')
        },
        onError: (err) => setFormError(extractErrorMessage(err)),
      },
    )
  }

  /**
   * الهدف: حفظ تعديلات الطلب (مسودة/معاد) ثم إرساله للمكتب التنفيذي
   * مباشرة بضغطة واحدة من داخل نموذج التعديل، دون المرور بزر "إرسال
   * الطلب" المنفصل وتأكيده. يبقى ذلك الزر ومربّع تأكيده كما هما كمسار
   * بديل مستقل (لإرسال الطلب دون فتح نموذج التعديل أصلًا).
   *
   * التأثيرات الجانبية: تحديث الطلب (updateMutation) ثم إرساله فورًا
   * (submitMutation) — عمليتان متتاليتان عبر mutateAsync؛ عند فشل أي
   * منهما تُعرض رسالة الخطأ بالنموذج ويبقى مفتوحًا.
   */
  async function handleEditAndSend(values: CommitteeRequestFormSubmitValues, note: string | null) {
    if (!requestId) return
    setFormError(null)
    setSending(true)
    try {
      await updateMutation.mutateAsync({ requestId, payload: values })
      const result = await submitMutation.mutateAsync({ requestId, note })
      setFormOpen(false)
      afterSubmit(result)
    } catch (err) {
      setFormError(extractErrorMessage(err))
    } finally {
      setSending(false)
    }
  }

  /**
   * الهدف: رسالة النجاح والتوجيه بعد الإرسال/الإنشاء.
   * المدخلات: result — الطلب كما رجع من الباك-إند.
   * قواعد العمل: الدائمة ترجع approved مع committee_id (أُنشئت مباشرة) →
   * نوجّه لصفحة اللجنة لو يملك committees.view؛ المؤقتة submitted → المكتب التنفيذي.
   */
  function afterSubmit(result: CommitteeFormationRequest) {
    if (result.status === 'approved') {
      showToast('تم إنشاء اللجنة الدائمة بنجاح', 'success')
      if (result.committee_id && user?.permissions.includes('committees.view')) {
        navigate(`/committees/approved/${result.committee_id}`)
      }
      return
    }
    showToast(
      result.status === 'department_review'
        ? 'تم إرسال الطلب إلى مدير الإدارة بنجاح'
        : 'تم إرسال الطلب إلى المكتب التنفيذي بنجاح',
      'success',
    )
  }

  function handleSubmit(note: string | null) {
    if (!requestId) return
    setSubmitError(null)
    submitMutation.mutate({ requestId, note }, {
      onSuccess: (result) => {
        setSubmitConfirmOpen(false)
        afterSubmit(result)
      },
      onError: (err) => setSubmitError(extractErrorMessage(err)),
    })
  }

  /** مدير الإدارة يوافق: إرسال للمكتب التنفيذي، أو إنشاء اللجنة الدائمة. */
  function handleForward(note: string | null) {
    if (!requestId) return
    setForwardError(null)
    forwardMutation.mutate({ requestId, note }, {
      onSuccess: (result) => {
        setForwardOpen(false)
        afterSubmit(result)
      },
      onError: (err) => setForwardError(extractErrorMessage(err)),
    })
  }

  /** مدير الإدارة يعيد الطلب لمقدّمه بسبب إلزامي. */
  function handleReturnToRequester(reason: string) {
    if (!requestId) return
    setReturnToRequesterError(null)
    returnToRequesterMutation.mutate(
      { requestId, returnReason: reason },
      {
        onSuccess: () => {
          setReturnToRequesterOpen(false)
          showToast('تم إرجاع الطلب لمقدّمه للتعديل', 'success')
        },
        onError: (err) => setReturnToRequesterError(extractErrorMessage(err)),
      },
    )
  }

  function handleReturnToAdmin(reason: string) {
    if (!requestId) return
    setReturnToAdminError(null)
    returnToAdminMutation.mutate(
      { requestId, returnReason: reason },
      {
        onSuccess: () => {
          setReturnToAdminOpen(false)
          showToast(
            viaDepartment ? 'تم إرجاع الطلب لمدير الإدارة' : 'تم إرجاع الطلب لمقدّمه للتعديل',
            'success',
          )
        },
        onError: (err) => setReturnToAdminError(extractErrorMessage(err)),
      },
    )
  }

  function handleEscalate(note: string | null) {
    if (!requestId) return
    setEscalateError(null)
    escalateMutation.mutate({ requestId, note }, {
      onSuccess: () => {
        setEscalateConfirmOpen(false)
        showToast('تم رفع الطلب للرئيس التنفيذي للاعتماد', 'success')
      },
      onError: (err) => setEscalateError(extractErrorMessage(err)),
    })
  }

  function handleReturnToOffice(reason: string) {
    if (!requestId) return
    setReturnToOfficeError(null)
    returnToOfficeMutation.mutate(
      { requestId, returnReason: reason },
      {
        onSuccess: () => {
          setReturnToOfficeOpen(false)
          showToast('تم إرجاع الطلب للمكتب التنفيذي للتعديل', 'success')
        },
        onError: (err) => setReturnToOfficeError(extractErrorMessage(err)),
      },
    )
  }

  function handleApprove() {
    if (!requestId) return
    setApproveError(null)
    approveMutation.mutate(requestId, {
      onSuccess: () => {
        setApproveConfirmOpen(false)
        showToast('تم اعتماد الطلب — تم تشكيل اللجنة رسميًا', 'success')
      },
      onError: (err) => setApproveError(extractErrorMessage(err)),
    })
  }

  function handleReject(reason: string) {
    if (!requestId) return
    setRejectError(null)
    rejectMutation.mutate(
      { requestId, rejectionReason: reason },
      {
        onSuccess: () => {
          setRejectOpen(false)
          showToast('تم رفض الطلب', 'success')
        },
        onError: (err) => setRejectError(extractErrorMessage(err)),
      },
    )
  }

  return (
    <div className="flex flex-col gap-6">
      <div className="flex flex-col items-start justify-between gap-4 sm:flex-row sm:items-center">
        <div className="flex items-start gap-3">
          <button
            onClick={() => navigate('/committees/requests')}
            className="mt-1 flex h-8 w-8 shrink-0 items-center justify-center rounded-sm text-text-muted transition-colors hover:bg-bg-elevated hover:text-text-primary"
            aria-label="العودة إلى طلبات تشكيل اللجان"
          >
            <ArrowRight size={18} />
          </button>
          <div>
            <div className="flex items-center gap-2">
              <h1 className="text-xl font-bold tracking-tight text-text-primary sm:text-[1.6rem] sm:leading-tight">{request.committee_name}</h1>
              <CommitteeRequestStatusBadge status={request.status} />
            </div>
            <p className="mt-1 text-sm text-text-muted">
              مقدّم الطلب: {submitter.name}
              {request.department && ` — ${request.department.name}`}
              {submitter.onBehalfOf && ` (بطلب من: ${submitter.onBehalfOf})`}
            </p>
            {/* طلب لاما 2026-11-01: المكتب التنفيذي فيه أكثر من شخص — يظهر مَن رفع
                الطلب للرئيس التنفيذي ومتى (فقط بعد الرفع، لا لو أُرجع للمكتب أو لمقدّمه). */}
            {request.escalator &&
              request.escalated_at &&
              ['pending_approval', 'approved', 'rejected'].includes(request.status) && (
                <p className="mt-1 flex items-center gap-1.5 text-sm text-text-secondary">
                  <Send size={14} className="text-brand-primary" />
                  رُفع للرئيس التنفيذي بواسطة{' '}
                  <span className="font-medium text-text-primary">
                    {request.escalator.first_name} {request.escalator.last_name}
                  </span>
                  <span className="text-text-muted">— {formatDateTime(request.escalated_at)}</span>
                </p>
              )}
          </div>
        </div>
        <div className="flex flex-wrap justify-end gap-2">
          {canEdit && (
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
          {canSubmit && (
            <Button
              icon={isDirectCreate ? <CheckCircle2 size={16} /> : <Send size={16} />}
              onClick={() => {
                setSubmitError(null)
                setSubmitConfirmOpen(true)
              }}
            >
              {isDirectCreate ? 'إنشاء اللجنة' : viaDepartment ? 'إرسال إلى مدير الإدارة' : 'إرسال الطلب'}
            </Button>
          )}
          {canReviewDepartment && (
            <>
              <Button
                variant="secondary"
                icon={<Undo2 size={16} />}
                onClick={() => {
                  setReturnToRequesterError(null)
                  setReturnToRequesterOpen(true)
                }}
              >
                إرجاع لمقدّم الطلب
              </Button>
              <Button
                icon={isPermanent ? <CheckCircle2 size={16} /> : <Send size={16} />}
                onClick={() => {
                  setForwardError(null)
                  setForwardOpen(true)
                }}
              >
                {isPermanent ? 'الموافقة وإنشاء اللجنة' : 'إرسال للمكتب التنفيذي'}
              </Button>
            </>
          )}
          {canReturnToAdmin && (
            <Button
              variant="secondary"
              icon={<Undo2 size={16} />}
              onClick={() => {
                setReturnToAdminError(null)
                setReturnToAdminOpen(true)
              }}
            >
              {viaDepartment ? 'إرجاع لمدير الإدارة' : 'إرجاع لمقدّم الطلب'}
            </Button>
          )}
          {canEscalate && (
            <Button icon={<ArrowUpCircle size={16} />} onClick={() => setEscalateConfirmOpen(true)}>
              رفع للرئيس التنفيذي
            </Button>
          )}
          {canDecide && (
            <>
              <Button
                variant="secondary"
                icon={<Undo2 size={16} />}
                onClick={() => {
                  setReturnToOfficeError(null)
                  setReturnToOfficeOpen(true)
                }}
              >
                إرجاع للمكتب التنفيذي
              </Button>
              <Button
                variant="danger"
                icon={<XCircle size={16} />}
                onClick={() => {
                  setRejectError(null)
                  setRejectOpen(true)
                }}
              >
                رفض
              </Button>
              <Button icon={<CheckCircle2 size={16} />} onClick={() => setApproveConfirmOpen(true)}>
                اعتماد
              </Button>
            </>
          )}
        </div>
      </div>

      <RequestPipeline status={request.status} returnReason={request.return_reason} directCreate={isDirectCreate} viaDepartment={viaDepartment} isPermanent={isPermanent} />

      {request.status === 'returned' && request.return_reason && (
        <StatusBanner
          tone="warning"
          icon={<Undo2 size={18} />}
          title="أُعيد هذا الطلب للتعديل"
          description={request.return_reason}
        />
      )}
      {request.status === 'department_review' && request.return_reason && (
        <StatusBanner
          tone="warning"
          icon={<Undo2 size={18} />}
          title="أعاد المكتب التنفيذي هذا الطلب إلى مدير الإدارة"
          description={request.return_reason}
        />
      )}
      {request.status === 'under_review' && request.return_reason && (
        <StatusBanner
          tone="warning"
          icon={<Undo2 size={18} />}
          title="أرجع الرئيس التنفيذي هذا الطلب للمكتب التنفيذي"
          description={request.return_reason}
        />
      )}
      {request.status === 'rejected' && request.rejection_reason && (
        <StatusBanner
          tone="danger"
          icon={<XCircle size={18} />}
          title="تم رفض هذا الطلب"
          description={request.rejection_reason}
        />
      )}
      {request.status === 'approved' && (
        <div className="flex flex-col gap-2 sm:flex-row sm:items-center sm:justify-between">
          <div className="flex-1">
            <StatusBanner
              tone="success"
              icon={<CheckCircle2 size={18} />}
              title="تم اعتماد هذا الطلب وتشكيل اللجنة رسميًا"
            />
          </div>
          {/* يظهر فقط لمن يملك فعليًا committees.view — نفس منطق
              التنقّل الذكي بقائمة الطلبات (Task #15)، تفاديًا لتوجيه من لا
              يملك الصلاحية لصفحة سيُحجَب عنها. */}
          {request.committee_id && permissions.includes('committees.view') && (
            <Button
              variant="secondary"
              size="sm"
              onClick={() => navigate(`/committees/approved/${request.committee_id}`)}
            >
              عرض صفحة اللجنة
            </Button>
          )}
        </div>
      )}

      <div className="grid grid-cols-1 gap-4 sm:grid-cols-3">
        {[
          {
            icon: <UserRound size={20} />,
            tone: 'bg-brand-primary/10 text-brand-primary',
            value: submitter.name,
            label: submitter.onBehalfOf ? `مقدّم الطلب — بطلب من: ${submitter.onBehalfOf}` : 'مقدّم الطلب',
          },
          {
            icon: <CalendarDays size={20} />,
            tone: 'bg-brand-teal/10 text-brand-teal',
            value: formatCommitteePeriod(request),
            label: 'فترة عمل اللجنة',
          },
          {
            icon: <UsersIcon size={20} />,
            tone: 'bg-brand-purple/10 text-brand-purple',
            value: String(request.proposed_members.length),
            label: 'الأعضاء المقترحون',
          },
        ].map((item, i) => (
          <motion.div
            key={item.label}
            initial={{ opacity: 0, y: 8 }}
            animate={{ opacity: 1, y: 0 }}
            transition={{ duration: 0.25, delay: i * 0.05, ease: 'easeOut' }}
          >
            <Card className="flex items-center gap-4">
              <div className={cn('flex h-12 w-12 shrink-0 items-center justify-center rounded-full', item.tone)}>
                {item.icon}
              </div>
              <div>
                <p className="text-sm font-semibold text-text-primary">{item.value}</p>
                <p className="mt-1 text-xs text-text-muted">{item.label}</p>
              </div>
            </Card>
          </motion.div>
        ))}
      </div>

      {!!request.steps?.length && <RequestStepsTimeline steps={request.steps} />}

      {request.statement && (
        <Card>
          <h2 className="flex items-center gap-2 text-sm font-semibold text-text-primary">
            <FileText size={15} />
            بيان/غرض اللجنة
          </h2>
          <p className="mt-2 text-sm leading-relaxed text-text-secondary">{request.statement}</p>
        </Card>
      )}

      <Card className="p-0">
        <div className="flex items-center justify-between border-b border-border-default px-4 py-3">
          <h2 className="flex items-center gap-2 text-sm font-semibold text-text-primary">
            <UsersIcon size={15} />
            الأعضاء المقترحون
          </h2>
        </div>
        {/* قائمة أعضاء بصف مرن بدل جدول — يتكيّف تلقائيًا على الجوال (البريد
            ينزل تحت الاسم) بدل جدول بعرض ثابت يحتاج تمريرًا أفقيًا. */}
        <ul>
          {request.proposed_members.map((member, i) => {
            const isChair = member.user_id === request.chair_user_id
            const isSecretary = member.user_id === request.secretary_user_id
            return (
              <motion.li
                key={member.user_id}
                initial={{ opacity: 0 }}
                animate={{ opacity: 1 }}
                transition={{ duration: 0.15, delay: Math.min(i * 0.02, 0.2) }}
                className="flex flex-col gap-2 border-b border-border-default px-4 py-3 last:border-0 sm:flex-row sm:items-center sm:justify-between sm:gap-3"
              >
                <div className="flex items-center gap-3">
                  <Avatar firstName={member.first_name} lastName={member.last_name} />
                  <div>
                    <div className="flex items-center gap-1.5">
                      <p className="font-medium text-text-primary">
                        {member.first_name} {member.last_name}
                      </p>
                      {isChair && (
                        <span className="flex items-center gap-1 rounded-full bg-brand-primary/10 px-2 py-0.5 text-[11px] font-semibold text-brand-primary">
                          <Crown size={11} />
                          رئيس اللجنة المقترح
                        </span>
                      )}
                      {isSecretary && (
                        <span className="flex items-center gap-1 rounded-full bg-text-secondary/10 px-2 py-0.5 text-[11px] font-semibold text-text-secondary">
                          <NotebookPen size={11} />
                          أمين سر اللجنة المقترح
                        </span>
                      )}
                    </div>
                    <p className="text-xs text-text-muted">
                      {member.job_title || 'مسمى وظيفي غير محدَّد'}
                      {' — '}
                      {member.department || 'بدون إدارة'}
                    </p>
                  </div>
                </div>
                <span className="flex items-center gap-1.5 text-sm text-text-secondary">
                  <Mail size={13} className="shrink-0" />
                  {member.email}
                </span>
              </motion.li>
            )
          })}
        </ul>
      </Card>

      <p className="text-xs text-text-muted">
        أُنشئ الطلب في {formatDateTime(request.created_at)} — آخر تحديث {formatDateTime(request.updated_at)}
      </p>

      <CommitteeRequestFormModal
        open={formOpen}
        onClose={() => setFormOpen(false)}
        request={request}
        onSubmit={handleEdit}
        onSubmitAndSend={canSubmit ? handleEditAndSend : undefined}
        viaDepartment={viaDepartment}
        loading={updateMutation.isPending && !sending}
        sendLoading={sending}
        serverError={formError}
      />

      <NoteConfirmDialog
        open={submitConfirmOpen}
        onClose={() => setSubmitConfirmOpen(false)}
        onConfirm={handleSubmit}
        title={isDirectCreate ? 'إنشاء اللجنة الدائمة' : 'إرسال طلب تشكيل اللجنة'}
        description={
          isDirectCreate
            ? 'اللجنة الدائمة تُنشأ مباشرة بدون المرور على المكتب التنفيذي أو الرئيس التنفيذي، ويُبلَّغ أعضاؤها. هل تريد المتابعة؟'
            : viaDepartment
              ? 'سيُرسل الطلب إلى مدير الإدارة لمراجعته، ولن يمكن تعديله بعدها إلا إذا أعاده إليك. هل تريد المتابعة؟'
              : 'بعد الإرسال، لن يمكن تعديل الطلب مباشرة إلا إذا أعاده المكتب التنفيذي مع سبب. هل تريد المتابعة؟'
        }
        noteLabel={
          isDirectCreate ? undefined : viaDepartment ? 'ملاحظة لمدير الإدارة' : 'ملاحظة للمكتب التنفيذي'
        }
        confirmLabel={isDirectCreate ? 'إنشاء اللجنة' : 'إرسال الطلب'}
        loading={submitMutation.isPending}
        errorMessage={submitError}
      />

      <NoteConfirmDialog
        open={forwardOpen}
        onClose={() => setForwardOpen(false)}
        onConfirm={handleForward}
        title={isPermanent ? 'الموافقة وإنشاء اللجنة الدائمة' : 'إرسال الطلب للمكتب التنفيذي'}
        description={
          isPermanent
            ? 'ستُنشأ اللجنة الدائمة مباشرة بالأعضاء المقترحين، ويُبلَّغ أعضاؤها. هل تريد المتابعة؟'
            : 'سيُرسل الطلب إلى المكتب التنفيذي، ولن يمكن تعديله بعدها إلا إذا أعاده إليك. هل تريد المتابعة؟'
        }
        noteLabel={isPermanent ? 'ملاحظة' : 'ملاحظة للمكتب التنفيذي'}
        confirmLabel={isPermanent ? 'إنشاء اللجنة' : 'إرسال الطلب'}
        loading={forwardMutation.isPending}
        errorMessage={forwardError}
      />

      <ReasonConfirmDialog
        open={returnToRequesterOpen}
        onClose={() => setReturnToRequesterOpen(false)}
        onConfirm={handleReturnToRequester}
        title="إرجاع الطلب لمقدّمه"
        description="سيُعاد الطلب إلى مقدّمه لتعديله وإعادة إرساله إليك — يُرجى ذكر سبب الإرجاع."
        reasonLabel="سبب الإرجاع"
        confirmLabel="إرجاع الطلب"
        variant="danger"
        loading={returnToRequesterMutation.isPending}
        errorMessage={returnToRequesterError}
      />

      <ReasonConfirmDialog
        open={returnToAdminOpen}
        onClose={() => setReturnToAdminOpen(false)}
        onConfirm={handleReturnToAdmin}
        title={viaDepartment ? 'إرجاع الطلب لمدير الإدارة' : 'إرجاع الطلب لمقدّمه'}
        description={
          viaDepartment
            ? 'سيُعاد الطلب إلى مدير الإدارة لتعديله أو إعادته لمقدّمه — يُرجى ذكر سبب الإرجاع.'
            : 'سيُعاد الطلب إلى مقدّمه لتعديله وإعادة إرساله — يُرجى ذكر سبب الإرجاع.'
        }
        reasonLabel="سبب الإرجاع"
        confirmLabel="إرجاع الطلب"
        variant="danger"
        loading={returnToAdminMutation.isPending}
        errorMessage={returnToAdminError}
      />

      <NoteConfirmDialog
        open={escalateConfirmOpen}
        onClose={() => setEscalateConfirmOpen(false)}
        onConfirm={handleEscalate}
        title="رفع الطلب للرئيس التنفيذي"
        description="سيُرفَع الطلب للرئيس التنفيذي لاتخاذ قرار الاعتماد النهائي، ولن يمكن تعديله بعدها إلا إذا أرجعه لكم. هل تريد المتابعة؟"
        noteLabel="ملاحظة للرئيس التنفيذي"
        confirmLabel="رفع الطلب"
        loading={escalateMutation.isPending}
        errorMessage={escalateError}
      />

      <ReasonConfirmDialog
        open={returnToOfficeOpen}
        onClose={() => setReturnToOfficeOpen(false)}
        onConfirm={handleReturnToOffice}
        title="إرجاع الطلب للمكتب التنفيذي"
        description="سيُعاد الطلب إلى المكتب التنفيذي لتعديله ورفعه إليك مرة أخرى — هذا الإجراء غير نهائي بخلاف الرفض. يُرجى ذكر سبب الإرجاع."
        reasonLabel="سبب الإرجاع"
        confirmLabel="إرجاع للمكتب"
        variant="danger"
        loading={returnToOfficeMutation.isPending}
        errorMessage={returnToOfficeError}
      />

      <ConfirmDialog
        open={approveConfirmOpen}
        onClose={() => setApproveConfirmOpen(false)}
        onConfirm={handleApprove}
        title="اعتماد طلب تشكيل اللجنة"
        description="سيُعتمَد الطلب نهائيًا وتُشكَّل اللجنة رسميًا بالأعضاء المقترحين — لا يمكن التراجع عن هذا القرار. هل تريد المتابعة؟"
        confirmLabel="اعتماد الطلب"
        variant="primary"
        loading={approveMutation.isPending}
        errorMessage={approveError}
      />

      <ReasonConfirmDialog
        open={rejectOpen}
        onClose={() => setRejectOpen(false)}
        onConfirm={handleReject}
        title="رفض طلب تشكيل اللجنة"
        description="سيُرفض الطلب نهائيًا ولا يمكن التراجع عن هذا القرار — يُرجى ذكر سبب الرفض."
        reasonLabel="سبب الرفض"
        confirmLabel="رفض الطلب"
        variant="danger"
        loading={rejectMutation.isPending}
        errorMessage={rejectError}
      />
    </div>
  )
}
