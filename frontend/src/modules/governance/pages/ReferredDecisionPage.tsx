/**
 * الهدف: صفحة القرار المحال (/decisions/referred/:referralId) — للاطلاع فقط (المرحلة 3).
 *
 * المسؤولية: ملخص القرار المعتمد + من (الجهة + المُحيل) ← إلى (الجهة) + الملاحظة
 * + المرفقات (تنزيل للجميع، ورفع إضافي للجهة المُحيلة فقط).
 * لا يوجد أي زر تعديل أو تصويت أو رد — بقرار المتطلبات.
 * الأمان: الباك-إند يرجع 404 لمن لا يرى الإحالة.
 */
import { useRef } from 'react'
import { useNavigate, useParams } from 'react-router-dom'
import { ArrowLeft, ArrowRight, Download, Forward, Paperclip, Upload } from 'lucide-react'
import { Card } from '@/components/ui/Card'
import { Button } from '@/components/ui/Button'
import { PageSpinner } from '@/components/ui/Spinner'
import { ErrorState } from '@/components/ui/ErrorState'
import { EmptyState } from '@/components/ui/EmptyState'
import { useToast } from '@/components/ui/Toast'
import { extractErrorMessage, formatDate } from '@/lib/utils'
import { fetchReferralAttachmentBlob } from '../api'
import { useReferral, useUploadReferralAttachment } from '../hooks'

function isNotFound(error: unknown): boolean {
  return (error as { response?: { status?: number } } | null)?.response?.status === 404
}

export function ReferredDecisionPage() {
  const { referralId = '' } = useParams()
  const navigate = useNavigate()
  const { showToast } = useToast()
  const { data: referral, isLoading, isError, error, refetch } = useReferral(referralId)
  const upload = useUploadReferralAttachment(referralId)
  const fileInput = useRef<HTMLInputElement>(null)

  if (isLoading) return <PageSpinner />
  if (isError && isNotFound(error)) {
    return <EmptyState icon={<Forward size={26} />} title="القرار المحال غير موجود" description="قد لا تملكين صلاحية الاطلاع عليه" />
  }
  if (isError || !referral) return <ErrorState onRetry={() => refetch()} />

  async function download(attachmentId: string, fileName: string) {
    try {
      const blob = await fetchReferralAttachmentBlob(referralId, attachmentId)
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

  function onFile(file: File | undefined) {
    if (!file) return
    upload.mutate(file, {
      onSuccess: () => showToast('تم رفع المرفق', 'success'),
      onError: (err) => showToast(extractErrorMessage(err), 'error'),
    })
    if (fileInput.current) fileInput.current.value = ''
  }

  const d = referral.decision

  return (
    <div className="flex flex-col gap-6">
      <div className="flex items-start gap-3">
        <button
          type="button"
          onClick={() => navigate('/decisions')}
          aria-label="العودة إلى القرارات"
          className="mt-1 rounded-sm p-1 text-text-muted hover:bg-bg-app hover:text-text-primary"
        >
          <ArrowRight size={18} />
        </button>
        <div className="min-w-0 flex-1">
          <span className="mb-1 inline-flex items-center gap-1 rounded-xs bg-info-bg px-2 py-0.5 text-[11px] font-semibold text-info">
            <Forward size={12} /> محال من: {referral.from_entity.name_ar}
            {referral.referrer && ` — ${referral.referrer.full_name}`}
          </span>
          <h1 className="text-xl font-bold tracking-tight text-text-primary">{d.title}</h1>
          <p className="mt-1 text-xs text-text-muted">قرار معتمد — للاطلاع فقط</p>
        </div>
      </div>

      <div className="grid grid-cols-1 gap-4 lg:grid-cols-3">
        <Card className="flex flex-col gap-4 p-4 lg:col-span-2">
          <div className="grid grid-cols-1 gap-3 sm:grid-cols-[1fr_auto_1fr] sm:items-center">
            <div className="rounded-sm border border-border-default p-3">
              <p className="text-[11px] text-text-muted">من</p>
              <p className="font-semibold text-text-primary">{referral.from_entity.name_ar}</p>
              <p className="text-xs text-text-secondary">{referral.referrer?.full_name ?? '—'}</p>
            </div>
            <ArrowLeft size={18} className="mx-auto hidden text-info sm:block" />
            <div className="rounded-sm border border-info/40 border-r-4 border-r-info p-3">
              <p className="text-[11px] text-text-muted">إلى</p>
              <p className="font-semibold text-text-primary">{referral.to_entity.name_ar}</p>
              <p className="text-xs text-text-secondary">بتاريخ {formatDate(referral.created_at)}</p>
            </div>
          </div>
          <dl className="grid grid-cols-2 gap-3 text-sm sm:grid-cols-4">
            <div>
              <dt className="text-xs text-text-muted">اللجنة</dt>
              <dd>{d.committee_name}</dd>
            </div>
            <div>
              <dt className="text-xs text-text-muted">تاريخ الاعتماد</dt>
              <dd>{d.approved_at ? formatDate(d.approved_at) : '—'}</dd>
            </div>
            <div>
              <dt className="text-xs text-text-muted">بداية السريان</dt>
              <dd>{formatDate(d.start_date)}</dd>
            </div>
            <div>
              <dt className="text-xs text-text-muted">نهاية السريان</dt>
              <dd>{formatDate(d.end_date)}</dd>
            </div>
          </dl>
          {referral.note && (
            <div className="rounded-sm bg-bg-app p-3">
              <p className="mb-1 text-xs text-text-muted">ملاحظة الإحالة</p>
              <p className="whitespace-pre-wrap text-sm text-text-primary">{referral.note}</p>
            </div>
          )}
        </Card>

        <Card className="flex flex-col gap-3 p-4">
          <div className="flex items-center justify-between">
            <h2 className="flex items-center gap-2 text-sm font-semibold text-text-primary">
              <Paperclip size={15} /> المرفقات
            </h2>
            {referral.can_attach && (
              <>
                <input ref={fileInput} type="file" className="hidden" onChange={(e) => onFile(e.target.files?.[0])} />
                <Button size="sm" variant="ghost" loading={upload.isPending} icon={<Upload size={14} />} onClick={() => fileInput.current?.click()}>
                  رفع
                </Button>
              </>
            )}
          </div>
          {referral.attachments.length === 0 ? (
            <p className="text-xs text-text-muted">لا توجد مرفقات</p>
          ) : (
            <ul className="flex flex-col gap-2">
              {referral.attachments.map((a) => (
                <li key={a.attachment_id} className="flex items-center justify-between gap-2 text-sm">
                  <span className="min-w-0">
                    <span className="block truncate">{a.file_name}</span>
                    <span className="text-[11px] text-text-muted">
                      {a.uploaded_by_name} · {formatDate(a.created_at)}
                    </span>
                  </span>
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
    </div>
  )
}
