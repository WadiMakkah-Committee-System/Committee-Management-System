/**
 * الهدف: استعلامات React Query لوحدة الحوكمة (الجهات والمسارات).
 * أي تعديل على الجهات يحدّث المسارات أيضًا (حذف جهة يحذف مساراتها).
 */
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import * as api from './api'
import type {
  GovReferralCreatePayload,
  GovTaskCreatePayload,
  GovTaskStatus,
  GovEntityCreatePayload,
  GovEntityUpdatePayload,
  GovRoutingRuleCreatePayload,
  GovRoutingRuleUpdatePayload,
} from './types'

export const govKeys = {
  entities: ['governance', 'entities'] as const,
  routes: ['governance', 'routes'] as const,
}

export function useGovEntities() {
  return useQuery({ queryKey: govKeys.entities, queryFn: api.fetchEntities })
}

export function useGovRoutes() {
  return useQuery({ queryKey: govKeys.routes, queryFn: api.fetchRoutes })
}

function useInvalidateAll() {
  const queryClient = useQueryClient()
  return () => queryClient.invalidateQueries({ queryKey: ['governance'] })
}

export function useCreateGovEntity() {
  const invalidate = useInvalidateAll()
  return useMutation({ mutationFn: (p: GovEntityCreatePayload) => api.createEntity(p), onSuccess: invalidate })
}

export function useUpdateGovEntity() {
  const invalidate = useInvalidateAll()
  return useMutation({
    mutationFn: ({ entityId, payload }: { entityId: string; payload: GovEntityUpdatePayload }) =>
      api.updateEntity(entityId, payload),
    onSuccess: invalidate,
  })
}

export function useDeleteGovEntity() {
  const invalidate = useInvalidateAll()
  return useMutation({ mutationFn: (entityId: string) => api.deleteEntity(entityId), onSuccess: invalidate })
}

export function useCreateGovRoute() {
  const invalidate = useInvalidateAll()
  return useMutation({ mutationFn: (p: GovRoutingRuleCreatePayload) => api.createRoute(p), onSuccess: invalidate })
}

export function useUpdateGovRoute() {
  const invalidate = useInvalidateAll()
  return useMutation({
    mutationFn: ({ ruleId, payload }: { ruleId: string; payload: GovRoutingRuleUpdatePayload }) =>
      api.updateRoute(ruleId, payload),
    onSuccess: invalidate,
  })
}

export function useDeleteGovRoute() {
  const invalidate = useInvalidateAll()
  return useMutation({ mutationFn: (ruleId: string) => api.deleteRoute(ruleId), onSuccess: invalidate })
}

// ------------------------------------------------------------ المرحلة 2: مهام الجهات

export const govTaskKeys = {
  all: ['governance', 'tasks'] as const,
  list: ['governance', 'tasks', 'list'] as const,
  options: ['governance', 'tasks', 'assign-options'] as const,
  detail: (id: string) => ['governance', 'tasks', 'detail', id] as const,
}

export function useGovTasks() {
  return useQuery({ queryKey: govTaskKeys.list, queryFn: api.fetchGovTasks })
}

export function useGovAssignOptions() {
  return useQuery({ queryKey: govTaskKeys.options, queryFn: api.fetchAssignOptions, staleTime: 60_000 })
}

/**
 * بلاغ لجين 2026-12: ردود مهمة الجهة ("المحادثة") كانت لا تظهر للطرف
 * الآخر إلا بتحديث الصفحة يدويًا. نفس نمط useMeetingDetail/refetchIntervalMs
 * بوحدة الاجتماعات بالضبط (MeetingRoom.tsx) — Polling اختياري يفعّله فقط
 * من يطلبه صراحة (EntityTaskDetailPage.tsx أثناء بقاء الصفحة مفتوحة)،
 * بلا أي تأثير على استدعاءات أخرى لنفس الـHook.
 */
export function useGovTask(taskId: string | undefined, options?: { refetchIntervalMs?: number }) {
  return useQuery({
    queryKey: govTaskKeys.detail(taskId ?? ''),
    queryFn: () => api.fetchGovTask(taskId as string),
    enabled: !!taskId,
    refetchInterval: options?.refetchIntervalMs,
  })
}

function useInvalidateTasks() {
  const queryClient = useQueryClient()
  return () => queryClient.invalidateQueries({ queryKey: govTaskKeys.all })
}

/** الإسناد ثم (اختياريًا) رفع مرفق واحد — خطوتان بنفس نمط useCreateReferral
 * بالمرحلة 3 بالضبط: إنشاء المهمة أولًا، وفشل رفع المرفق لا يفشّل الإسناد
 * نفسه (يُعاد attachmentError للواجهة لعرض تحذير فقط). */
export function useCreateGovTask() {
  const invalidate = useInvalidateTasks()
  return useMutation({
    mutationFn: async ({ payload, file }: { payload: GovTaskCreatePayload; file?: File | null }) => {
      const task = await api.createGovTask(payload)
      let attachmentError: unknown = null
      if (file) {
        try {
          await api.uploadGovTaskAttachment(task.task_id, file)
        } catch (err) {
          attachmentError = err
        }
      }
      return { task, attachmentError }
    },
    onSuccess: invalidate,
  })
}

export function useUpdateGovTaskStatus(taskId: string) {
  const invalidate = useInvalidateTasks()
  return useMutation({ mutationFn: (s: GovTaskStatus) => api.updateGovTaskStatus(taskId, s), onSuccess: invalidate })
}

export function useAddGovTaskReply(taskId: string) {
  const invalidate = useInvalidateTasks()
  return useMutation({ mutationFn: (body: string) => api.addGovTaskReply(taskId, body), onSuccess: invalidate })
}

export function useUploadGovTaskAttachment(taskId: string) {
  const invalidate = useInvalidateTasks()
  return useMutation({ mutationFn: (file: File) => api.uploadGovTaskAttachment(taskId, file), onSuccess: invalidate })
}

// ------------------------------------------------------------ المرحلة 3: إحالة القرارات

export const govReferralKeys = {
  all: ['governance', 'referrals'] as const,
  list: ['governance', 'referrals', 'list'] as const,
  panel: (decisionId: string) => ['governance', 'referrals', 'panel', decisionId] as const,
  detail: (id: string) => ['governance', 'referrals', 'detail', id] as const,
}

export function useReferrals() {
  return useQuery({ queryKey: govReferralKeys.list, queryFn: api.fetchReferrals })
}

export function useDecisionReferralPanel(decisionId: string | undefined) {
  return useQuery({
    queryKey: govReferralKeys.panel(decisionId ?? ''),
    queryFn: () => api.fetchDecisionReferralPanel(decisionId as string),
    enabled: !!decisionId,
  })
}

export function useReferral(referralId: string | undefined) {
  return useQuery({
    queryKey: govReferralKeys.detail(referralId ?? ''),
    queryFn: () => api.fetchReferral(referralId as string),
    enabled: !!referralId,
  })
}

function useInvalidateReferrals() {
  const queryClient = useQueryClient()
  return () => queryClient.invalidateQueries({ queryKey: govReferralKeys.all })
}

/** الإحالة ثم (اختياريًا) رفع المرفق — خطوتان مثل مرفقات المهام في النواة. */
export function useCreateReferral() {
  const invalidate = useInvalidateReferrals()
  return useMutation({
    mutationFn: async ({ payload, file }: { payload: GovReferralCreatePayload; file?: File | null }) => {
      const referral = await api.createReferral(payload)
      let attachmentError: unknown = null
      if (file) {
        try {
          await api.uploadReferralAttachment(referral.referral_id, file)
        } catch (err) {
          attachmentError = err
        }
      }
      return { referral, attachmentError }
    },
    onSuccess: invalidate,
  })
}

export function useUploadReferralAttachment(referralId: string) {
  const invalidate = useInvalidateReferrals()
  return useMutation({ mutationFn: (file: File) => api.uploadReferralAttachment(referralId, file), onSuccess: invalidate })
}
