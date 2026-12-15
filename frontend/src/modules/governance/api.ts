/** واجهات وحدة الحوكمة — تقابل app/modules/governance/api.py (/api/v1/governance). */
import { apiClient } from '@/lib/apiClient'
import type {
  GovAssignOption,
  GovAssignResult,
  GovDecisionAssignment,
  GovDecisionAssignmentDetail,
  GovDecisionAssignOption,
  GovDecisionAssignPayload,
  GovDecisionPanel,
  GovMeetingDecisionsGroup,
  GovShare,
  GovSharePayload,
  GovShareResult,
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

export async function editGovTaskReply(taskId: string, replyId: string, body: string): Promise<GovTaskDetail> {
  const { data } = await apiClient.patch<GovTaskDetail>(`${BASE}/tasks/${taskId}/replies/${replyId}`, { body })
  return data
}

export async function deleteGovTaskReply(taskId: string, replyId: string): Promise<GovTaskDetail> {
  const { data } = await apiClient.delete<GovTaskDetail>(`${BASE}/tasks/${taskId}/replies/${replyId}`)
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

// ------------------------------------------------------------ إسناد القرارات وتعميمها (/governance/decision-*)

const ASG = `${BASE}/decision-assignments`

export async function fetchDecisionAssignOptions(): Promise<GovDecisionAssignOption[]> {
  const { data } = await apiClient.get<GovDecisionAssignOption[]>(`${ASG}/options`)
  return data
}

export async function fetchMeetingDecisions(committeeId?: string): Promise<GovMeetingDecisionsGroup[]> {
  const { data } = await apiClient.get<GovMeetingDecisionsGroup[]>(`${ASG}/meeting-decisions`, {
    params: committeeId ? { committee_id: committeeId } : undefined,
  })
  return data
}

export async function fetchDecisionAssignments(): Promise<GovDecisionAssignment[]> {
  const { data } = await apiClient.get<GovDecisionAssignment[]>(ASG)
  return data
}

export async function fetchDecisionAssignment(assignmentId: string): Promise<GovDecisionAssignmentDetail> {
  const { data } = await apiClient.get<GovDecisionAssignmentDetail>(`${ASG}/${assignmentId}`)
  return data
}

/** الإسناد والمرفقات في طلب واحد (multipart): ملف واحد يظهر في كل الإسنادات الناتجة. */
export async function createDecisionAssignments(payload: GovDecisionAssignPayload, files: File[]): Promise<GovAssignResult> {
  const form = new FormData()
  form.append('payload', JSON.stringify(payload))
  files.forEach((f) => form.append('files', f))
  const { data } = await apiClient.post<GovAssignResult>(ASG, form, { headers: { 'Content-Type': 'multipart/form-data' } })
  return data
}

export async function updateAssignmentStatus(assignmentId: string, status: string): Promise<GovDecisionAssignmentDetail> {
  const { data } = await apiClient.patch<GovDecisionAssignmentDetail>(`${ASG}/${assignmentId}/status`, { status })
  return data
}

export async function addAssignmentReply(assignmentId: string, body: string, files: File[]): Promise<GovDecisionAssignmentDetail> {
  const form = new FormData()
  if (body.trim()) form.append('body', body)
  files.forEach((f) => form.append('files', f))
  const { data } = await apiClient.post<GovDecisionAssignmentDetail>(`${ASG}/${assignmentId}/replies`, form, {
    headers: { 'Content-Type': 'multipart/form-data' },
  })
  return data
}

/** مرفق مباشر للإسناد بلا رد (طلب لجين 2026-12-08 — نفس رفع مرفق مهمة الجهة). */
export async function addAssignmentAttachment(assignmentId: string, file: File): Promise<GovDecisionAssignmentDetail> {
  const form = new FormData()
  form.append('file', file)
  const { data } = await apiClient.post<GovDecisionAssignmentDetail>(`${ASG}/${assignmentId}/attachments`, form, {
    headers: { 'Content-Type': 'multipart/form-data' },
  })
  return data
}

export async function editAssignmentReply(assignmentId: string, replyId: string, body: string): Promise<GovDecisionAssignmentDetail> {
  const { data } = await apiClient.patch<GovDecisionAssignmentDetail>(`${ASG}/${assignmentId}/replies/${replyId}`, { body })
  return data
}

export async function deleteAssignmentReply(assignmentId: string, replyId: string): Promise<GovDecisionAssignmentDetail> {
  const { data } = await apiClient.delete<GovDecisionAssignmentDetail>(`${ASG}/${assignmentId}/replies/${replyId}`)
  return data
}

export async function fetchAssignmentFileBlob(
  assignmentId: string,
  kind: 'attachments' | 'decision-documents',
  fileId: string,
): Promise<Blob> {
  const response = await apiClient.get(`${ASG}/${assignmentId}/${kind}/${fileId}/download`, { responseType: 'blob' })
  return response.data as Blob
}

export async function fetchDecisionPanel(decisionId: string): Promise<GovDecisionPanel> {
  const { data } = await apiClient.get<GovDecisionPanel>(`${BASE}/decision-panel/${decisionId}`)
  return data
}

export async function shareDecision(payload: GovSharePayload): Promise<GovShareResult> {
  const { data } = await apiClient.post<GovShareResult>(`${BASE}/decision-shares`, payload)
  return data
}

export async function fetchMyShares(): Promise<GovShare[]> {
  const { data } = await apiClient.get<GovShare[]>(`${BASE}/decision-shares/mine`)
  return data
}
