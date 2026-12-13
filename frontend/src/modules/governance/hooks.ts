/**
 * الهدف: استعلامات React Query لوحدة الحوكمة (الجهات والمسارات).
 * أي تعديل على الجهات يحدّث المسارات أيضًا (حذف جهة يحذف مساراتها).
 */
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import * as api from './api'
import type {
  GovDecisionAssignmentDetail,
  GovDecisionAssignPayload,
  GovSharePayload,
  GovTaskCreatePayload,
  GovTaskDetail,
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

/**
 * بلاغ لجين 2026-12-13: مهمة جديدة يسندها مجلس الإدارة للجنتها ما تظهر
 * إلا بتحديث الصفحة يدويًا. نفس نمط useGovTask/refetchIntervalMs بالضبط —
 * اختياري حتى لا يتأثر أي استدعاء آخر بلا الخيار (EntityTasksSection.tsx
 * يفعّله أثناء بقاء صفحة المهام مفتوحة فقط).
 */
export function useGovTasks(options?: { refetchIntervalMs?: number }) {
  return useQuery({
    queryKey: govTaskKeys.list,
    queryFn: api.fetchGovTasks,
    refetchInterval: options?.refetchIntervalMs,
  })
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

/** نفس useAssignmentWriter بوحدة القرارات بالضبط — يحدّث الكاش فورًا بدل انتظار إعادة الجلب. */
function useGovTaskWriter(taskId: string) {
  const queryClient = useQueryClient()
  return (detail: GovTaskDetail) => {
    queryClient.setQueryData(govTaskKeys.detail(taskId), detail)
    queryClient.invalidateQueries({ queryKey: govTaskKeys.list })
  }
}

export function useEditGovTaskReply(taskId: string) {
  const write = useGovTaskWriter(taskId)
  return useMutation({
    mutationFn: ({ replyId, body }: { replyId: string; body: string }) => api.editGovTaskReply(taskId, replyId, body),
    onSuccess: write,
  })
}

export function useDeleteGovTaskReply(taskId: string) {
  const write = useGovTaskWriter(taskId)
  return useMutation({ mutationFn: (replyId: string) => api.deleteGovTaskReply(taskId, replyId), onSuccess: write })
}

// ------------------------------------------------------------ إسناد القرارات وتعميمها (g0004)

export const govDecisionKeys = {
  all: ['governance', 'decisions'] as const,
  options: ['governance', 'decisions', 'options'] as const,
  meetings: (committeeId?: string) => ['governance', 'decisions', 'meetings', committeeId ?? 'all'] as const,
  list: ['governance', 'decisions', 'list'] as const,
  shares: ['governance', 'decisions', 'shares'] as const,
  detail: (id: string) => ['governance', 'decisions', 'detail', id] as const,
  panel: (decisionId: string) => ['governance', 'decisions', 'panel', decisionId] as const,
}

export function useDecisionAssignOptions() {
  return useQuery({ queryKey: govDecisionKeys.options, queryFn: api.fetchDecisionAssignOptions, staleTime: 60_000 })
}

export function useMeetingDecisions(committeeId?: string, enabled = true) {
  return useQuery({
    queryKey: govDecisionKeys.meetings(committeeId),
    queryFn: () => api.fetchMeetingDecisions(committeeId),
    enabled,
  })
}

/**
 * بلاغ لجين 2026-12-13: قرار جديد يُسند للجنة ما يظهر إلا بريفرش يدوي —
 * نفس نمط useGovTasks/refetchIntervalMs بالضبط (اختياري، لا يؤثر على أي
 * استدعاء آخر بلا الخيار).
 */
export function useDecisionAssignments(options?: { refetchIntervalMs?: number }) {
  return useQuery({
    queryKey: govDecisionKeys.list,
    queryFn: api.fetchDecisionAssignments,
    refetchInterval: options?.refetchIntervalMs,
  })
}

export function useMyDecisionShares() {
  return useQuery({ queryKey: govDecisionKeys.shares, queryFn: api.fetchMyShares })
}

/**
 * تحديث 2026-12-08 (طلب لجين — نفس بلاغ محادثة المهام بالضبط): refetchIntervalMs
 * اختياري حتى تظهر الردود الجديدة بدون تحديث يدوي للصفحة، بنفس نمط
 * useGovTask(taskId, { refetchIntervalMs }) تمامًا — Observer مستقل لكل نداء
 * فلا يتأثر أي استدعاء آخر لهذا الـhook بدون الخيار.
 */
export function useDecisionAssignment(
  assignmentId: string | undefined,
  options?: { refetchIntervalMs?: number },
) {
  return useQuery({
    queryKey: govDecisionKeys.detail(assignmentId ?? ''),
    queryFn: () => api.fetchDecisionAssignment(assignmentId as string),
    enabled: !!assignmentId,
    refetchInterval: options?.refetchIntervalMs,
  })
}

export function useDecisionPanel(decisionId: string | undefined) {
  return useQuery({
    queryKey: govDecisionKeys.panel(decisionId ?? ''),
    queryFn: () => api.fetchDecisionPanel(decisionId as string),
    enabled: !!decisionId,
  })
}

/** بعد أي تغيير: قوائم الوحدة + قائمة قرارات النواة (القرار الجديد من الإسناد يظهر فيها). */
function useInvalidateDecisionData() {
  const queryClient = useQueryClient()
  return () => {
    queryClient.invalidateQueries({ queryKey: govDecisionKeys.all })
    queryClient.invalidateQueries({ queryKey: ['decisions'] })
  }
}

export function useCreateDecisionAssignments() {
  const invalidate = useInvalidateDecisionData()
  return useMutation({
    mutationFn: ({ payload, files }: { payload: GovDecisionAssignPayload; files: File[] }) =>
      api.createDecisionAssignments(payload, files),
    onSuccess: invalidate,
  })
}

export function useShareDecision() {
  const invalidate = useInvalidateDecisionData()
  return useMutation({ mutationFn: (payload: GovSharePayload) => api.shareDecision(payload), onSuccess: invalidate })
}

/** تحديث الحالة والمحادثة: نحط الرد الراجع من الخادم مباشرة في ذاكرة التفاصيل بدل جلب جديد. */
function useAssignmentWriter(assignmentId: string) {
  const queryClient = useQueryClient()
  return (detail: GovDecisionAssignmentDetail) => {
    queryClient.setQueryData(govDecisionKeys.detail(assignmentId), detail)
    queryClient.invalidateQueries({ queryKey: govDecisionKeys.list })
  }
}

export function useUpdateAssignmentStatus(assignmentId: string) {
  const write = useAssignmentWriter(assignmentId)
  return useMutation({ mutationFn: (status: string) => api.updateAssignmentStatus(assignmentId, status), onSuccess: write })
}

export function useAddAssignmentReply(assignmentId: string) {
  const write = useAssignmentWriter(assignmentId)
  return useMutation({
    mutationFn: ({ body, files }: { body: string; files: File[] }) => api.addAssignmentReply(assignmentId, body, files),
    onSuccess: write,
  })
}

export function useAddAssignmentAttachment(assignmentId: string) {
  const write = useAssignmentWriter(assignmentId)
  return useMutation({
    mutationFn: (file: File) => api.addAssignmentAttachment(assignmentId, file),
    onSuccess: write,
  })
}

export function useEditAssignmentReply(assignmentId: string) {
  const write = useAssignmentWriter(assignmentId)
  return useMutation({
    mutationFn: ({ replyId, body }: { replyId: string; body: string }) => api.editAssignmentReply(assignmentId, replyId, body),
    onSuccess: write,
  })
}

export function useDeleteAssignmentReply(assignmentId: string) {
  const write = useAssignmentWriter(assignmentId)
  return useMutation({ mutationFn: (replyId: string) => api.deleteAssignmentReply(assignmentId, replyId), onSuccess: write })
}
