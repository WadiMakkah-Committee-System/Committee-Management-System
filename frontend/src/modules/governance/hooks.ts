/**
 * الهدف: استعلامات React Query لوحدة الحوكمة (الجهات والمسارات).
 * أي تعديل على الجهات يحدّث المسارات أيضًا (حذف جهة يحذف مساراتها).
 */
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import * as api from './api'
import type {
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

export function useGovTask(taskId: string | undefined) {
  return useQuery({
    queryKey: govTaskKeys.detail(taskId ?? ''),
    queryFn: () => api.fetchGovTask(taskId as string),
    enabled: !!taskId,
  })
}

function useInvalidateTasks() {
  const queryClient = useQueryClient()
  return () => queryClient.invalidateQueries({ queryKey: govTaskKeys.all })
}

export function useCreateGovTask() {
  const invalidate = useInvalidateTasks()
  return useMutation({ mutationFn: (p: GovTaskCreatePayload) => api.createGovTask(p), onSuccess: invalidate })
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
