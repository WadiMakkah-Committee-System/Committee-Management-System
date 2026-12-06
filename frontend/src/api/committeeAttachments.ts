import { apiClient } from '@/lib/apiClient'
import { fileNameFromDisposition } from '@/lib/utils'
import type {
  CommitteeAttachmentsCommittee,
  CommitteeAttachmentsDecision,
  CommitteeAttachmentsMeeting,
  CommitteeAttachmentsMeetingBundle,
  CommitteeAttachmentsTask,
} from '@/types'

/**
 * تصنيف "مرفقات اللجنة" بصفحة الوثائق (2026-11-01). كل دالة مستوى واحد،
 * تُستدعى فقط لما المستخدم يفتح ذاك المستوى (لا جلب مسبق لأي مستوى تالٍ).
 */

/** المستوى الأول: لجاني (الاسم + منتهية/جارية فقط). */
export async function fetchAttachmentCommittees(): Promise<CommitteeAttachmentsCommittee[]> {
  const { data } = await apiClient.get<CommitteeAttachmentsCommittee[]>('/documents/committee-attachments/committees')
  return data
}

/** بعد اختيار "مرفقات الاجتماعات": أسماء اجتماعات اللجنة فقط. */
export async function fetchAttachmentCommitteeMeetings(committeeId: string): Promise<CommitteeAttachmentsMeeting[]> {
  const { data } = await apiClient.get<CommitteeAttachmentsMeeting[]>(
    `/documents/committee-attachments/committees/${committeeId}/meetings`,
  )
  return data
}

/** بعد اختيار "مرفقات المهام": أسماء مهام اللجنة فقط. */
export async function fetchAttachmentCommitteeTasks(committeeId: string): Promise<CommitteeAttachmentsTask[]> {
  const { data } = await apiClient.get<CommitteeAttachmentsTask[]>(
    `/documents/committee-attachments/committees/${committeeId}/tasks`,
  )
  return data
}

/**
 * مهام الجهات (وحدة الحوكمة) المرتبطة بهذه اللجنة — تُدمَج بالواجهة مع
 * fetchAttachmentCommitteeTasks أعلاه بقائمة واحدة (طلب لجين 2026-12:
 * "مع بعض مو قسم جديد"). شكل الحقول مطابق لـCommitteeAttachmentsTask
 * تمامًا (task_id/title/status/created_at) فنعيد استخدام نفس النوع.
 * فارغة بصمت (لا خطأ بالواجهة) إذا كانت وحدة الحوكمة معطّلة (404) أو
 * هذه اللجنة ليست جهة حوكمة أصلًا — في الحالتين لا داعي لإزعاج المستخدم
 * بحالة خطأ لمجرد عدم وجود مهام جهات لهذي اللجنة.
 */
export async function fetchAttachmentCommitteeGovTasks(committeeId: string): Promise<CommitteeAttachmentsTask[]> {
  try {
    const { data } = await apiClient.get<CommitteeAttachmentsTask[]>(
      `/governance/tasks/by-committee/${committeeId}`,
    )
    return data
  } catch {
    return []
  }
}

/** بعد اختيار "مرفقات القرارات": أسماء قرارات اللجنة فقط. */
export async function fetchAttachmentCommitteeDecisions(committeeId: string): Promise<CommitteeAttachmentsDecision[]> {
  const { data } = await apiClient.get<CommitteeAttachmentsDecision[]>(
    `/documents/committee-attachments/committees/${committeeId}/decisions`,
  )
  return data
}

/** بعد اختيار اجتماع: مرفقاته + حالة محضره. */
export async function fetchAttachmentMeetingBundle(meetingId: string): Promise<CommitteeAttachmentsMeetingBundle> {
  const { data } = await apiClient.get<CommitteeAttachmentsMeetingBundle>(
    `/documents/committee-attachments/meetings/${meetingId}`,
  )
  return data
}

/** المحضر PDF — يُولَّد بالباك-إند لحظة الطلب فقط (عند الضغط على تحميل/فتح). */
export async function fetchMinutesPdfBlob(meetingId: string): Promise<{ blob: Blob; fileName: string }> {
  const response = await apiClient.get(`/meetings/${meetingId}/minutes/pdf`, {
    responseType: 'blob',
  })
  const disposition = String(response.headers['content-disposition'] ?? '')
  return {
    blob: response.data as Blob,
    fileName: fileNameFromDisposition(disposition, 'minutes.pdf'),
  }
}
