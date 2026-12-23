import { useEffect } from 'react'
import { useForm, Controller } from 'react-hook-form'
import { zodResolver } from '@hookform/resolvers/zod'
import { z } from 'zod'
import { Building2, CalendarRange, CheckCircle2, FileText, MessageSquareText, Save, Send, Users as UsersIcon } from 'lucide-react'
import { Modal } from '@/components/ui/Modal'
import { Input } from '@/components/ui/Input'
import { DateField } from '@/components/ui/DateField'
import { Textarea } from '@/components/ui/Textarea'
import { Select } from '@/components/ui/Select'
import { Button } from '@/components/ui/Button'
import { useCommitteeEligibleMembers, useMyRequestDepartments } from '@/hooks/useCommitteeRequests'
import { MemberPicker } from './MemberPicker'
import { COMMITTEE_DURATION_OPTIONS } from './committeePeriod'
import type { CommitteeDurationType, CommitteeFormationRequest } from '@/types'

const schema = z
  .object({
    committee_name: z.string().min(2, 'اسم اللجنة يجب أن يكون حرفين على الأقل').max(200),
    statement: z.string().max(2000).optional(),
    // دائمة/مؤقتة (الهجرة 0037) — التواريخ إلزامية للنوعين منذ migration 0050
    // (قرار لاما 2026-11-16: الدائمة لها بداية ونهاية وتُمدَّد من داخل اللجنة).
    duration_type: z.enum(['temporary', 'permanent'], { message: 'يجب اختيار نوع اللجنة' }),
    start_date: z.string().optional(),
    end_date: z.string().optional(),
    proposed_member_ids: z.array(z.string()).min(1, 'اختر عضوًا واحدًا على الأقل'),
    // رئيس اللجنة (Committee Role مؤقت) — يُختار من ضمن الأعضاء المقترحين
    // فقط، وليس دورًا عامًا بجدول الأدوار (System Role)؛ نفس القيد مطبّق
    // بالباك-إند (CommitteeFormationRequestCreate._chair_must_be_a_proposed_member).
    chair_user_id: z.string().min(1, 'يجب اختيار رئيس للجنة'),
    // أمين سر اللجنة — اختياري بعكس الرئيس (طلب المدير 2026-11-08).
    secretary_user_id: z.string().optional(),
    // إدارة الطلب المرفوع عن طريق مدير الإدارة — تُتطلَّب فقط لمن في أكثر من إدارة.
    dep_id: z.string().optional(),
    note: z.string().max(1000, 'الملاحظة يجب ألا تتجاوز 1000 حرف').optional(),
  })
  .superRefine((v, ctx) => {
    if (!v.start_date) ctx.addIssue({ code: 'custom', message: 'تاريخ البداية مطلوب', path: ['start_date'] })
    if (!v.end_date) ctx.addIssue({ code: 'custom', message: 'تاريخ النهاية مطلوب', path: ['end_date'] })
    if (v.start_date && v.end_date && v.end_date <= v.start_date) {
      ctx.addIssue({
        code: 'custom',
        message: 'تاريخ نهاية عمل اللجنة يجب أن يكون بعد تاريخ البداية',
        path: ['end_date'],
      })
    }
  })
  .refine((v) => !v.chair_user_id || v.proposed_member_ids.includes(v.chair_user_id), {
    message: 'رئيس اللجنة يجب أن يكون أحد الأعضاء المقترحين بالطلب',
    path: ['chair_user_id'],
  })
  .refine((v) => !v.secretary_user_id || v.proposed_member_ids.includes(v.secretary_user_id), {
    message: 'أمين سر اللجنة يجب أن يكون أحد الأعضاء المقترحين بالطلب',
    path: ['secretary_user_id'],
  })

type FormValues = z.infer<typeof schema>

/** عنوان فرعي لتقسيم النموذج بصريًا — يوضّح التسلسل المنطقي (Hierarchy) لمستخدم غير تقني. */
function FormSection({
  icon,
  title,
  required,
  children,
}: {
  icon: React.ReactNode
  title: string
  required?: boolean
  children: React.ReactNode
}) {
  return (
    <div className="flex flex-col gap-3">
      <div className="flex items-center gap-2 border-b border-border-default pb-2">
        <span className="flex h-6 w-6 items-center justify-center rounded-xs bg-brand-primary/10 text-brand-primary">
          {icon}
        </span>
        <h3 className="text-xs font-bold uppercase tracking-wide text-text-secondary">
          {title}
          {required && <span className="text-danger"> *</span>}
        </h3>
      </div>
      {children}
    </div>
  )
}

export interface CommitteeRequestFormSubmitValues {
  committee_name: string
  statement: string | null
  duration_type: CommitteeDurationType
  /** null للجنة الدائمة. */
  start_date: string | null
  end_date: string | null
  proposed_member_ids: string[]
  chair_user_id: string
  secretary_user_id: string | null
  dep_id?: string
}

interface CommitteeRequestFormModalProps {
  open: boolean
  onClose: () => void
  request?: CommitteeFormationRequest | null
  onSubmit: (values: CommitteeRequestFormSubmitValues) => void
  /**
   * تُمرَّر فقط عندما يكون بإمكان المستخدم الحالي إرسال الطلب مباشرة
   * (صاحب الطلب بحالة draft/returned) — إن لم تُمرَّر، لا يظهر زر
   * "حفظ وإرسال" إطلاقًا (المسار القديم "حفظ فقط" يبقى يعمل كما هو).
   */
  onSubmitAndSend?: (values: CommitteeRequestFormSubmitValues, note: string | null) => void
  /** الطلب يُرفع لمدير الإدارة أولًا (وليس مباشرة للمكتب التنفيذي). */
  viaDepartment?: boolean
  loading?: boolean
  /** حالة التحميل الخاصة بزر "حفظ وإرسال" فقط — منفصلة عن loading الخاص بالحفظ العادي. */
  sendLoading?: boolean
  serverError?: string | null
}

/**
 * نموذج إنشاء/تعديل طلب تشكيل لجنة — يُستخدم لكلا الحالتين (Create/Edit)
 * بنفس نمط DepartmentFormModal. من يقدر يفتحه ومتى محكوم بمنطق الصفحة
 * المستدعية حسب حالة الطلب (draft/returned لمقدّم الطلب، أو
 * submitted/under_review للمكتب التنفيذي) — لا قيد هنا على مستوى النموذج
 * نفسه، القيد الفعلي مفروض بالباك-إند (committee_service.update_request).
 */
export function CommitteeRequestFormModal({
  open,
  onClose,
  request,
  onSubmit,
  onSubmitAndSend,
  viaDepartment = false,
  loading,
  sendLoading,
  serverError,
}: CommitteeRequestFormModalProps) {
  const isEdit = !!request
  // مراجعة لاما 2026-08-31: مرشحو العضوية من كل الإدارات (eligible-members)،
  // وليس useUsers المقيَّد بنطاق users.view لمقدّم/معدّل الطلب نفسه.
  const { data: users } = useCommitteeEligibleMembers({ enabled: open })

  const {
    register,
    handleSubmit,
    reset,
    control,
    watch,
    setError,
    formState: { errors },
  } = useForm<FormValues>({ resolver: zodResolver(schema) })

  // الإدارة تُختار في الطلب الجديد أو المسودة فقط (الباك-إند يثبّتها بعد الإرسال).
  const canChooseDepartment = viaDepartment && (!request || request.status === 'draft')
  const { data: departments } = useMyRequestDepartments({ enabled: open && canChooseDepartment })
  const mustChooseDepartment = canChooseDepartment && (departments?.length ?? 0) > 1
  const noDepartment = canChooseDepartment && departments?.length === 0

  // حقلا التاريخ يظهران فقط للجنة المؤقتة.
  const durationType = watch('duration_type')

  /** تحويل قيم النموذج (FormValues) إلى شكل الإرسال النهائي (trim + null بدل فراغ). */
  function toSubmitValues(values: FormValues): CommitteeRequestFormSubmitValues {
    return {
      committee_name: values.committee_name,
      statement: values.statement?.trim() || null,
      duration_type: values.duration_type,
      // الدائمة تُرسَل بلا تواريخ حتى لو عُبّئت قبل تغيير النوع.
      start_date: values.start_date || null,
      end_date: values.end_date || null,
      proposed_member_ids: values.proposed_member_ids,
      chair_user_id: values.chair_user_id,
      secretary_user_id: values.secretary_user_id || null,
      ...(mustChooseDepartment ? { dep_id: values.dep_id } : {}),
    }
  }

  /** يتأكد من اختيار الإدارة لمن في أكثر من إدارة، ثم ينفّذ الإجراء. */
  function withDepartment(action: (values: FormValues) => void) {
    return handleSubmit((values) => {
      if (mustChooseDepartment && !values.dep_id) {
        setError('dep_id', { message: 'يجب اختيار الإدارة' }, { shouldFocus: true })
        return
      }
      action(values)
    })
  }

  // قرار لاما 2026-12-03: الدائمة تُنشأ مباشرة بزر "إنشاء اللجنة" (بلا مكتب
  // ولا رئيس تنفيذي)، والمؤقتة تُرسل للمكتب بزر "حفظ وإرسال".
  // الطلب المرفوع عن طريق مدير الإدارة يُرسل له مهما كان نوع اللجنة.
  const createsDirectly = durationType === 'permanent' && !viaDepartment
  // بعد الإرسال (مراجعة المكتب) النوع مقفول — الباك-إند يرفض تغييره أيضًا.
  const durationLocked = !!request && !['draft', 'returned', 'department_review'].includes(request.status)

  const submitDraft = withDepartment((values) => onSubmit(toSubmitValues(values)))
  const submitAndSend = onSubmitAndSend
    ? withDepartment((values) =>
        onSubmitAndSend(toSubmitValues(values), createsDirectly ? null : values.note?.trim() || null),
      )
    : undefined

  useEffect(() => {
    if (open) {
      reset({
        committee_name: request?.committee_name ?? '',
        statement: request?.statement ?? '',
        // طلب جديد: بلا اختيار مسبق — المستخدم يحدد النوع صراحة.
        duration_type: request?.duration_type ?? ('' as unknown as CommitteeDurationType),
        start_date: request?.start_date ?? '',
        end_date: request?.end_date ?? '',
        proposed_member_ids: request?.proposed_members.map((m) => m.user_id) ?? [],
        chair_user_id: request?.chair_user_id ?? '',
        secretary_user_id: request?.secretary_user_id ?? '',
        dep_id: request?.department?.dep_id ?? '',
        note: '',
      })
    }
  }, [open, request, reset])

  return (
    <Modal
      open={open}
      onClose={onClose}
      title={isEdit ? 'تعديل طلب تشكيل اللجنة' : 'طلب تشكيل لجنة جديد'}
      description={
        isEdit
          ? `تعديل بيانات طلب "${request?.committee_name}"`
          : 'يُرجى إدخال بيانات اللجنة المقترح تشكيلها — يُحفظ الطلب كمسودة، ويمكن إرساله لاحقًا'
      }
      size="lg"
      footer={
        <>
          <Button variant="ghost" onClick={onClose} disabled={loading || sendLoading}>
            إلغاء
          </Button>
          <Button
            type="button"
            variant="secondary"
            onClick={submitDraft}
            loading={loading}
            disabled={sendLoading}
            icon={<Save size={16} />}
          >
            {isEdit ? 'حفظ التعديلات' : 'حفظ كمسودة'}
          </Button>
          {submitAndSend && (
            <Button
              type="button"
              onClick={submitAndSend}
              loading={sendLoading}
              disabled={loading || noDepartment}
              icon={createsDirectly ? <CheckCircle2 size={16} /> : <Send size={16} />}
            >
              {createsDirectly ? 'إنشاء اللجنة' : viaDepartment ? 'إرسال إلى مدير الإدارة' : 'حفظ وإرسال'}
            </Button>
          )}
        </>
      }
    >
      <form id="committee-request-form" className="flex flex-col gap-6">
        {canChooseDepartment && (
          <FormSection icon={<Building2 size={13} />} title="الإدارة" required={mustChooseDepartment}>
            {mustChooseDepartment ? (
              <Select
                label="يُرفع الطلب عن طريق مدير إدارة"
                required
                placeholder="اختر الإدارة"
                options={(departments ?? []).map((d) => ({ value: d.dep_id, label: d.name }))}
                error={errors.dep_id?.message}
                {...register('dep_id')}
              />
            ) : noDepartment ? (
              <p className="rounded-sm border border-danger-border/30 bg-danger-bg px-3 py-2 text-sm font-medium text-danger">
                لا يمكن رفع الطلب لأن حسابك غير مرتبط بإدارة. يُرجى التواصل مع مسؤول النظام.
              </p>
            ) : (
              <p className="text-sm text-text-secondary">
                يُرسل الطلب إلى مدير الإدارة:{' '}
                <span className="font-semibold text-text-primary">{departments?.[0]?.name ?? '…'}</span>
              </p>
            )}
          </FormSection>
        )}

        <FormSection icon={<FileText size={13} />} title="بيانات اللجنة">
          <Input
            label="اسم اللجنة"
            required
            placeholder="مثال: لجنة تطوير الأنظمة الداخلية"
            error={errors.committee_name?.message}
            {...register('committee_name')}
          />
          <Textarea
            label="بيان/غرض اللجنة"
            placeholder="وصف مختصر للهدف من تشكيل اللجنة (اختياري)"
            error={errors.statement?.message}
            {...register('statement')}
          />
        </FormSection>

        <FormSection icon={<CalendarRange size={13} />} title="نوع اللجنة والفترة الزمنية" required>
          <Select
            label="نوع اللجنة"
            required
            placeholder="اختر نوع اللجنة"
            options={COMMITTEE_DURATION_OPTIONS}
            error={errors.duration_type?.message}
            disabled={durationLocked}
            {...register('duration_type')}
          />
          {durationType === 'permanent' && (
            <p className="text-xs text-text-muted">
              {viaDepartment
                ? 'اللجنة الدائمة تُنشأ مباشرة بعد موافقة مدير الإدارة، بدون المرور على المكتب التنفيذي أو الرئيس التنفيذي.'
                : 'اللجنة الدائمة تُنشأ مباشرة عند الضغط على "إنشاء اللجنة" بدون المرور على المكتب التنفيذي أو الرئيس التنفيذي، ويمكن تمديد مدتها وتعديل أعضائها من داخل اللجنة.'}
            </p>
          )}
          {durationType === 'temporary' && (
            <p className="text-xs text-text-muted">
              {viaDepartment
                ? 'اللجنة المؤقتة تُرسل لمدير الإدارة، ثم المكتب التنفيذي، ثم الرئيس التنفيذي للاعتماد، وتنتهي بنهاية مدتها بدون تمديد.'
                : 'اللجنة المؤقتة تُرسل للمكتب التنفيذي ثم الرئيس التنفيذي للاعتماد، وتنتهي بنهاية مدتها بدون تمديد.'}
            </p>
          )}
          {!!durationType && (
            <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
              <Controller
                control={control}
                name="start_date"
                render={({ field }) => (
                  <DateField
                    label="تاريخ بداية عمل اللجنة"
                    required
                    error={errors.start_date?.message}
                    value={field.value ?? ''}
                    onChange={field.onChange}
                  />
                )}
              />
              <Controller
                control={control}
                name="end_date"
                render={({ field }) => (
                  <DateField
                    label="تاريخ نهاية عمل اللجنة"
                    required
                    error={errors.end_date?.message}
                    value={field.value ?? ''}
                    onChange={field.onChange}
                  />
                )}
              />
            </div>
          )}
        </FormSection>

        <FormSection icon={<UsersIcon size={13} />} title="الأعضاء المقترحون ورئيس اللجنة وأمين سرها" required>
          <Controller
            control={control}
            name="proposed_member_ids"
            render={({ field: membersField }) => (
              <Controller
                control={control}
                name="chair_user_id"
                render={({ field: chairField }) => (
                  <Controller
                    control={control}
                    name="secretary_user_id"
                    render={({ field: secretaryField }) => (
                      <MemberPicker
                        users={users ?? []}
                        selected={membersField.value ?? []}
                        onChange={membersField.onChange}
                        chairId={chairField.value || null}
                        onChairChange={chairField.onChange}
                        secretaryId={secretaryField.value || null}
                        onSecretaryChange={secretaryField.onChange}
                        error={errors.proposed_member_ids?.message}
                        chairError={errors.chair_user_id?.message}
                        secretaryError={errors.secretary_user_id?.message}
                      />
                    )}
                  />
                )}
              />
            )}
          />
        </FormSection>

        {submitAndSend && !!durationType && !createsDirectly && (
          <FormSection icon={<MessageSquareText size={13} />} title="ملاحظة الإرسال">
            <Textarea
              label={viaDepartment ? 'ملاحظة لمدير الإدارة (اختيارية)' : 'ملاحظة للمكتب التنفيذي (اختيارية)'}
              placeholder="مثال: يُرجى قبول طلب تشكيل اللجنة"
              hint="تُرسل مع الطلب عند الضغط على زر الإرسال، ولا تُحفظ مع المسودة."
              rows={2}
              maxLength={1000}
              error={errors.note?.message}
              {...register('note')}
            />
          </FormSection>
        )}

        {serverError && (
          <p className="rounded-sm border border-danger-border/30 bg-danger-bg px-3 py-2 text-sm font-medium text-danger">
            {serverError}
          </p>
        )}
      </form>
    </Modal>
  )
}
