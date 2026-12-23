import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import * as committeeRequestsApi from '@/api/committeeRequests'
import type { CommitteeFormationRequestCreatePayload, CommitteeFormationRequestUpdatePayload } from '@/types'
import { REFERENCE_STALE_TIME } from '@/hooks/useCommittees'

export const committeeRequestsKeys = {
  all: ['committee-requests'] as const,
  detail: (requestId: string) => ['committee-requests', requestId] as const,
}

/** options.enabled: قائمة كل المستخدمين المؤهلين — تُجلب فقط عند فتح نموذج الطلب. */
export function useCommitteeEligibleMembers(options?: { enabled?: boolean }) {
  return useQuery({
    queryKey: ['committee-requests', 'eligible-members'] as const,
    queryFn: () => committeeRequestsApi.fetchCommitteeEligibleMembers(),
    staleTime: REFERENCE_STALE_TIME, // بيانات مرجعية — راجعي useCommittees.ts
    enabled: options?.enabled ?? true,
  })
}

/** إدارات المستخدم لرفع الطلب عن طريق مديرها — تُجلب فقط عند الحاجة لها بالنموذج. */
export function useMyRequestDepartments(options: { enabled: boolean }) {
  return useQuery({
    queryKey: ['committee-requests', 'my-departments'] as const,
    queryFn: committeeRequestsApi.fetchMyRequestDepartments,
    enabled: options.enabled,
  })
}

export function useCommitteeRequests() {
  return useQuery({
    queryKey: committeeRequestsKeys.all,
    queryFn: committeeRequestsApi.fetchCommitteeRequests,
  })
}

export function useCommitteeRequestDetail(requestId: string | undefined) {
  return useQuery({
    queryKey: committeeRequestsKeys.detail(requestId ?? ''),
    queryFn: () => committeeRequestsApi.fetchCommitteeRequest(requestId as string),
    enabled: !!requestId,
  })
}

function invalidateCommitteeRequestQueries(
  queryClient: ReturnType<typeof useQueryClient>,
  requestId?: string,
) {
  queryClient.invalidateQueries({ queryKey: committeeRequestsKeys.all })
  if (requestId) {
    queryClient.invalidateQueries({ queryKey: committeeRequestsKeys.detail(requestId) })
  }
}

export function useCreateCommitteeRequest() {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: (payload: CommitteeFormationRequestCreatePayload) =>
      committeeRequestsApi.createCommitteeRequest(payload),
    onSuccess: () => invalidateCommitteeRequestQueries(queryClient),
  })
}

export function useUpdateCommitteeRequest() {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: ({
      requestId,
      payload,
    }: {
      requestId: string
      payload: CommitteeFormationRequestUpdatePayload
    }) => committeeRequestsApi.updateCommitteeRequest(requestId, payload),
    onSuccess: (_data, variables) => invalidateCommitteeRequestQueries(queryClient, variables.requestId),
  })
}

export function useSubmitCommitteeRequest() {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: ({ requestId, note }: { requestId: string; note: string | null }) =>
      committeeRequestsApi.submitCommitteeRequest(requestId, note),
    onSuccess: (_data, variables) => invalidateCommitteeRequestQueries(queryClient, variables.requestId),
  })
}

/** مدير الإدارة: إرسال للمكتب التنفيذي أو إنشاء اللجنة الدائمة. */
export function useForwardCommitteeRequest() {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: ({ requestId, note }: { requestId: string; note: string | null }) =>
      committeeRequestsApi.forwardCommitteeRequest(requestId, note),
    onSuccess: (_data, variables) => invalidateCommitteeRequestQueries(queryClient, variables.requestId),
  })
}

/** مدير الإدارة: إرجاع لمقدّم الطلب. */
export function useReturnCommitteeRequestToRequester() {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: ({ requestId, returnReason }: { requestId: string; returnReason: string }) =>
      committeeRequestsApi.returnCommitteeRequestToRequester(requestId, returnReason),
    onSuccess: (_data, variables) => invalidateCommitteeRequestQueries(queryClient, variables.requestId),
  })
}

export function useReturnCommitteeRequestToAdmin() {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: ({ requestId, returnReason }: { requestId: string; returnReason: string }) =>
      committeeRequestsApi.returnCommitteeRequestToAdmin(requestId, returnReason),
    onSuccess: (_data, variables) => invalidateCommitteeRequestQueries(queryClient, variables.requestId),
  })
}

export function useReturnCommitteeRequestToOffice() {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: ({ requestId, returnReason }: { requestId: string; returnReason: string }) =>
      committeeRequestsApi.returnCommitteeRequestToOffice(requestId, returnReason),
    onSuccess: (_data, variables) => invalidateCommitteeRequestQueries(queryClient, variables.requestId),
  })
}

export function useEscalateCommitteeRequest() {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: ({ requestId, note }: { requestId: string; note: string | null }) =>
      committeeRequestsApi.escalateCommitteeRequest(requestId, note),
    onSuccess: (_data, variables) => invalidateCommitteeRequestQueries(queryClient, variables.requestId),
  })
}

export function useApproveCommitteeRequest() {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: (requestId: string) => committeeRequestsApi.approveCommitteeRequest(requestId),
    onSuccess: (_data, requestId) => invalidateCommitteeRequestQueries(queryClient, requestId),
  })
}

export function useRejectCommitteeRequest() {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: ({ requestId, rejectionReason }: { requestId: string; rejectionReason: string }) =>
      committeeRequestsApi.rejectCommitteeRequest(requestId, rejectionReason),
    onSuccess: (_data, variables) => invalidateCommitteeRequestQueries(queryClient, variables.requestId),
  })
}
