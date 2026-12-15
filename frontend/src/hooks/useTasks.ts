import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import * as tasksApi from '@/api/tasks'
import type { Task, TaskConversation, TaskCreatePayload, TaskStatus, TaskUpdatePayload } from '@/types'
import { seedFromLists } from '@/lib/listCache'
import { applyOptimistic, patchEverywhere, removeFromLists, rollbackOptimistic } from '@/lib/optimistic'

export const tasksKeys = {
  all: ['tasks'] as const,
  detail: (taskId: string) => ['tasks', taskId] as const,
  activity: (taskId: string) => ['tasks', taskId, 'activity'] as const,
  conversation: (taskId: string) => ['tasks', taskId, 'conversation'] as const,
}

/**
 * بلاغ لجين 2026-12-13: مهمة جديدة ما تظهر إلا بريفرش يدوي للصفحة —
 * Polling اختياري بنفس نمط وحدة الحوكمة بالضبط (refetchIntervalMs)،
 * يفعّله فقط من يطلبه صراحة (TasksPage.tsx أثناء بقاء الصفحة مفتوحة).
 */
export function useTasks(options?: { refetchIntervalMs?: number }) {
  return useQuery({
    queryKey: tasksKeys.all,
    queryFn: tasksApi.fetchTasks,
    refetchInterval: options?.refetchIntervalMs,
  })
}

/**
 * اللجان التي يملك فيها المستخدم الحالي tasks.create فعليًا عبر دور
 * اللجنة (لا الرئاسة فقط) — راجعي TasksPage.tsx chairableCommittees
 * وtask_service.access.creatable_committee_ids (إصلاح بلاغ لجين 2026-12،
 * نفس نمط useSchedulableCommitteeIds بوحدة الاجتماعات بالضبط).
 */
export function useCreatableCommitteeIds() {
  return useQuery({
    queryKey: ['tasks', 'creatable-committees'] as const,
    queryFn: tasksApi.fetchCreatableCommitteeIds,
    staleTime: 60_000,
  })
}

/**
 * تحميل مسبق لتفاصيل مهمة عند مرور الماوس على رابطها (تحسين أداء 2026-10-24) —
 * لو البيانات حديثة أصلًا بالكاش (staleTime) لا يُرسَل أي طلب.
 */
export function usePrefetchTask() {
  const queryClient = useQueryClient()
  return (taskId: string) =>
    queryClient.prefetchQuery({
      queryKey: tasksKeys.detail(taskId),
      queryFn: () => tasksApi.fetchTask(taskId),
      // لو العنصر بقائمة حديثة لا يُرسَل طلب (نفس seedFromLists بصفحة التفاصيل).
      ...seedFromLists<Task>(queryClient, tasksKeys.all, (t) => t.task_id === taskId, { exact: true }),
    })
}

export function useTaskDetail(taskId: string | undefined) {
  const queryClient = useQueryClient()
  return useQuery({
    queryKey: tasksKeys.detail(taskId ?? ''),
    queryFn: () => tasksApi.fetchTask(taskId as string),
    enabled: !!taskId,
  // يُعرض فورًا من القائمة إن كان فيها (نفس الشكل) — راجعي lib/listCache.ts.
    ...seedFromLists<Task>(queryClient, tasksKeys.all, (t) => t.task_id === taskId, { exact: true }),
  })
}

/** مسار المهمة الموحَّد (إعادة إسناد + تغييرات حالة/أولوية/بيانات) — راجعي app/services/task_service.get_task_activity بالباك-إند. */
export function useTaskActivity(taskId: string | undefined) {
  return useQuery({
    queryKey: tasksKeys.activity(taskId ?? ''),
    queryFn: () => tasksApi.fetchTaskActivity(taskId as string),
    enabled: !!taskId,
  })
}

function invalidateTaskQueries(queryClient: ReturnType<typeof useQueryClient>, taskId?: string) {
  queryClient.invalidateQueries({ queryKey: tasksKeys.all })
  if (taskId) {
    queryClient.invalidateQueries({ queryKey: tasksKeys.detail(taskId) })
    queryClient.invalidateQueries({ queryKey: tasksKeys.activity(taskId) })
  }
}

export function useCreateTask() {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: (payload: TaskCreatePayload) => tasksApi.createTask(payload),
    onSuccess: () => invalidateTaskQueries(queryClient),
  })
}

export function useUpdateTask() {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: ({ taskId, payload }: { taskId: string; payload: TaskUpdatePayload }) =>
      tasksApi.updateTask(taskId, payload),
    onSuccess: (_data, variables) => invalidateTaskQueries(queryClient, variables.taskId),
  })
}

export function useDeleteTask() {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: (taskId: string) => tasksApi.deleteTask(taskId),
    // تحديث متفائل: المهمة تختفي من القوائم فورًا، وترجع لو فشل الحذف.
    onMutate: (taskId) =>
      applyOptimistic(queryClient, [
        { queryKey: tasksKeys.all, update: removeFromLists<Task>((t) => t.task_id === taskId) },
      ]),
    onError: (_err, _taskId, snapshot) => rollbackOptimistic(queryClient, snapshot),
    onSettled: () => invalidateTaskQueries(queryClient),
  })
}

export function useUpdateTaskStatus() {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: ({ taskId, status }: { taskId: string; status: TaskStatus }) =>
      tasksApi.updateTaskStatus(taskId, status),
    // تحديث متفائل: الحالة الجديدة تظهر فورًا بالقائمة والتفاصيل.
    onMutate: ({ taskId, status }) =>
      applyOptimistic(queryClient, [
        {
          queryKey: tasksKeys.all,
          update: patchEverywhere<Task>((t) => t.task_id === taskId, (t) => ({ ...t, status })),
        },
      ]),
    onError: (_err, _vars, snapshot) => rollbackOptimistic(queryClient, snapshot),
    // رد السيرفر هو المهمة المحدَّثة كاملة — نضعه بالكاش مباشرة بدل طلب جلب إضافي للتفاصيل.
    onSuccess: (task) => queryClient.setQueryData(tasksKeys.detail(task.task_id), task),
    onSettled: (_data, _err, variables) => {
      queryClient.invalidateQueries({ queryKey: tasksKeys.all, exact: true })
      queryClient.invalidateQueries({ queryKey: tasksKeys.activity(variables.taskId) })
      // إكمال المهمة يقفل المحادثة (قراءة فقط).
      queryClient.invalidateQueries({ queryKey: tasksKeys.conversation(variables.taskId) })
    },
  })
}

export function useReassignTask() {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: ({ taskId, assigneeUserId }: { taskId: string; assigneeUserId: string }) =>
      tasksApi.reassignTask(taskId, { assignee_user_id: assigneeUserId }),
    onSuccess: (_data, variables) => invalidateTaskQueries(queryClient, variables.taskId),
  })
}

/** مرفقات المهمة — راجعي task_service.attachments بالباك-إند. */
export function useTaskAttachments(taskId: string | undefined) {
  return useQuery({
    queryKey: ['tasks', taskId, 'attachments'],
    queryFn: () => tasksApi.fetchTaskAttachments(taskId as string),
    enabled: !!taskId,
  })
}

export function useUploadTaskAttachment() {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: ({ taskId, file }: { taskId: string; file: File }) =>
      tasksApi.uploadTaskAttachment(taskId, file),
    onSuccess: (_data, variables) =>
      queryClient.invalidateQueries({ queryKey: ['tasks', variables.taskId, 'attachments'] }),
  })
}

export function useDeleteTaskAttachment() {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: ({ taskId, documentId }: { taskId: string; documentId: string }) =>
      tasksApi.deleteTaskAttachment(taskId, documentId),
    onSuccess: (_data, variables) =>
      queryClient.invalidateQueries({ queryKey: ['tasks', variables.taskId, 'attachments'] }),
  })
}

/** مفتاح محادثة مكلّف: null = المحادثة الافتراضية اللي يختارها الخادم. */
function conversationKey(taskId: string, assigneeId: string | null) {
  return [...tasksKeys.conversation(taskId), assigneeId ?? 'default'] as const
}

/**
 * محادثة مكلّف في المهمة (0055 — محادثة لكل مكلّف، 2026-12-14). enabled للأطراف فقط
 * (الرئيس، الأمين، المكلّف الحالي أو السابق) حتى ما يطلبها غيرهم ويرجع 403.
 * تتحدّث كل 10 ثوانٍ والصفحة ظاهرة (مثل محادثة الحوكمة).
 */
export function useTaskConversation(taskId: string | undefined, assigneeId: string | null, enabled: boolean) {
  return useQuery({
    queryKey: conversationKey(taskId ?? '', assigneeId),
    queryFn: () => tasksApi.fetchTaskConversation(taskId!, assigneeId),
    enabled: !!taskId && enabled,
    refetchInterval: 10_000,
  })
}

/** يحفظ المحادثة الراجعة من الخادم بعد أي عملية (بدون طلب جلب إضافي). */
function useConversationWriter(taskId: string, assigneeId: string | null) {
  const queryClient = useQueryClient()
  return (conversation: TaskConversation) =>
    queryClient.setQueryData(conversationKey(taskId, assigneeId), conversation)
}

export function useAddTaskReply(taskId: string, assigneeId: string | null) {
  const write = useConversationWriter(taskId, assigneeId)
  return useMutation({
    mutationFn: ({ body, files }: { body: string; files: File[] }) => tasksApi.addTaskReply(taskId, body, files),
    onSuccess: write,
  })
}

export function useEditTaskReply(taskId: string, assigneeId: string | null) {
  const write = useConversationWriter(taskId, assigneeId)
  return useMutation({
    mutationFn: ({ replyId, body }: { replyId: string; body: string }) => tasksApi.editTaskReply(taskId, replyId, body),
    onSuccess: write,
  })
}

export function useDeleteTaskReply(taskId: string, assigneeId: string | null) {
  const write = useConversationWriter(taskId, assigneeId)
  return useMutation({
    mutationFn: (replyId: string) => tasksApi.deleteTaskReply(taskId, replyId),
    onSuccess: write,
  })
}
