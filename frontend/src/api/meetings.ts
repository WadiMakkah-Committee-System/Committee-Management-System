import { API_BASE_URL, apiClient } from '@/lib/apiClient'
import { fileNameFromDisposition } from '@/lib/utils'
import type {
  Meeting,
  MeetingAgendaItem,
  MeetingAgendaItemCreatePayload,
  MeetingAgendaItemUpdatePayload,
  MeetingAttachment,
  MeetingAttachmentKind,
  MeetingCreatePayload,
  TeamsCallTokenResponse,
  TeamsKnownGuest,
  MeetingAttendanceRow,
  MeetingInsights,
  TeamsJoinResponse,
  TeamsRecording,
  MeetingListItem,
  MeetingUpdatePayload,
} from '@/types'

/**
 * وحدة "إدارة الاجتماعات" — تقابل app/api/v1/meetings.py بالباك-إند.
 * التفويض هيكلي (دور اللجنة/النظام)، وليس صلاحية عامة ثابتة — راجعي
 * hooks/useMeetings.ts وMeetingsPage.tsx لتفصيل كيفية تحديد ذلك بالواجهة.
 */

export async function fetchMeetings(): Promise<MeetingListItem[]> {
  const { data } = await apiClient.get<MeetingListItem[]>('/meetings')
  return data
}

export async function fetchMeeting(meetingId: string): Promise<Meeting> {
  const { data } = await apiClient.get<Meeting>(`/meetings/${meetingId}`)
  return data
}

/**
 * اللجان التي يملك فيها المستخدم meetings.schedule عبر دور اللجنة تحديدًا
 * (رئيس/عضو) — إصلاح بلاغ لجين 2026-12 (راجعي MeetingsPage.tsx
 * chairableCommittees لتفاصيل الاستخدام الكامل).
 */
export async function fetchSchedulableCommitteeIds(): Promise<string[]> {
  const { data } = await apiClient.get<{ committee_ids: string[] }>('/meetings/schedulable-committees')
  return data.committee_ids
}

export async function createMeeting(payload: MeetingCreatePayload): Promise<Meeting> {
  const { data } = await apiClient.post<Meeting>('/meetings', payload)
  return data
}

/**
 * POST /meetings/{id}/extend — تمديد وقت نهاية الاجتماع قبله أو أثناءه
 * (طلب لاما 2026-11-01). new_end_at بصيغة ISO. يرمي 400 لوقت غير صالح
 * (ليس بعد النهاية الحالية/خارج فترة اللجنة)، 403 بلا صلاحية، 409 لو انتهى.
 */
export async function extendMeeting(meetingId: string, newEndAt: string): Promise<Meeting> {
  const { data } = await apiClient.post<Meeting>(`/meetings/${meetingId}/extend`, { new_end_at: newEndAt })
  return data
}

/**
 * POST /meetings/with-attachments (multipart) — طلب لاما 2026-11-01: إنشاء
 * الاجتماع مع العرض التقديمي ومرفقاته ومرفقات كل بند بطلب واحد، فيُرسل بريد
 * "اجتماع جديد" واحد فيه كل الملفات (بدل بريد ثم رفع منفصل).
 * agendaFiles[i] = ملفات البند i بنفس ترتيب payload.agenda_items.
 * failed_files: ملفات تعذّر رفعها بعد إنشاء الاجتماع (الاجتماع يبقى).
 */
export async function createMeetingWithAttachments(
  payload: MeetingCreatePayload,
  files: { presentation: File | null; attachments: File[]; agendaFiles: File[][] },
): Promise<{ meeting: Meeting; failed_files: string[] }> {
  const form = new FormData()
  form.append('payload', JSON.stringify(payload))
  if (files.presentation) form.append('presentation', files.presentation)
  files.attachments.forEach((f) => form.append('attachments', f))
  files.agendaFiles.forEach((list, index) =>
    list.forEach((f) => {
      form.append('agenda_files', f)
      form.append('agenda_file_indexes', String(index))
    }),
  )
  const { data } = await apiClient.post<{ meeting: Meeting; failed_files: string[] }>(
    '/meetings/with-attachments',
    form,
    { headers: { 'Content-Type': 'multipart/form-data' } },
  )
  return data
}

/**
 * POST /meetings/{id}/agenda-items/{itemId}/attachments — إرفاق ملفات ببند
 * بعد إنشاء الاجتماع؛ يرسل بريد "مرفقات جديدة للبند" للمشاركين.
 */
export async function uploadAgendaItemAttachments(
  meetingId: string,
  agendaItemId: string,
  files: File[],
): Promise<MeetingAttachment[]> {
  const form = new FormData()
  files.forEach((f) => form.append('files', f))
  const { data } = await apiClient.post<MeetingAttachment[]>(
    `/meetings/${meetingId}/agenda-items/${agendaItemId}/attachments`,
    form,
    { headers: { 'Content-Type': 'multipart/form-data' } },
  )
  return data
}

export async function updateMeeting(
  meetingId: string,
  payload: MeetingUpdatePayload,
): Promise<Meeting> {
  const { data } = await apiClient.patch<Meeting>(`/meetings/${meetingId}`, payload)
  return data
}

export async function deleteMeeting(meetingId: string): Promise<void> {
  await apiClient.delete(`/meetings/${meetingId}`)
}

/**
 * رابط الانضمام لاجتماع Microsoft Teams (GET /meetings/{id}/teams/join).
 * الباك-إند يتحقق من meetings.join وأن الاجتماع عن بعد مربوط بتيمز ولم ينتهِ
 * (409 غير ذلك، 403 بلا صلاحية). يُطلب عند الضغط على "الانضمام" فقط — لا
 * يُخزَّن بالواجهة ولا يأتي ضمن تفاصيل الاجتماع.
 */
export async function getTeamsJoinUrl(meetingId: string): Promise<TeamsJoinResponse> {
  const { data } = await apiClient.get<TeamsJoinResponse>(`/meetings/${meetingId}/teams/join`)
  return data
}

/**
 * تجربة الانضمام المدمج (Azure Communication Services): توكن قصير العمر + رابط
 * اجتماع Teams + اسم العرض — نفس فحوص getTeamsJoinUrl بالباك-إند (meetings.join،
 * مربوط بتيمز، لم ينتهِ). 503 لو ACS غير مهيّأ بالخادم.
 * microsoft (اختياري): توكن Microsoft + معرّف الحساب بعد الدخول بحساب الشركة ⇒
 * الدخول بالهوية الحقيقية (identity='teams_user')؛ بدونه ⇒ ضيف. 403 لو رُفض.
 */
export async function getTeamsCallToken(
  meetingId: string,
  microsoft?: { token: string; objectId: string } | null,
): Promise<TeamsCallTokenResponse> {
  const { data } = await apiClient.post<TeamsCallTokenResponse>(
    `/meetings/${meetingId}/teams/call-token`,
    microsoft ? { microsoft_token: microsoft.token, microsoft_object_id: microsoft.objectId } : undefined,
  )
  return data
}

/**
 * ضيوف الاجتماع اللي دخلوا من المنصة (أعضاء مصرّح لهم) — جهاز الموظف الداخل
 * بحساب Microsoft يقبلهم من قاعة الانتظار تلقائيًا (meetings.join).
 */
export async function getTeamsKnownGuests(meetingId: string): Promise<TeamsKnownGuest[]> {
  const { data } = await apiClient.get<TeamsKnownGuest[]>(`/meetings/${meetingId}/teams/known-guests`)
  return data
}

/**
 * تسجيلات Teams للاجتماع (meetings.record_audio) — قائمة فارغة لو لم يُسجَّل
 * الاجتماع، أو انتهت مدة احتفاظ تيمز بالتسجيل.
 */
export async function listTeamsRecordings(meetingId: string): Promise<TeamsRecording[]> {
  const { data } = await apiClient.get<TeamsRecording[]>(`/meetings/${meetingId}/teams/recordings`)
  return data
}

/**
 * محتوى تسجيل Teams كـBlob — عبر axios (Authorization header) لا رابط مباشر،
 * نفس نمط fetchMeetingRecordingBlob. الباك-إند يبث الملف من تيمز بلا تخزينه.
 */
export async function fetchTeamsRecordingBlob(
  meetingId: string,
  recordingId: string,
): Promise<{ blob: Blob; fileName: string }> {
  const response = await apiClient.get(
    `/meetings/${meetingId}/teams/recordings/${encodeURIComponent(recordingId)}/content`,
    { responseType: 'blob' },
  )
  const disposition = String(response.headers['content-disposition'] ?? '')
  const match = /filename="?([^"]+)"?/.exec(disposition)
  return { blob: response.data as Blob, fileName: match?.[1] ?? 'meeting-recording.mp4' }
}

export async function addAgendaItem(
  meetingId: string,
  payload: MeetingAgendaItemCreatePayload,
): Promise<MeetingAgendaItem> {
  const { data } = await apiClient.post<MeetingAgendaItem>(
    `/meetings/${meetingId}/agenda-items`,
    payload,
  )
  return data
}

export async function updateAgendaItem(
  agendaItemId: string,
  payload: MeetingAgendaItemUpdatePayload,
): Promise<MeetingAgendaItem> {
  const { data } = await apiClient.patch<MeetingAgendaItem>(
    `/meetings/agenda-items/${agendaItemId}`,
    payload,
  )
  return data
}

export async function deleteAgendaItem(agendaItemId: string): Promise<void> {
  await apiClient.delete(`/meetings/agenda-items/${agendaItemId}`)
}

// ============================== الحضور التلقائي (migration 0043) ==============================

/** بداية جلسة حضور لحظة دخول العضو الفعلي للاجتماع (meetings.join). */
export async function startAttendance(meetingId: string): Promise<{ attendance_id: string }> {
  const { data } = await apiClient.post<{ attendance_id: string }>(`/meetings/${meetingId}/attendance`)
  return data
}

/** نبضة "لسا داخل" — active=false ⇒ الجلسة مقفلة، ابدأ جلسة جديدة. */
export async function attendanceHeartbeat(meetingId: string, attendanceId: string): Promise<{ active: boolean }> {
  const { data } = await apiClient.post<{ active: boolean }>(`/meetings/${meetingId}/attendance/${attendanceId}/heartbeat`)
  return data
}

/**
 * خروج العضو — بـfetch keepalive (مو axios) عشان يوصل حتى لو الصفحة تنقفل
 * (pagehide). التوكن يُمرَّر صريحًا لأن الطلب خارج apiClient.
 */
export function leaveAttendance(meetingId: string, attendanceId: string, accessToken: string | null): void {
  if (!accessToken) return
  void fetch(`${API_BASE_URL}/meetings/${meetingId}/attendance/${attendanceId}/leave`, {
    method: 'POST',
    keepalive: true,
    headers: { Authorization: `Bearer ${accessToken}` },
  }).catch(() => {})
}

/** جدول الحضور المجمّع (meetings.view). */
export async function fetchMeetingAttendance(meetingId: string): Promise<MeetingAttendanceRow[]> {
  const { data } = await apiClient.get<MeetingAttendanceRow[]>(`/meetings/${meetingId}/attendance`)
  return data
}

// ============================== الترجمة النصية + وش فاتني + الإحصائيات (migration 0044) ==============================

/** حفظ دفعة جمل مكتملة من الترجمة النصية (جهاز رئيس اللجنة). */
export async function saveTranscriptSegments(
  meetingId: string,
  segments: {
    client_key: string
    speaker_raw_id: string | null
    speaker_name: string
    text: string
    spoken_at: string
    language: string | null
    agenda_item_id: string | null
  }[],
  /** Agora (قرار لاما 2026-11-04): true = كلامي أنا فقط — الخادم يحدد المتحدث = أنا. */
  ownSpeech = false,
): Promise<{ saved: number }> {
  const { data } = await apiClient.post<{ saved: number }>(`/meetings/${meetingId}/transcript/segments`, {
    segments,
    own_speech: ownSpeech,
  })
  return data
}

// ============================== Agora + التسجيل على دفعات (قرار لاما 2026-11-04) ==============================

/** توكن غرفة Agora — account = user_id بالمنصة (الخادم يحدده، مو المتصفح). */
export interface AgoraJoinInfo {
  app_id: string
  channel: string
  token: string
  account: string
  expires_at: number
}

export async function joinAgora(meetingId: string): Promise<AgoraJoinInfo> {
  const { data } = await apiClient.post<AgoraJoinInfo>(`/meetings/${meetingId}/agora/join`)
  return data
}

/** حالة التسجيل (مؤشر "جاري التسجيل" عند كل الحضور). */
export interface RecordingState {
  active: boolean
  session_id: string | null
  started_by: string | null
  started_by_name: string | null
  started_at: string | null
}

export async function fetchRecordingState(meetingId: string): Promise<RecordingState> {
  const { data } = await apiClient.get<RecordingState>(`/meetings/${meetingId}/recording-sessions/state`)
  return data
}

export async function startRecordingSession(meetingId: string, mimeType: string): Promise<RecordingState> {
  const { data } = await apiClient.post<RecordingState>(`/meetings/${meetingId}/recording-sessions`, {
    mime_type: mimeType,
  })
  return data
}

/** رفع قطعة رقم seq (بايتات الصوت كما هي). */
export async function uploadRecordingChunk(
  meetingId: string,
  sessionId: string,
  seq: number,
  chunk: Blob,
): Promise<{ last_seq: number }> {
  const { data } = await apiClient.put<{ last_seq: number }>(
    `/meetings/${meetingId}/recording-sessions/${sessionId}/chunks/${seq}`,
    chunk,
    { headers: { 'Content-Type': 'application/octet-stream' }, timeout: 60_000 },
  )
  return data
}

export async function stopRecordingSession(
  meetingId: string,
  sessionId: string,
): Promise<{ status: string; recording_id: string | null; error_message: string | null }> {
  const { data } = await apiClient.post<{ status: string; recording_id: string | null; error_message: string | null }>(
    `/meetings/${meetingId}/recording-sessions/${sessionId}/stop`,
    undefined,
    { timeout: 120_000 },
  )
  return data
}

/** "وش فاتني؟" — ملخص آخر دقائق (summary=null ⇒ ما فيه ترجمة نصية بهالفترة). */
export async function fetchCatchUp(meetingId: string, minutes: number): Promise<{ summary: string | null; segments: number }> {
  const { data } = await apiClient.post<{ summary: string | null; segments: number }>(`/meetings/${meetingId}/catch-up`, {
    minutes,
  })
  return data
}

/** إحصائيات الاجتماع (meetings.view). */
export async function fetchMeetingInsights(meetingId: string): Promise<MeetingInsights> {
  const { data } = await apiClient.get<MeetingInsights>(`/meetings/${meetingId}/insights`)
  return data
}

/** GET /meetings/{id}/attachments/permissions — هل يقدر المستخدم يضيف/يحذف مرفقات الاجتماع. */
export async function fetchMeetingAttachmentPermissions(
  meetingId: string,
): Promise<{ can_add: boolean; can_delete: boolean }> {
  const { data } = await apiClient.get<{ can_add: boolean; can_delete: boolean }>(
    `/meetings/${meetingId}/attachments/permissions`,
  )
  return data
}

/**
 * مرفقات الاجتماع — أول استخدام فعلي لـdocument_links بالباك-إند (راجعي
 * رأس db/migrations/0021). الرفع multipart/form-data (وليس JSON)، بنفس
 * منطق POST /documents. التحميل عبر fetchMeetingAttachmentBlob (وليس
 * <a href> مباشرة) لأن التنزيل يتطلب Authorization Bearer بالـheader —
 * راجعي useMeetings.ts. التحميل يمر عبر مسار مخصص بوحدة الاجتماعات
 * GET /meetings/{meetingId}/attachments/{documentId}/download (وليس
 * GET /documents/{documentId}/download العام) لأن ذلك المسار محمي
 * بصلاحية Role نظامية ثابتة (documents.download) لا يملكها عضو اللجنة
 * العادي غالبًا، بينما هنا يكفي meetings.attachments.view.
 */
export async function fetchMeetingAttachments(
  meetingId: string,
  kind?: MeetingAttachmentKind,
): Promise<MeetingAttachment[]> {
  const { data } = await apiClient.get<MeetingAttachment[]>(`/meetings/${meetingId}/attachments`, {
    params: kind ? { kind } : undefined,
  })
  return data
}

export async function uploadMeetingAttachment(
  meetingId: string,
  file: File,
  kind: MeetingAttachmentKind,
  title?: string,
): Promise<MeetingAttachment> {
  const form = new FormData()
  form.append('file', file)
  form.append('kind', kind)
  if (title) form.append('title', title)
  const { data } = await apiClient.post<MeetingAttachment>(
    `/meetings/${meetingId}/attachments`,
    form,
    { headers: { 'Content-Type': 'multipart/form-data' } },
  )
  return data
}

export async function deleteMeetingAttachment(
  meetingId: string,
  documentId: string,
): Promise<void> {
  await apiClient.delete(`/meetings/${meetingId}/attachments/${documentId}`)
}

/**
 * GET /meetings/{id}/attachments/{documentId}/preview — نسخة العرض من المرفق
 * ("عرض للحضور" 2026-11-30): PDF أو صورة كما هي، وWord/PowerPoint بعد تحويلها
 * لـPDF بالخادم (أول مرة قد تاخذ ثواني). نفس صلاحية التحميل.
 * الأخطاء (415 نوع غير مدعوم، 503 التحويل غير متاح، 422 الملف ما تحوّل) ترجع
 * JSON داخل Blob — نحوّلها لـJSON عشان extractErrorMessage يعرض رسالة الخادم.
 */
export async function fetchMeetingAttachmentPreview(meetingId: string, documentId: string): Promise<Blob> {
  try {
    const response = await apiClient.get(`/meetings/${meetingId}/attachments/${documentId}/preview`, {
      responseType: 'blob',
    })
    return response.data as Blob
  } catch (err) {
    const response = (err as { response?: { data?: unknown } }).response
    if (response?.data instanceof Blob) {
      try {
        response.data = JSON.parse(await response.data.text())
      } catch {
        /* مو JSON — تبقى الرسالة العامة */
      }
    }
    throw err
  }
}

export async function fetchMeetingAttachmentBlob(
  meetingId: string,
  documentId: string,
): Promise<{ blob: Blob; fileName: string }> {
  const response = await apiClient.get(
    `/meetings/${meetingId}/attachments/${documentId}/download`,
    { responseType: 'blob' },
  )
  const disposition = String(response.headers['content-disposition'] ?? '')
  return { blob: response.data as Blob, fileName: fileNameFromDisposition(disposition, 'attachment') }
}
