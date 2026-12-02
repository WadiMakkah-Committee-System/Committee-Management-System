/**
 * الهدف: استعلامات React Query لوحدة الحوكمة (الجهات والمسارات).
 * أي تعديل على الجهات يحدّث المسارات أيضًا (حذف جهة يحذف مساراتها).
 */
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import * as api from './api'
import type {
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
