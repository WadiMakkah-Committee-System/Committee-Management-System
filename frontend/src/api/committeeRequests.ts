import { apiClient } from '@/lib/apiClient'
import type {
  CommitteeFormationRequest,
  CommitteeFormationRequestCreatePayload,
  CommitteeFormationRequestUpdatePayload,
  RequestDepartment,
  User,
} from '@/types'

export async function fetchCommitteeRequests(): Promise<CommitteeFormationRequest[]> {
  const { data } = await apiClient.get<CommitteeFormationRequest[]>('/committee-requests')
  return data
}

export async function fetchCommitteeRequest(requestId: string): Promise<CommitteeFormationRequest> {
  const { data } = await apiClient.get<CommitteeFormationRequest>(`/committee-requests/${requestId}`)
  return data
}

/**
 * مراجعة لاما 2026-08-31 (بلاغ خطأ): مرشحو عضوية اللجنة (لطلب تشكيل
 * جديد/تعديل) — من كل الإدارات، بغض النظر عن نطاق users.view لمقدّم/معدّل
 * الطلب (مستقل تمامًا عن /users). راجعي app/api/v1/committees.py::
 * list_committee_eligible_members بالباك-إند.
 */
export async function fetchCommitteeEligibleMembers(): Promise<User[]> {
  const { data } = await apiClient.get<User[]>('/committee-requests/eligible-members')
  return data
}

export async function createCommitteeRequest(
  payload: CommitteeFormationRequestCreatePayload,
): Promise<CommitteeFormationRequest> {
  const { data } = await apiClient.post<CommitteeFormationRequest>('/committee-requests', payload)
  return data
}

export async function updateCommitteeRequest(
  requestId: string,
  payload: CommitteeFormationRequestUpdatePayload,
): Promise<CommitteeFormationRequest> {
  const { data } = await apiClient.patch<CommitteeFormationRequest>(
    `/committee-requests/${requestId}`,
    payload,
  )
  return data
}

/** الإدارات التي يمكن للمستخدم رفع طلبه عن طريق مديرها (إدارات دوره الحالي). */
export async function fetchMyRequestDepartments(): Promise<RequestDepartment[]> {
  const { data } = await apiClient.get<RequestDepartment[]>('/committee-requests/my-departments')
  return data
}

/**
 * RF-COM-300: إرسال الطلب للمرحلة التالية: للمكتب التنفيذي، أو لمدير الإدارة إذا
 * كان مرفوعًا عن طريقه (الوجهة يحددها الباك-إند). note ملاحظة اختيارية.
 */
export async function submitCommitteeRequest(
  requestId: string,
  note: string | null,
): Promise<CommitteeFormationRequest> {
  const { data } = await apiClient.post<CommitteeFormationRequest>(
    `/committee-requests/${requestId}/submit`,
    { note },
  )
  return data
}

/** مدير الإدارة يوافق: يرسل المؤقتة للمكتب التنفيذي، أو تُنشأ الدائمة مباشرة. */
export async function forwardCommitteeRequest(
  requestId: string,
  note: string | null,
): Promise<CommitteeFormationRequest> {
  const { data } = await apiClient.post<CommitteeFormationRequest>(
    `/committee-requests/${requestId}/forward`,
    { note },
  )
  return data
}

/** مدير الإدارة يعيد الطلب لمقدّمه مع سبب إلزامي (department_review → returned). */
export async function returnCommitteeRequestToRequester(
  requestId: string,
  returnReason: string,
): Promise<CommitteeFormationRequest> {
  const { data } = await apiClient.post<CommitteeFormationRequest>(
    `/committee-requests/${requestId}/return-to-requester`,
    { return_reason: returnReason },
  )
  return data
}

/*
 * إجراءات القرار التالية (Phase 4 — واجهات المراجعة والاعتماد، حسب
 * ترقيم Lama الرسمي) — راجعي committee_service.py لتفاصيل RBAC/الحالات
 * الكاملة لكل مسار.
 */

/** المكتب التنفيذي يرجع الطلب لمقدّمه (الادمن) مع سبب إلزامي — غير نهائي (submitted/under_review → returned). */
export async function returnCommitteeRequestToAdmin(
  requestId: string,
  returnReason: string,
): Promise<CommitteeFormationRequest> {
  const { data } = await apiClient.post<CommitteeFormationRequest>(
    `/committee-requests/${requestId}/return-to-admin`,
    { return_reason: returnReason },
  )
  return data
}

/** الرئيس التنفيذي يرجع الطلب للمكتب التنفيذي مع سبب إلزامي — غير نهائي (pending_approval → under_review). */
export async function returnCommitteeRequestToOffice(
  requestId: string,
  returnReason: string,
): Promise<CommitteeFormationRequest> {
  const { data } = await apiClient.post<CommitteeFormationRequest>(
    `/committee-requests/${requestId}/return-to-office`,
    { return_reason: returnReason },
  )
  return data
}

/** RF-COM-400: المكتب التنفيذي يرفع الطلب للرئيس التنفيذي (submitted/under_review → pending_approval). */
export async function escalateCommitteeRequest(
  requestId: string,
  note: string | null,
): Promise<CommitteeFormationRequest> {
  const { data } = await apiClient.post<CommitteeFormationRequest>(
    `/committee-requests/${requestId}/escalate`,
    { note },
  )
  return data
}

/** RF-COM-500: الرئيس التنفيذي يعتمد الطلب — نهائي، ينشئ اللجنة تلقائيًا (pending_approval → approved). */
export async function approveCommitteeRequest(requestId: string): Promise<CommitteeFormationRequest> {
  const { data } = await apiClient.post<CommitteeFormationRequest>(
    `/committee-requests/${requestId}/approve`,
  )
  return data
}

/** RF-COM-600: الرئيس التنفيذي يرفض الطلب نهائيًا مع سبب إلزامي (pending_approval → rejected). */
export async function rejectCommitteeRequest(
  requestId: string,
  rejectionReason: string,
): Promise<CommitteeFormationRequest> {
  const { data } = await apiClient.post<CommitteeFormationRequest>(
    `/committee-requests/${requestId}/reject`,
    { rejection_reason: rejectionReason },
  )
  return data
}
