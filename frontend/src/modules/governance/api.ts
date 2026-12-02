/** واجهات وحدة الحوكمة — تقابل app/modules/governance/api.py (/api/v1/governance). */
import { apiClient } from '@/lib/apiClient'
import type {
  GovEntity,
  GovEntityCreatePayload,
  GovEntityUpdatePayload,
  GovRoutingRule,
  GovRoutingRuleCreatePayload,
  GovRoutingRuleUpdatePayload,
} from './types'

const BASE = '/governance'

export async function fetchEntities(): Promise<GovEntity[]> {
  const { data } = await apiClient.get<GovEntity[]>(`${BASE}/entities`)
  return data
}

export async function createEntity(payload: GovEntityCreatePayload): Promise<GovEntity> {
  const { data } = await apiClient.post<GovEntity>(`${BASE}/entities`, payload)
  return data
}

export async function updateEntity(entityId: string, payload: GovEntityUpdatePayload): Promise<GovEntity> {
  const { data } = await apiClient.patch<GovEntity>(`${BASE}/entities/${entityId}`, payload)
  return data
}

export async function deleteEntity(entityId: string): Promise<void> {
  await apiClient.delete(`${BASE}/entities/${entityId}`)
}

export async function fetchRoutes(): Promise<GovRoutingRule[]> {
  const { data } = await apiClient.get<GovRoutingRule[]>(`${BASE}/routes`)
  return data
}

export async function createRoute(payload: GovRoutingRuleCreatePayload): Promise<GovRoutingRule> {
  const { data } = await apiClient.post<GovRoutingRule>(`${BASE}/routes`, payload)
  return data
}

export async function updateRoute(ruleId: string, payload: GovRoutingRuleUpdatePayload): Promise<GovRoutingRule> {
  const { data } = await apiClient.patch<GovRoutingRule>(`${BASE}/routes/${ruleId}`, payload)
  return data
}

export async function deleteRoute(ruleId: string): Promise<void> {
  await apiClient.delete(`${BASE}/routes/${ruleId}`)
}
