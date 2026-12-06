import { useMutation, useQuery } from '@tanstack/react-query'
import * as api from '@/api/committeeAttachments'

/**
 * تصنيف "مرفقات اللجنة" — استعلام لكل مستوى، مفعَّل فقط لما مستواه مفتوح
 * فعليًا (enabled)، فلا يُرسَل أي طلب لمستوى لم يطلبه المستخدم.
 * staleTime دقيقة: الرجوع والتقدم بين المستويات لا يعيد الطلب نفسه.
 */
const STALE = 60_000

export const committeeAttachmentsKeys = {
  committees: ['committee-attachments', 'committees'] as const,
  meetings: (committeeId: string) => ['committee-attachments', 'meetings', committeeId] as const,
  bundle: (meetingId: string) => ['committee-attachments', 'bundle', meetingId] as const,
  tasks: (committeeId: string) => ['committee-attachments', 'tasks', committeeId] as const,
  govTasks: (committeeId: string) => ['committee-attachments', 'gov-tasks', committeeId] as const,
  decisions: (committeeId: string) => ['committee-attachments', 'decisions', committeeId] as const,
}

export function useAttachmentCommittees(enabled: boolean) {
  return useQuery({
    queryKey: committeeAttachmentsKeys.committees,
    queryFn: api.fetchAttachmentCommittees,
    enabled,
    staleTime: STALE,
  })
}

export function useAttachmentCommitteeMeetings(committeeId: string | null) {
  return useQuery({
    queryKey: committeeAttachmentsKeys.meetings(committeeId ?? ''),
    queryFn: () => api.fetchAttachmentCommitteeMeetings(committeeId!),
    enabled: !!committeeId,
    staleTime: STALE,
  })
}

export function useAttachmentCommitteeTasks(committeeId: string | null) {
  return useQuery({
    queryKey: committeeAttachmentsKeys.tasks(committeeId ?? ''),
    queryFn: () => api.fetchAttachmentCommitteeTasks(committeeId!),
    enabled: !!committeeId,
    staleTime: STALE,
  })
}

/** مهام الجهات (وحدة الحوكمة) — تُدمَج بالواجهة مع useAttachmentCommitteeTasks
 * أعلاه بقائمة واحدة (راجعي CommitteeAttachmentsBrowser.tsx TasksLevel). */
export function useAttachmentCommitteeGovTasks(committeeId: string | null) {
  return useQuery({
    queryKey: committeeAttachmentsKeys.govTasks(committeeId ?? ''),
    queryFn: () => api.fetchAttachmentCommitteeGovTasks(committeeId!),
    enabled: !!committeeId,
    staleTime: STALE,
  })
}

export function useAttachmentCommitteeDecisions(committeeId: string | null) {
  return useQuery({
    queryKey: committeeAttachmentsKeys.decisions(committeeId ?? ''),
    queryFn: () => api.fetchAttachmentCommitteeDecisions(committeeId!),
    enabled: !!committeeId,
    staleTime: STALE,
  })
}

export function useAttachmentMeetingBundle(meetingId: string | null) {
  return useQuery({
    queryKey: committeeAttachmentsKeys.bundle(meetingId ?? ''),
    queryFn: () => api.fetchAttachmentMeetingBundle(meetingId!),
    enabled: !!meetingId,
    staleTime: STALE,
  })
}

/** تنزيل المحضر PDF (نفس آلية تنزيل مرفقات الاجتماع — Blob ثم رابط مؤقت). */
export function useDownloadMinutesPdf() {
  return useMutation({
    mutationFn: async (meetingId: string) => {
      const { blob, fileName } = await api.fetchMinutesPdfBlob(meetingId)
      const url = URL.createObjectURL(blob)
      const link = document.createElement('a')
      link.href = url
      link.download = fileName
      document.body.appendChild(link)
      link.click()
      link.remove()
      URL.revokeObjectURL(url)
    },
  })
}
