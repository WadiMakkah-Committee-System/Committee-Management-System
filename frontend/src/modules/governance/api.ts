/** واجهات وحدة الحوكمة — تقابل app/modules/governance/api.py (/api/v1/governance). */
import { apiClient } from '@/lib/apiClient'
import type {
  GovAssignOption,
  GovTask,
  GovTaskAttachment,
  GovTaskCreatePayload,
  GovTaskDetail,
  GovTaskReply,
  GovTaskStatus,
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

// ------------------------------------------------------------ المرحلة 2: مهام الجهات (/governance/tasks)

export async function fetchAssignOptions(): Promise<GovAssignOption[]> {
  const { data } = await apiClient.get<GovAssignOption[]>(`${BASE}/tasks/assign-options`)
  return data
}

export async function fetchGovTasks(): Promise<GovTask[]> {
  const { data } = await apiClient.get<GovTask[]>(`${BASE}/tasks`)
  return data
}

export async function fetchGovTask(taskId: string): Promise<GovTaskDetail> {
  const { data } = await apiClient.get<GovTaskDetail>(`${BASE}/tasks/${taskId}`)
  return data
}

export async function createGovTask(payload: GovTaskCreatePayload): Promise<GovTask> {
  const { data } = await apiClient.post<GovTask>(`${BASE}/tasks`, payload)
  return data
}

export async function updateGovTaskStatus(taskId: string, status: GovTaskStatus): Promise<GovTaskDetail> {
  const { data } = await apiClient.patch<GovTaskDetail>(`${BASE}/tasks/${taskId}/status`, { status })
  return data
}

export async function addGovTaskReply(taskId: string, body: string): Promise<GovTaskReply> {
  const { data } = await apiClient.post<GovTaskReply>(`${BASE}/tasks/${taskId}/replies`, { body })
  return data
}

export async function uploadGovTaskAttachment(taskId: string, file: File): Promise<GovTaskAttachment> {
  const form = new FormData()
  form.append('file', file)
  const { data } = await apiClient.post<GovTaskAttachment>(`${BASE}/tasks/${taskId}/attachments`, form, {
    headers: { 'Content-Type': 'multipart/form-data' },
  })
  return data
}

export async function fetchGovTaskAttachmentBlob(taskId: string, attachmentId: string): Promise<Blob> {
  const response = await apiClient.get(`${BASE}/tasks/${taskId}/attachments/${attachmentId}/download`, {
    responseType: 'blob',
  })
  return response.data as Blob
}
