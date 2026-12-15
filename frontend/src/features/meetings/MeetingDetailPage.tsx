import { useEffect, useRef, useState } from 'react'
import { useLocation, useNavigate, useParams } from 'react-router-dom'
import { MeetingAttendanceCard } from './MeetingAttendanceCard'
import { MeetingInsightsCard } from './MeetingInsightsCard'
import { motion } from 'framer-motion'
import {
  ArrowLeftRight,
  ArrowRight,
  CalendarClock,
  ClipboardList,
  Clock,
  Download,
  FileAudio,
  FileText,
  Gavel,
  Link2,
  ListChecks,
  Mail,
  MapPin,
  Mic,
  Paperclip,
  Pause,
  Pencil,
  Play,
  Plus,
  Presentation,
  Radio,
  Sparkles,
  Trash2,
  Upload,
  Users as UsersIcon,
  Video,
  X,
} from 'lucide-react'
import {
  useAddAgendaItem,
  useAddManualExtractedItem,
  useAssignExtractedItemAsDecision,
  useAssignExtractedItemAsTask,
  useDeleteAgendaItem,
  useDeleteExtractedItem,
  useDeleteMeeting,
  useDeleteMeetingAttachment,
  useDownloadMeetingAttachment,
  useDownloadMeetingRecording,
  usePlayMeetingRecording,
  useExtractMeetingItems,
  useGenerateMeetingDraft,
  useOpenMeetingAttachment,
  useMeetingAttachments,
  useMeetingDetail,
  useMeetingDraft,
  useMeetingExtractedItems,
  useMeetingRecording,
  useTeamsRecordings,
  usePlayTeamsRecording,
  useDownloadTeamsRecording,
  useUpdateAgendaItem,
  useExtendMeeting,
  useUploadAgendaItemAttachments,
  useUpdateMeeting,
  useUploadMeetingAttachment,
} from '@/hooks/useMeetings'
import { useCommitteeDetail } from '@/hooks/useCommittees'
import { useMeetingDecisions } from '@/hooks/useDecisions'
import { useAuthStore } from '@/store/authStore'
import { Card } from '@/components/ui/Card'
import { Button } from '@/components/ui/Button'
import { Input } from '@/components/ui/Input'
import { ErrorState } from '@/components/ui/ErrorState'
import { Skeleton, TableSkeleton } from '@/components/ui/Skeleton'
import { Spinner } from '@/components/ui/Spinner'
import { Avatar } from '@/components/ui/Avatar'
import { ConfirmDialog } from '@/components/ui/ConfirmDialog'
import { ActionMenu } from '@/components/ui/ActionMenu'
import { MeetingStatusBadge, DecisionStatusBadge } from '@/components/ui/StatusBadge'
import { useToast } from '@/components/ui/Toast'
import { useFilePreview } from '@/hooks/useFilePreview'
import { fetchMeetingAttachmentBlob } from '@/api/meetings'
import { MeetingFormModal, type MeetingFormSubmitValues } from './MeetingFormModal'
import { ExtendMeetingModal } from './ExtendMeetingModal'
import { AssignExtractedItemModal } from './AssignExtractedItemModal'
import { MeetingRoom } from './MeetingRoom'
import { cn, extractErrorMessage, formatDateTime, formatFileSize, scopeFor } from '@/lib/utils'
import { copyMeetingInvite } from '@/lib/meetingInvite'
import type { AssignAsDecisionPayload, AssignAsTaskPayload } from '@/api/meetingExtractedItems'
import type { MeetingAttachment, MeetingAttachmentKind, MeetingExtractedItem } from '@/types'

/**
 * تفاصيل اجتماع واحد + إدارة جدول أعماله ومرفقاته. إجراءات التعديل/الحذف/
 * إدارة الأجندة والمرفقات تظهر فقط لرئيس اللجنة المرتبط بالاجتماع (أو
 * سوبر أدمن) — نفس القيد الهيكلي المفروض بالباك-إند
 * (meeting_service._require_access مقابل meetings.update/attachments.*)،
 * وليس صلاحية عامة من الكتالوج (راجعي MeetingsPage.tsx لتفصيل السبب).
 *
 * تحديث 2026-09-01 (قرار موثّق مع لاما): قسم "المرفقات" الجديد (بقسمَين:
 * العرض التقديمي، ومرفقات الاجتماع) — أول استخدام فعلي لـdocument_links
 * بالواجهة (راجعي رأس db/migrations/0021 بالباك-إند). كذلك id="agenda-section"/
 * id="attachments-section" + تمرير تلقائي (Scroll) عند فتح الصفحة بـ
 * #agenda أو #attachments بالرابط — تدعم أيقونات الوصول السريع بـ
 * MeetingsPage.tsx.
 */
/** سطر مرفق واحد — قسم فرعي واحد (عرض تقديمي/مرفقات عامة) بصفحة التفاصيل. مرفوعة لمستوى الملف (وليست معرَّفة داخل MeetingDetailPage) لتفادي إعادة تعريفها بكل Render. */
function AttachmentRow({
  attachment,
  canManage,
  onOpen,
  onDownload,
  onDeleteRequest,
}: {
  attachment: MeetingAttachment
  canManage: boolean
  /** الضغط على الملف: PDF والصور تنفتح بالعارض داخل المنصة (2026-12-13)، وغيرها على الفتح السابق. */
  onOpen: () => void
  onDownload: () => void
  onDeleteRequest: () => void
}) {
  return (
    <li className="flex items-center justify-between gap-3 border-b border-border-default px-3 py-2 last:border-0">
      <button
        type="button"
        onClick={onOpen}
        className="flex min-w-0 flex-1 items-center gap-2 text-start"
        title="فتح المرفق"
      >
        <FileText size={14} className="shrink-0 text-text-muted" />
        <div className="min-w-0">
          <p className="truncate text-sm text-text-primary hover:underline">{attachment.file_name}</p>
          <p className="text-[11px] text-text-muted">
            {formatFileSize(attachment.file_size_bytes)} · {attachment.uploaded_by.first_name}{' '}
            {attachment.uploaded_by.last_name}
          </p>
        </div>
      </button>
      <div className="flex shrink-0 items-center gap-1">
        <button
          onClick={onDownload}
          className="rounded-sm p-1.5 text-text-muted transition-colors hover:bg-bg-elevated hover:text-text-primary"
          aria-label="تحميل المرفق"
          title="تحميل"
        >
          <Download size={14} />
        </button>
        {canManage && (
          <button
            onClick={onDeleteRequest}
            className="rounded-sm p-1.5 text-text-muted transition-colors hover:bg-danger-bg hover:text-danger"
            aria-label="حذف المرفق"
            title="حذف"
          >
            <Trash2 size={14} />
          </button>
        )}
      </div>
    </li>
  )
}

export function MeetingDetailPage() {
  const { meetingId } = useParams<{ meetingId: string }>()
  const navigate = useNavigate()
  const location = useLocation()
  const user = useAuthStore((s) => s.user)
  const { showToast } = useToast()

  const { data: meeting, isLoading, isError, refetch } = useMeetingDetail(meetingId)
  const { data: committee } = useCommitteeDetail(meeting?.committee_id)

  // نسخ دعوة الاجتماع (طلب لاما 2026-11-10) — راجعي lib/meetingInvite.ts.
  // بعد الإنشاء مباشرة (MeetingsPage يمرّر state.justCreated) يظهر شريط نجاح فيه الزر.
  const [showCreatedInvite, setShowCreatedInvite] = useState(
    () => (location.state as { justCreated?: boolean } | null)?.justCreated === true,
  )
  function copyInvite() {
    if (!meeting) return
    copyMeetingInvite(meeting, committee?.name)
      .then(() => showToast('تم نسخ دعوة الاجتماع', 'success'))
      .catch((err) => showToast(extractErrorMessage(err) || 'تعذّر نسخ الدعوة', 'error'))
  }
  const { data: attachments, isLoading: attachmentsLoading } = useMeetingAttachments(meetingId)
  // بلاغ لاما 2026-09-13: قرارات أُنشئت من داخل غرفة الاجتماع (DecisionsPanel)
  // كانت لا تظهر أبدًا بصفحة تفاصيل الاجتماع بعد انتهائه — القسم أدناه يعرضها.
  const { data: meetingDecisions, isLoading: decisionsLoading } = useMeetingDecisions(meetingId)

  const updateMeetingMutation = useUpdateMeeting()
  // تمديد الاجتماع قبله أو أثناءه (طلب لاما 2026-11-01).
  const extendMeetingMutation = useExtendMeeting()
  const [extendOpen, setExtendOpen] = useState(false)
  const [extendError, setExtendError] = useState<string | null>(null)
  const deleteMeetingMutation = useDeleteMeeting()
  const addAgendaItemMutation = useAddAgendaItem()
  const updateAgendaItemMutation = useUpdateAgendaItem()
  const deleteAgendaItemMutation = useDeleteAgendaItem()
  const uploadAttachmentMutation = useUploadMeetingAttachment()
  const deleteAttachmentMutation = useDeleteMeetingAttachment()
  const downloadAttachmentMutation = useDownloadMeetingAttachment()
  // إرفاق ملفات ببند بعد الإنشاء — يرسل الباك إند بريد "مرفقات جديدة للبند".
  const uploadAgendaFilesMutation = useUploadAgendaItemAttachments()
  const [uploadingItemId, setUploadingItemId] = useState<string | null>(null)
  const openAttachmentMutation = useOpenMeetingAttachment()
  const filePreview = useFilePreview()

  // "عرض" (2026-12-13): PDF والصور تنفتح داخل المنصة (يشتغل على الجوال)، وبقية الأنواع تبقى على الفتح السابق.
  function previewAttachment(a: MeetingAttachment) {
    if (!meetingId) return
    filePreview.openPreview({
      fileName: a.file_name,
      mimeType: a.mime_type,
      fileKey: a.document_id,
      fetchBlob: () => fetchMeetingAttachmentBlob(meetingId, a.document_id).then((r) => r.blob),
      onDownload: () => downloadAttachmentMutation.mutate({ meetingId, documentId: a.document_id }),
    })
  }
  function openAttachment(a: MeetingAttachment) {
    if (filePreview.canPreview(a.file_name, a.mime_type)) previewAttachment(a)
    else openAttachmentMutation.mutate({ meetingId: meetingId!, documentId: a.document_id })
  }

  const [draftTab, setDraftTab] = useState<'transcript' | 'summary'>('transcript')
  const [editOpen, setEditOpen] = useState(false)
  const [editError, setEditError] = useState<string | null>(null)
  const [deleteOpen, setDeleteOpen] = useState(false)
  const [deleteError, setDeleteError] = useState<string | null>(null)

  const [newItemTitle, setNewItemTitle] = useState('')
  const [addItemError, setAddItemError] = useState<string | null>(null)
  const [editingItemId, setEditingItemId] = useState<string | null>(null)
  const [editingItemTitle, setEditingItemTitle] = useState('')
  const [deletingItemId, setDeletingItemId] = useState<string | null>(null)

  const [deletingAttachmentId, setDeletingAttachmentId] = useState<string | null>(null)
  const [attachmentError, setAttachmentError] = useState<string | null>(null)
  const presentationInputRef = useRef<HTMLInputElement>(null)
  const attachmentInputRef = useRef<HTMLInputElement>(null)

  /**
   * تصحيح 2026-09-02 — نفس إصلاح MeetingsPage.tsx.chairableCommittees:
   * لا تجاوز ثابت لسوبر أدمن — الفحص عبر meetings.update/meetings.delete
   * الفعليتين (يكفي امتلاك إحداهما بنطاق 'all' لعرض إجراءات الإدارة هنا؛
   * الفحص الدقيق لكل إجراء على حدة يبقى مسؤولية الباك-إند كالمعتاد).
   */
  const canManage =
    scopeFor(user, 'meetings.update', 'meetings.delete', 'meetings.extend') === 'all' ||
    (committee && committee.chair_user_id === user?.user_id)
  /** تمديد الاجتماع صار له كود مستقل (meetings.extend — migration 0050). */
  const canExtend =
    scopeFor(user, 'meetings.extend') === 'all' || (!!committee && committee.chair_user_id === user?.user_id)

  const canDeleteMeeting = !!meeting && new Date(meeting.scheduled_at).getTime() > Date.now()

  const [roomOpen, setRoomOpen] = useState(false)

  // "الوقت الحالي" التفاعلي — يُحدَّث كل 15 ثانية لتقييم isMeetingLive أدناه
  // بدون الحاجة لإعادة تحميل الصفحة (Date.now() وحده لا يُعيد Render تلقائيًا).
  const [nowTick, setNowTick] = useState(() => Date.now())
  useEffect(() => {
    const interval = window.setInterval(() => setNowTick(Date.now()), 15_000)
    return () => window.clearInterval(interval)
  }, [])

  // زر "دخول الاجتماع" النابض يظهر فقط: اجتماع عن بُعد (mode='remote') +
  // وصل موعده فعليًا (scheduled_at <= الآن) + لم يُغلَق بعد (status !== 'finished').
  // نعتمد الوقت المجدوَل وليس started_at لأن started_at لا يُضبط إلا بعد أول
  // /join فعلي (الباك-إند، migration 0022) — لو اعتمدنا عليه لن يظهر الزر
  // لأول شخص يحاول الدخول أصلًا (معضلة الدجاجة والبيضة). راجعي رأس
  // meeting_service.py لقرار عدم ربط status تلقائيًا بهذا الحدث.
  const isMeetingLive =
    !!meeting &&
    meeting.mode === 'remote' &&
    meeting.status !== 'finished' &&
    new Date(meeting.scheduled_at).getTime() <= nowTick &&
    (!meeting.scheduled_end_at || new Date(meeting.scheduled_end_at).getTime() > nowTick)

  // تعديل لاما 2026-09-06 ("طيب المسودة بعد الاجتماع وين بتظهر؟"): قسم
  // "التسجيل والمسودة" أسفل هذه الصفحة (recording-section) هو المكان
  // الوحيد المضمون بقاؤه — غرفة الاجتماع (MeetingRoom.tsx) تُغلَق تلقائيًا
  // خلال ثوانٍ من انتهاء الاجتماع، فلا يصح ربط ظهور المسودة بها. التوليد
  // التلقائي نفسه انتقل لهذه الصفحة بنفس السبب (راجعي autoGenerateDraftTriggeredRef أدناه).
  const meetingEnded = !!meeting && (meeting.status === 'finished' || meeting.status === 'recorded')
  // استثناء مقصود من FR-MIN-001 (قرار لاما 2026-11-09): المحضر وأقسامه
  // (زر "محضر الاجتماع"، التسجيل والمسودة، البنود المستخرجة) تظهر فور إنشاء
  // الاجتماع بدل انتظار انتهائه — يطابق MINUTES_AVAILABLE_STATUSES بالباك-إند
  // (meeting_minutes_service.py). meetingEnded يبقى للتوليد التلقائي للمسودة
  // فقط، لأن المسودة تحتاج تسجيلًا/تفريغًا لا يوجد إلا بعد الانتهاء.
  const minutesAvailable = !!meeting
  // إصلاح أداء 2026-09-15 (تحليل.pdf — Frontend Finding #2، المرحلة
  // الرابعة): كان الاستعلامان يُطلَقان بلا شرط عند فتح الصفحة (enabled
  // فقط بشرط !!meetingId) بينما قسم "التسجيل والمسودة" نفسه (أدناه) لا
  // يُعرَض إطلاقًا إلا لو meetingEnded — يعني كل فتحة لاجتماع لم ينتهِ بعد
  // (الحالة الأكثر شيوعًا: اجتماعات قادمة/جارية) كانت تُطلق طلبين HTTP
  // زائدين مضمونين بلا فائدة (لا نتيجة تُعرَض لهما إطلاقًا). نفس نمط
  // الحراسة المستخدَم أصلًا بـextractedItemsQuery أدناه (meetingEnded ?
  // meetingId : undefined) — بمجرد meetingEnded=true يُفعَّل الاستعلامان
  // تلقائيًا (React Query تعيد التفعيل فور تغيّر enabled)، فلا أثر على أي
  // سلوك حالي: كل استخدامات recordingQuery/draftQuery بالملف (تأثير
  // التوليد التلقائي + قسم العرض + شرط "البنود المستخرجة" أسفل الصفحة)
  // أصلًا محروسة بـmeetingEnded بشكل مباشر أو غير مباشر.
  // تكامل Microsoft Teams (2026-11-02): الاجتماع المربوط بتيمز يُسجَّل ويُفرَّغ
  // داخل تيمز — فلا تسجيل صوتي مرفوع له (لا داعي لطلبه)، وتسجيلاته تُجلب من
  // تيمز (teamsRecordingsQuery)، ومسودته تُولَّد من التفريغ بلا شرط تسجيل.
  const isTeamsMeeting = !!meeting?.has_teams_meeting
  const recordingQuery = useMeetingRecording(minutesAvailable && !isTeamsMeeting ? meetingId : undefined)
  const teamsRecordingsQuery = useTeamsRecordings(minutesAvailable && isTeamsMeeting ? meetingId : undefined)
  const playTeamsRecordingMutation = usePlayTeamsRecording()
  const downloadTeamsRecordingMutation = useDownloadTeamsRecording()
  const draftQuery = useMeetingDraft(minutesAvailable ? meetingId : undefined)
  const generateDraftMutation = useGenerateMeetingDraft()
  const downloadRecordingMutation = useDownloadMeetingRecording()
  const playRecordingMutation = usePlayMeetingRecording()
  // تشغيل التسجيل بالصفحة (طلب لاما 2026-09-13: "زر تشغيل بدل تنزيل") —
  // الرابط يُبنى مرة واحدة فقط لأول ضغطة تشغيل (لا إعادة جلب عند
  // pause/play اللاحقة)، ويُحرَّر (revokeObjectURL) عند تفكيك الصفحة
  // لتفادي تسريب الذاكرة.
  const [recordingAudioUrl, setRecordingAudioUrl] = useState<string | null>(null)
  useEffect(() => {
    return () => {
      if (recordingAudioUrl) URL.revokeObjectURL(recordingAudioUrl)
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [])

  // تشغيل تسجيل Teams بالصفحة: تسجيل واحد فقط يعمل بأي وقت. المرجع (ref)
  // يضمن تحرير آخر blob URL فعليًا عند تفكيك الصفحة (لا القيمة الأولى null).
  const [teamsVideo, setTeamsVideo] = useState<{ recordingId: string; url: string } | null>(null)
  const teamsVideoUrlRef = useRef<string | null>(null)
  useEffect(() => {
    return () => {
      if (teamsVideoUrlRef.current) URL.revokeObjectURL(teamsVideoUrlRef.current)
    }
  }, [])

  function closeTeamsVideo() {
    if (teamsVideoUrlRef.current) URL.revokeObjectURL(teamsVideoUrlRef.current)
    teamsVideoUrlRef.current = null
    setTeamsVideo(null)
  }

  async function handleTogglePlayTeamsRecording(recordingId: string) {
    if (!meetingId) return
    const wasPlayingThis = teamsVideo?.recordingId === recordingId
    closeTeamsVideo()
    if (wasPlayingThis) return
    try {
      const url = await playTeamsRecordingMutation.mutateAsync({ meetingId, recordingId })
      teamsVideoUrlRef.current = url
      setTeamsVideo({ recordingId, url })
    } catch (err) {
      showToast(extractErrorMessage(err), 'error')
    }
  }

  async function handleDownloadTeamsRecording(recordingId: string) {
    if (!meetingId) return
    try {
      await downloadTeamsRecordingMutation.mutateAsync({ meetingId, recordingId })
    } catch (err) {
      showToast(extractErrorMessage(err), 'error')
    }
  }

  async function handleTogglePlayRecording() {
    if (!meetingId) return
    if (recordingAudioUrl) {
      URL.revokeObjectURL(recordingAudioUrl)
      setRecordingAudioUrl(null)
      return
    }
    try {
      const url = await playRecordingMutation.mutateAsync(meetingId)
      setRecordingAudioUrl(url)
    } catch (err) {
      showToast(extractErrorMessage(err), 'error')
    }
  }

  const recordingForbidden =
    (recordingQuery.error as { response?: { status?: number } } | undefined)?.response?.status === 403
  const teamsRecordingsForbidden =
    (teamsRecordingsQuery.error as { response?: { status?: number } } | undefined)?.response?.status === 403

  // "إذا انتهى الاجتماع التسجيل يتحول تلقائيًا إلى مسودة" — بلا أي ضغطة
  // يدوية، ومحروس بمرجع (لا State) لضمان محاولة واحدة تلقائية فقط. الزر
  // اليدوي بالقسم أدناه يبقى متاحًا لإعادة المحاولة لو فشل التوليد التلقائي.
  const autoGenerateDraftTriggeredRef = useRef(false)
  useEffect(() => {
    if (!meetingEnded || !meetingId) return
    if (autoGenerateDraftTriggeredRef.current) return
    if (generateDraftMutation.isPending) return
    // إصلاح 2026-09-13 (بلاغ لاما — "كل ما ادخل اجتماع يرجع يسوي المسودة
    // مرة ثانية"): قبل هذا السطر، كان الشرط يعتمد على draftQuery.data
    // فقط — لو recordingQuery.data يوصل (يتحمّل) قبل draftQuery.data
    // (سباق تحميل عادي جدًا)، draft تكون لسه undefined (مو null) لحظة
    // تنفيذ الشرط، فـ"draft && (...)" يفشل رغم وجود مسودة completed
    // فعليًا بالقاعدة — والتوليد التلقائي يُطلَق من جديد فوق مسودة
    // موجودة أصلًا. الحل: لا تقرّري شيء قبل ما تنتهي draftQuery فعليًا
    // من أول تحميل لها.
    if (draftQuery.isLoading || !draftQuery.isFetched) return
    const recording = recordingQuery.data
    const draft = draftQuery.data
    // اجتماع تيمز: لا شرط تسجيل مرفوع — المسودة من تفريغ تيمز. لو التفريغ لم
    // يجهز بعد (يحتاج دقائق بعد الاجتماع) يرجع الباك-إند 400 برسالة واضحة
    // تُعرض تحت الزر، ويبقى الزر اليدوي لإعادة المحاولة.
    if (!isTeamsMeeting && !recording) return
    if (draft && (draft.status === 'completed' || draft.status === 'processing' || draft.status === 'pending')) {
      return
    }
    autoGenerateDraftTriggeredRef.current = true
    generateDraftMutation.mutate(meetingId)
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [meetingEnded, meetingId, isTeamsMeeting, recordingQuery.data, draftQuery.data, draftQuery.isLoading, draftQuery.isFetched])

  async function handleGenerateDraft() {
    if (!meetingId) return
    try {
      await generateDraftMutation.mutateAsync(meetingId)
    } catch (err) {
      showToast(extractErrorMessage(err), 'error')
    }
  }

  // ============================== البنود المستخرجة من الاجتماع ==============================
  // FR-TASK-005 إلى FR-TASK-012 + FR-DEC-001 إلى FR-DEC-004 — راجعي رأس
  // app/services/meeting_service.py (قسم "البنود المستخرجة من الاجتماع").
  const extractedItemsQuery = useMeetingExtractedItems(minutesAvailable ? meetingId : undefined)
  // إصلاح 2026-09-16 (بلاغ لاما — منحت meetings.draft.view/ai_items.view
  // لـ"عضو اللجنة" من شاشة الأدوار والصلاحيات، وما زال القسم لا يظهر
  // له): القسم أدناه كان مشروطًا بـcanManage (رئيس اللجنة/صلاحية نظامية
  // فقط) بصرف النظر كليًا عن صلاحية Committee Role الفعلية الممنوحة —
  // نفس نمط recordingForbidden أعلاه بالضبط (الاعتماد على 403 الحقيقي
  // القادم من الباك-إند، لا تخمين حالة العضو بالفرونت-إند).
  const extractedItemsForbidden =
    (extractedItemsQuery.error as { response?: { status?: number } } | undefined)?.response
      ?.status === 403
  const extractItemsMutation = useExtractMeetingItems()
  const addManualItemMutation = useAddManualExtractedItem()
  const deleteExtractedItemMutation = useDeleteExtractedItem()
  const assignAsTaskMutation = useAssignExtractedItemAsTask()
  const assignAsDecisionMutation = useAssignExtractedItemAsDecision()

  const [manualItemText, setManualItemText] = useState('')
  const [assignModalItem, setAssignModalItem] = useState<MeetingExtractedItem | null>(null)
  const [assignModalError, setAssignModalError] = useState<string | null>(null)
  const [deletingExtractedItemId, setDeletingExtractedItemId] = useState<string | null>(null)

  const committeeAssignees = committee
    ? [
        ...(committee.chair ? [committee.chair] : []),
        ...committee.members.filter((m) => m.user_id !== committee.chair_user_id),
      ]
    : []

  async function handleExtractItems() {
    if (!meetingId) return
    try {
      await extractItemsMutation.mutateAsync(meetingId)
    } catch (err) {
      showToast(extractErrorMessage(err), 'error')
    }
  }

  function handleAddManualItem() {
    if (!meetingId || !manualItemText.trim()) return
    addManualItemMutation.mutate(
      { meetingId, text: manualItemText.trim() },
      {
        onSuccess: () => setManualItemText(''),
        onError: (err) => showToast(extractErrorMessage(err), 'error'),
      },
    )
  }

  function confirmDeleteExtractedItem() {
    if (!meetingId || !deletingExtractedItemId) return
    deleteExtractedItemMutation.mutate(
      { meetingId, itemId: deletingExtractedItemId },
      {
        onSuccess: () => setDeletingExtractedItemId(null),
        onError: (err) => {
          showToast(extractErrorMessage(err), 'error')
          setDeletingExtractedItemId(null)
        },
      },
    )
  }

  function handleSubmitAssignAsTask(payload: AssignAsTaskPayload) {
    if (!meetingId || !assignModalItem) return
    setAssignModalError(null)
    assignAsTaskMutation.mutate(
      { meetingId, itemId: assignModalItem.item_id, payload },
      {
        onSuccess: () => setAssignModalItem(null),
        onError: (err) => setAssignModalError(extractErrorMessage(err)),
      },
    )
  }

  function handleSubmitAssignAsDecision(payload: AssignAsDecisionPayload) {
    if (!meetingId || !assignModalItem) return
    setAssignModalError(null)
    assignAsDecisionMutation.mutate(
      { meetingId, itemId: assignModalItem.item_id, payload },
      {
        onSuccess: () => setAssignModalItem(null),
        onError: (err) => setAssignModalError(extractErrorMessage(err)),
      },
    )
  }

  // تمرير تلقائي لقسم الأجندة/المرفقات عند فتح الصفحة برابط يحمل
  // #agenda أو #attachments (أيقونات الوصول السريع بـMeetingsPage.tsx).
  useEffect(() => {
    if (!meeting) return
    const hash = location.hash.replace('#', '')
    if (!hash) return
    const el = document.getElementById(`${hash}-section`)
    el?.scrollIntoView({ behavior: 'smooth', block: 'start' })
  }, [meeting, location.hash])

  if (isLoading) {
    return (
      <div className="flex flex-col gap-6">
        <Skeleton className="h-8 w-56" />
        <div className="grid grid-cols-1 gap-4 sm:grid-cols-3">
          <Skeleton className="h-24" />
          <Skeleton className="h-24" />
          <Skeleton className="h-24" />
        </div>
        <div className="overflow-hidden rounded-md border border-border-default bg-bg-surface">
          <TableSkeleton />
        </div>
      </div>
    )
  }

  if (isError || !meeting) {
    return <ErrorState onRetry={() => refetch()} />
  }

  function handleUpdate(values: MeetingFormSubmitValues) {
    if (!meetingId) return
    setEditError(null)
    updateMeetingMutation.mutate(
      {
        meetingId,
        payload: {
          title: values.title,
          description: values.description,
          mode: values.mode,
          location: values.location,
          scheduled_at: values.scheduled_at,
          scheduled_end_at: values.scheduled_end_at,
        },
      },
      {
        onSuccess: () => {
          setEditOpen(false)
          showToast('تم حفظ التعديلات', 'success')
        },
        onError: (err) => setEditError(extractErrorMessage(err)),
      },
    )
  }

  function handleDelete() {
    if (!meetingId) return
    setDeleteError(null)
    deleteMeetingMutation.mutate(meetingId, {
      onSuccess: () => {
        showToast('تم حذف الاجتماع', 'success')
        navigate('/meetings')
      },
      onError: (err) => setDeleteError(extractErrorMessage(err)),
    })
  }

  function handleAddItem() {
    if (!meetingId) return
    // بلاغ لاما 2026-11-04 ("زر الإضافة ما يشتغل"): الزر كان معطّل لين يُكتب عنوان،
    // وعنوان بحرف واحد يرفضه الخادم برسالة غير واضحة — الحين الزر دايم شغّال ويوضح السبب.
    if (newItemTitle.trim().length < 2) {
      setAddItemError('اكتب عنوان البند أولًا (حرفين على الأقل)')
      return
    }
    setAddItemError(null)
    addAgendaItemMutation.mutate(
      {
        meetingId,
        payload: { title: newItemTitle.trim(), sort_order: meeting!.agenda_items.length },
      },
      {
        onSuccess: () => {
          showToast(`انضاف البند: ${newItemTitle.trim()}`, 'success')
          setNewItemTitle('')
        },
        onError: (err) => setAddItemError(extractErrorMessage(err)),
      },
    )
  }

  function startEditItem(itemId: string, currentTitle: string) {
    setEditingItemId(itemId)
    setEditingItemTitle(currentTitle)
  }

  function saveEditItem() {
    if (!editingItemId || !meetingId || !editingItemTitle.trim()) return
    updateAgendaItemMutation.mutate(
      { agendaItemId: editingItemId, meetingId, payload: { title: editingItemTitle.trim() } },
      { onSuccess: () => setEditingItemId(null) },
    )
  }

  function confirmDeleteItem() {
    if (!deletingItemId || !meetingId) return
    deleteAgendaItemMutation.mutate(
      { agendaItemId: deletingItemId, meetingId },
      { onSuccess: () => setDeletingItemId(null) },
    )
  }

  function handleUploadAttachment(files: FileList | null, kind: MeetingAttachmentKind) {
    if (!meetingId || !files || files.length === 0) return
    setAttachmentError(null)
    Array.from(files).forEach((file) => {
      uploadAttachmentMutation.mutate(
        { meetingId, file, kind },
        { onError: (err) => setAttachmentError(extractErrorMessage(err)) },
      )
    })
  }

  function confirmDeleteAttachment() {
    if (!deletingAttachmentId || !meetingId) return
    deleteAttachmentMutation.mutate(
      { meetingId, documentId: deletingAttachmentId },
      { onSuccess: () => setDeletingAttachmentId(null) },
    )
  }

  const presentationAttachments = (attachments ?? []).filter((a) => a.kind === 'presentation')
  const generalAttachments = (attachments ?? []).filter((a) => a.kind === 'attachment')
  // مرفقات بنود جدول الأعمال (2026-11-01) — من نفس استعلام المرفقات، مجمّعة بالبند.
  const agendaAttachmentsByItem = new Map<string, MeetingAttachment[]>()
  for (const a of attachments ?? []) {
    if (a.kind === 'agenda' && a.agenda_item_id) {
      agendaAttachmentsByItem.set(a.agenda_item_id, [...(agendaAttachmentsByItem.get(a.agenda_item_id) ?? []), a])
    }
  }

  return (
    <div className="flex flex-col gap-6">
      {showCreatedInvite && (
        <Card className="flex flex-col gap-3 border-success-border/30 bg-success-bg px-4 py-3 sm:flex-row sm:items-center sm:justify-between">
          <p className="text-sm font-semibold text-success">تم إنشاء الاجتماع — انسخ الدعوة وأرسلها للمشاركين.</p>
          <div className="flex items-center gap-2">
            <Button size="sm" icon={<Link2 size={14} />} onClick={copyInvite}>
              نسخ الدعوة
            </Button>
            <button
              type="button"
              onClick={() => setShowCreatedInvite(false)}
              className="flex h-8 w-8 items-center justify-center rounded-sm text-success transition-colors hover:bg-success/10"
              aria-label="إغلاق"
            >
              <X size={16} />
            </button>
          </div>
        </Card>
      )}
      <div className="flex flex-col items-start justify-between gap-4 sm:flex-row sm:items-center">
        <div className="flex items-start gap-3">
          <button
            onClick={() => navigate('/meetings')}
            className="mt-1 flex h-8 w-8 shrink-0 items-center justify-center rounded-sm text-text-muted transition-colors hover:bg-bg-elevated hover:text-text-primary"
            aria-label="العودة إلى الاجتماعات"
          >
            <ArrowRight size={18} />
          </button>
          <div>
            <div className="flex items-center gap-2">
              <h1 className="text-xl font-bold tracking-tight text-text-primary sm:text-[1.6rem] sm:leading-tight">{meeting.title}</h1>
              <MeetingStatusBadge status={meeting.status} />
            </div>
            {committee && <p className="mt-1 text-sm text-text-muted">لجنة: {committee.name}</p>}
          </div>
        </div>
        <div className="flex items-center gap-2">
          <Button variant="secondary" icon={<Link2 size={15} />} onClick={copyInvite}>
            نسخ الدعوة
          </Button>
          {minutesAvailable && (
            <Button variant="secondary" icon={<FileText size={15} />} onClick={() => navigate(`/minutes/${meetingId}`)}>
              محضر الاجتماع
            </Button>
          )}
          {isMeetingLive && (
            <button
              type="button"
              onClick={() => setRoomOpen(true)}
              className="animate-live-pulse-ring flex items-center gap-2 rounded-sm bg-success px-4 py-2.5 text-sm font-semibold text-white shadow-sm transition-all hover:brightness-95 active:scale-[0.98]"
            >
              <Radio size={15} />
              دخول الاجتماع
            </button>
          )}
          {canManage && (
            <ActionMenu
              items={[
                {
                  label: 'تعديل الاجتماع',
                  icon: <Pencil size={14} />,
                  onClick: () => {
                    setEditError(null)
                    setEditOpen(true)
                  },
                },
                {
                  label: 'تمديد الاجتماع',
                  icon: <Clock size={14} />,
                  disabled: !canExtend || meeting.status === 'finished' || !meeting.scheduled_end_at,
                  onClick: () => {
                    setExtendError(null)
                    setExtendOpen(true)
                  },
                },
                {
                  label: 'حذف الاجتماع',
                  icon: <Trash2 size={14} />,
                  tone: 'danger',
                  disabled: !canDeleteMeeting,
                  onClick: () => {
                    setDeleteError(null)
                    setDeleteOpen(true)
                  },
                },
              ]}
            />
          )}
        </div>
      </div>

      <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-4">
        {[
          {
            icon: <CalendarClock size={20} />,
            tone: 'bg-brand-teal/10 text-brand-teal',
            value: formatDateTime(meeting.scheduled_at),
            label: 'موعد الاجتماع',
          },
          meeting.mode === 'in_person'
            ? {
                icon: <MapPin size={20} />,
                tone: 'bg-brand-orange/10 text-brand-orange',
                value: meeting.location ?? '—',
                label: 'مكان الاجتماع (حضوري)',
              }
            : {
                icon: <Video size={20} />,
                tone: 'bg-brand-teal/10 text-brand-teal',
                value: 'عن بُعد',
                label: 'نوع الاجتماع',
              },
          {
            icon: <UsersIcon size={20} />,
            tone: 'bg-brand-purple/10 text-brand-purple',
            value: String(meeting.participants.length),
            label: 'عدد المشاركين',
          },
          {
            icon: <ListChecks size={20} />,
            tone: 'bg-brand-primary/10 text-brand-primary',
            value: String(meeting.agenda_items.length),
            label: 'بنود جدول الأعمال',
          },
        ].map((item, i) => (
          <motion.div
            key={item.label}
            initial={{ opacity: 0, y: 8 }}
            animate={{ opacity: 1, y: 0 }}
            transition={{ duration: 0.25, delay: i * 0.05, ease: 'easeOut' }}
          >
            <Card className="flex items-center gap-4">
              <div className={cn('flex h-12 w-12 shrink-0 items-center justify-center rounded-full', item.tone)}>
                {item.icon}
              </div>
              <div>
                <p className="text-sm font-semibold text-text-primary">{item.value}</p>
                <p className="mt-1 text-xs text-text-muted">{item.label}</p>
              </div>
            </Card>
          </motion.div>
        ))}
      </div>

      {(meeting.description || meeting.mode) && (
        <Card>
          {meeting.description && (
            <>
              <h2 className="flex items-center gap-2 text-sm font-semibold text-text-primary">
                <FileText size={15} />
                وصف الاجتماع
              </h2>
              <p className="mt-2 text-sm leading-relaxed text-text-secondary">{meeting.description}</p>
            </>
          )}
          {meeting.mode && (
            <p
              className={cn(
                'flex items-center gap-1.5 text-sm text-text-secondary',
                meeting.description && 'mt-3 border-t border-border-default pt-3',
              )}
            >
              {meeting.mode === 'remote' ? <Video size={14} /> : <MapPin size={14} />}
              {meeting.mode === 'in_person'
                ? `اجتماع حضوري${meeting.location ? ` — ${meeting.location}` : ''}`
                : 'اجتماع عن بُعد'}
            </p>
          )}
        </Card>
      )}

      <Card className="p-0">
        <div className="flex items-center justify-between border-b border-border-default px-4 py-3">
          <h2 className="flex items-center gap-2 text-sm font-semibold text-text-primary">
            <UsersIcon size={15} />
            المشاركون
          </h2>
        </div>
        <ul>
          {meeting.participants.map((p, i) => (
            <motion.li
              key={p.user_id}
              initial={{ opacity: 0 }}
              animate={{ opacity: 1 }}
              transition={{ duration: 0.15, delay: Math.min(i * 0.02, 0.2) }}
              className="flex flex-col gap-1.5 border-b border-border-default px-4 py-3 last:border-0 sm:flex-row sm:items-center sm:justify-between sm:gap-3"
            >
              <div className="flex items-center gap-3">
                <Avatar firstName={p.first_name} lastName={p.last_name} />
                <p className="font-medium text-text-primary">
                  {p.first_name} {p.last_name}
                </p>
              </div>
              <span className="flex items-center gap-1.5 text-sm text-text-secondary">
                <Mail size={13} className="shrink-0" />
                {p.email}
              </span>
            </motion.li>
          ))}
        </ul>
      </Card>

      <Card id="agenda-section" className="scroll-mt-4 p-0">
        <div className="flex items-center justify-between border-b border-border-default px-4 py-3">
          <h2 className="flex items-center gap-2 text-sm font-semibold text-text-primary">
            <ListChecks size={15} />
            جدول الأعمال
          </h2>
        </div>

        {meeting.agenda_items.length === 0 ? (
          <p className="px-4 py-8 text-center text-sm text-text-muted">لا توجد بنود بعد</p>
        ) : (
          <ul>
            {meeting.agenda_items.map((item, i) => (
              <motion.li
                key={item.agenda_item_id}
                initial={{ opacity: 0 }}
                animate={{ opacity: 1 }}
                transition={{ duration: 0.15, delay: Math.min(i * 0.02, 0.2) }}
                className="flex flex-col gap-2 border-b border-border-default px-4 py-3 last:border-0"
              >
                <div className="flex items-center justify-between gap-3">
                  {editingItemId === item.agenda_item_id ? (
                    <div className="flex flex-1 items-center gap-2">
                      <Input
                        value={editingItemTitle}
                        onChange={(e) => setEditingItemTitle(e.target.value)}
                        className="h-8"
                      />
                      <Button size="sm" onClick={saveEditItem} loading={updateAgendaItemMutation.isPending}>
                        حفظ
                      </Button>
                      <Button size="sm" variant="ghost" onClick={() => setEditingItemId(null)}>
                        إلغاء
                      </Button>
                    </div>
                  ) : (
                    <>
                      <span className="text-sm text-text-primary">
                        {i + 1}. {item.title}
                      </span>
                      {canManage && (
                        <div className="flex items-center gap-1">
                          <label
                            className={cn(
                              'cursor-pointer rounded-sm p-1.5 text-text-muted transition-colors hover:bg-brand-primary/10 hover:text-brand-primary',
                              uploadingItemId === item.agenda_item_id && 'pointer-events-none opacity-50',
                            )}
                            aria-label="إرفاق ملف بالبند"
                            title="إرفاق ملف بالبند"
                          >
                            {uploadingItemId === item.agenda_item_id ? <Spinner size={14} /> : <Paperclip size={14} />}
                            <input
                              type="file"
                              multiple
                              className="hidden"
                              onChange={(e) => {
                                const files = Array.from(e.target.files ?? [])
                                e.target.value = ''
                                if (files.length === 0) return
                                setUploadingItemId(item.agenda_item_id)
                                uploadAgendaFilesMutation.mutate(
                                  { meetingId: meeting.meeting_id, agendaItemId: item.agenda_item_id, files },
                                  {
                                    onSuccess: () => showToast('تم إرفاق الملفات وإرسالها للمشاركين', 'success'),
                                    onError: (err) => showToast(extractErrorMessage(err), 'error'),
                                    onSettled: () => setUploadingItemId(null),
                                  },
                                )
                              }}
                            />
                          </label>
                          <button
                            onClick={() => startEditItem(item.agenda_item_id, item.title)}
                            className="rounded-sm p-1.5 text-text-muted transition-colors hover:bg-bg-elevated hover:text-text-primary"
                            aria-label="تعديل البند"
                          >
                            <Pencil size={14} />
                          </button>
                          <button
                            onClick={() => setDeletingItemId(item.agenda_item_id)}
                            className="rounded-sm p-1.5 text-text-muted transition-colors hover:bg-danger-bg hover:text-danger"
                            aria-label="حذف البند"
                          >
                            <Trash2 size={14} />
                          </button>
                        </div>
                      )}
                    </>
                  )}
                </div>
                {(agendaAttachmentsByItem.get(item.agenda_item_id) ?? []).length > 0 && (
                  <ul className="ms-4 overflow-hidden rounded-sm border border-border-default">
                    {(agendaAttachmentsByItem.get(item.agenda_item_id) ?? []).map((a) => (
                      <AttachmentRow
                        key={a.document_id}
                        attachment={a}
                        canManage={!!canManage}
                        onOpen={() => openAttachment(a)}
                        onDownload={() =>
                          downloadAttachmentMutation.mutate({ meetingId: meetingId!, documentId: a.document_id })
                        }
                        onDeleteRequest={() => setDeletingAttachmentId(a.document_id)}
                      />
                    ))}
                  </ul>
                )}
              </motion.li>
            ))}
          </ul>
        )}

        {canManage && (
          <div className="flex items-center gap-2 border-t border-border-default px-4 py-3">
            <Input
              value={newItemTitle}
              onChange={(e) => setNewItemTitle(e.target.value)}
              placeholder="عنوان بند جديد..."
              className="h-9"
              onKeyDown={(e) => {
                if (e.key === 'Enter') {
                  e.preventDefault()
                  handleAddItem()
                }
              }}
            />
            <Button
              size="sm"
              icon={<Plus size={14} />}
              onClick={handleAddItem}
              loading={addAgendaItemMutation.isPending}
            >
              إضافة
            </Button>
          </div>
        )}
        {addItemError && (
          <p className="border-t border-border-default px-4 py-2 text-xs font-medium text-danger">
            {addItemError}
          </p>
        )}
      </Card>

      <Card id="attachments-section" className="scroll-mt-4 p-0">
        <div className="flex items-center justify-between border-b border-border-default px-4 py-3">
          <h2 className="flex items-center gap-2 text-sm font-semibold text-text-primary">
            <Paperclip size={15} />
            المرفقات
          </h2>
        </div>

        <div className="flex flex-col gap-4 p-4">
          <div className="rounded-sm border border-border-default">
            <div className="flex items-center justify-between gap-2 border-b border-border-default px-3 py-2">
              <h3 className="flex items-center gap-2 text-xs font-semibold text-text-primary">
                <Presentation size={14} className="text-text-muted" />
                العرض التقديمي
              </h3>
              {canManage && (
                <button
                  onClick={() => presentationInputRef.current?.click()}
                  className="flex items-center gap-1 text-xs font-medium text-brand-primary hover:underline"
                >
                  <Upload size={12} />
                  رفع ملف
                </button>
              )}
              <input
                ref={presentationInputRef}
                type="file"
                className="hidden"
                onChange={(e) => {
                  handleUploadAttachment(e.target.files, 'presentation')
                  e.target.value = ''
                }}
              />
            </div>
            {attachmentsLoading ? (
              <p className="px-3 py-4 text-center text-xs text-text-muted">جارِ التحميل...</p>
            ) : presentationAttachments.length === 0 ? (
              <p className="px-3 py-4 text-center text-xs text-text-muted">لا يوجد عرض تقديمي بعد</p>
            ) : (
              <ul>
                {presentationAttachments.map((a) => (
                  <AttachmentRow
                    key={a.document_id}
                    attachment={a}
                    canManage={!!canManage}
                    onOpen={() => openAttachment(a)}
                    onDownload={() =>
                      downloadAttachmentMutation.mutate({ meetingId: meetingId!, documentId: a.document_id })
                    }
                    onDeleteRequest={() => setDeletingAttachmentId(a.document_id)}
                  />
                ))}
              </ul>
            )}
          </div>

          <div className="rounded-sm border border-border-default">
            <div className="flex items-center justify-between gap-2 border-b border-border-default px-3 py-2">
              <h3 className="flex items-center gap-2 text-xs font-semibold text-text-primary">
                <Paperclip size={14} className="text-text-muted" />
                مرفقات الاجتماع
              </h3>
              {canManage && (
                <button
                  onClick={() => attachmentInputRef.current?.click()}
                  className="flex items-center gap-1 text-xs font-medium text-brand-primary hover:underline"
                >
                  <Upload size={12} />
                  رفع ملف
                </button>
              )}
              <input
                ref={attachmentInputRef}
                type="file"
                multiple
                className="hidden"
                onChange={(e) => {
                  handleUploadAttachment(e.target.files, 'attachment')
                  e.target.value = ''
                }}
              />
            </div>
            {attachmentsLoading ? (
              <p className="px-3 py-4 text-center text-xs text-text-muted">جارِ التحميل...</p>
            ) : generalAttachments.length === 0 ? (
              <p className="px-3 py-4 text-center text-xs text-text-muted">لا توجد مرفقات بعد</p>
            ) : (
              <ul>
                {generalAttachments.map((a) => (
                  <AttachmentRow
                    key={a.document_id}
                    attachment={a}
                    canManage={!!canManage}
                    onOpen={() => openAttachment(a)}
                    onDownload={() =>
                      downloadAttachmentMutation.mutate({ meetingId: meetingId!, documentId: a.document_id })
                    }
                    onDeleteRequest={() => setDeletingAttachmentId(a.document_id)}
                  />
                ))}
              </ul>
            )}
          </div>

          {attachmentError && <p className="text-xs font-medium text-danger">{attachmentError}</p>}
        </div>
      </Card>

      <Card id="decisions-section" className="scroll-mt-4 p-0">
        <div className="flex items-center justify-between border-b border-border-default px-4 py-3">
          <h2 className="flex items-center gap-2 text-sm font-semibold text-text-primary">
            <Gavel size={15} />
            القرارات
          </h2>
        </div>

        <div className="p-4">
          {decisionsLoading ? (
            <p className="py-4 text-center text-xs text-text-muted">جارِ التحميل...</p>
          ) : !meetingDecisions?.length ? (
            <p className="py-4 text-center text-xs text-text-muted">لا توجد قرارات لهذا الاجتماع بعد</p>
          ) : (
            <ul className="flex flex-col gap-2">
              {meetingDecisions.map((d) => (
                <li key={d.decision_id}>
                  <button
                    type="button"
                    onClick={() => navigate(`/decisions/${d.decision_id}`)}
                    className="flex w-full items-center justify-between gap-2 rounded-sm border border-border-default px-3 py-2 text-start transition-colors hover:border-border-strong hover:bg-bg-elevated"
                  >
                    <span className="text-xs font-medium text-text-primary">{d.title}</span>
                    <DecisionStatusBadge status={d.status} />
                  </button>
                </li>
              ))}
            </ul>
          )}
        </div>
      </Card>

      {/* الحضور التلقائي (migration 0043) — لاجتماعات Teams المدمجة فقط. */}
      {/* Agora (2026-11-04): الحضور والإحصائيات لكل اجتماع عن بعد (Agora أو Teams). */}
      {meeting?.mode === 'remote' && meetingId && <MeetingAttendanceCard meetingId={meetingId} />}
      {meeting?.mode === 'remote' && meetingId && <MeetingInsightsCard meetingId={meetingId} />}

      {minutesAvailable && (
        <Card id="recording-section" className="scroll-mt-4 p-0">
          <div className="flex items-center justify-between border-b border-border-default px-4 py-3">
            <h2 className="flex items-center gap-2 text-sm font-semibold text-text-primary">
              <Mic size={15} />
              التسجيل والمسودة
            </h2>
          </div>

          <div className="flex flex-col gap-4 p-4">
            {isTeamsMeeting ? (
              <div className="rounded-sm border border-border-default">
                <div className="flex items-center gap-2 border-b border-border-default px-3 py-2">
                  <h3 className="flex items-center gap-2 text-xs font-semibold text-text-primary">
                    <Video size={14} className="text-text-muted" />
                    تسجيل Microsoft Teams
                  </h3>
                </div>
                <div className="px-3 py-3">
                  {teamsRecordingsQuery.isLoading ? (
                    <p className="text-xs text-text-muted">جارِ التحميل...</p>
                  ) : teamsRecordingsForbidden ? (
                    <p className="text-xs text-text-muted">ليست لديك صلاحية الاطلاع على تسجيل هذا الاجتماع.</p>
                  ) : teamsRecordingsQuery.isError ? (
                    <p className="text-xs text-danger">{extractErrorMessage(teamsRecordingsQuery.error)}</p>
                  ) : !teamsRecordingsQuery.data?.length ? (
                    <p className="text-xs text-text-muted">
                      لا يوجد تسجيل في تيمز لهذا الاجتماع — إما لم يُسجَّل، أو انتهت مدة احتفاظ تيمز به.
                    </p>
                  ) : (
                    <ul className="flex flex-col gap-2">
                      {teamsRecordingsQuery.data.map((recording, index) => (
                        <li key={recording.recording_id} className="flex flex-col gap-2">
                          <div className="flex items-center justify-between gap-2">
                            <div className="flex min-w-0 items-center gap-2">
                              <Video size={14} className="shrink-0 text-text-muted" />
                              <span className="truncate text-xs text-text-secondary">تسجيل {index + 1}</span>
                              {recording.created_at && (
                                <span className="shrink-0 text-xs text-text-muted">{formatDateTime(recording.created_at)}</span>
                              )}
                            </div>
                            <div className="flex shrink-0 items-center gap-2">
                              <Button
                                size="sm"
                                variant="secondary"
                                icon={teamsVideo?.recordingId === recording.recording_id ? <Pause size={14} /> : <Play size={14} />}
                                onClick={() => handleTogglePlayTeamsRecording(recording.recording_id)}
                                loading={
                                  playTeamsRecordingMutation.isPending &&
                                  playTeamsRecordingMutation.variables?.recordingId === recording.recording_id
                                }
                              >
                                {teamsVideo?.recordingId === recording.recording_id ? 'إيقاف' : 'تشغيل'}
                              </Button>
                              <Button
                                size="sm"
                                variant="secondary"
                                icon={<Download size={14} />}
                                onClick={() => handleDownloadTeamsRecording(recording.recording_id)}
                                loading={
                                  downloadTeamsRecordingMutation.isPending &&
                                  downloadTeamsRecordingMutation.variables?.recordingId === recording.recording_id
                                }
                              >
                                تنزيل
                              </Button>
                            </div>
                          </div>
                          {teamsVideo?.recordingId === recording.recording_id && (
                            <video className="w-full rounded-sm" src={teamsVideo.url} controls autoPlay onEnded={closeTeamsVideo} />
                          )}
                        </li>
                      ))}
                    </ul>
                  )}
                </div>
              </div>
            ) : (
              <div className="rounded-sm border border-border-default">
                <div className="flex items-center gap-2 border-b border-border-default px-3 py-2">
                  <h3 className="flex items-center gap-2 text-xs font-semibold text-text-primary">
                    <FileAudio size={14} className="text-text-muted" />
                    التسجيل الصوتي
                  </h3>
                </div>
                <div className="px-3 py-3">
                  {recordingQuery.isLoading ? (
                    <p className="text-xs text-text-muted">جارِ التحميل...</p>
                  ) : recordingForbidden ? (
                    <p className="text-xs text-text-muted">ليست لديك صلاحية الاطلاع على تسجيل هذا الاجتماع.</p>
                  ) : !recordingQuery.data ? (
                    <p className="text-xs text-text-muted">لم يُرفع تسجيل صوتي لهذا الاجتماع.</p>
                  ) : (
                    <div className="flex items-center justify-between gap-2">
                      <div className="flex min-w-0 items-center gap-2">
                        <FileAudio size={14} className="shrink-0 text-text-muted" />
                        <span className="truncate text-xs text-text-secondary">{recordingQuery.data.file_name}</span>
                        <span className="shrink-0 text-xs text-text-muted">
                          {formatDateTime(recordingQuery.data.recorded_at)}
                        </span>
                      </div>
                      <div className="flex shrink-0 items-center gap-2">
                        <Button
                          size="sm"
                          variant="secondary"
                          icon={recordingAudioUrl ? <Pause size={14} /> : <Play size={14} />}
                          onClick={handleTogglePlayRecording}
                          loading={playRecordingMutation.isPending}
                        >
                          {recordingAudioUrl ? 'إيقاف' : 'تشغيل'}
                        </Button>
                        <Button
                          size="sm"
                          variant="secondary"
                          icon={<Download size={14} />}
                          onClick={() => meetingId && downloadRecordingMutation.mutate(meetingId)}
                          loading={downloadRecordingMutation.isPending}
                        >
                          تنزيل
                        </Button>
                      </div>
                    </div>
                  )}
                  {recordingAudioUrl && (
                    <audio
                      className="mt-3 w-full"
                      src={recordingAudioUrl}
                      controls
                      autoPlay
                      onEnded={() => {
                        URL.revokeObjectURL(recordingAudioUrl)
                        setRecordingAudioUrl(null)
                      }}
                    />
                  )}
                </div>
              </div>
            )}

            <div className="rounded-sm border border-border-default">
              <div className="flex items-center gap-2 border-b border-border-default px-3 py-2">
                <h3 className="flex items-center gap-2 text-xs font-semibold text-text-primary">
                  <Sparkles size={14} className="text-text-muted" />
                  مسودة الذكاء الاصطناعي
                </h3>
              </div>
              <div className="px-3 py-3">
                {!isTeamsMeeting && !recordingQuery.data ? (
                  <p className="text-xs text-text-muted">يلزم تسجيل صوتي لتوليد مسودة.</p>
                ) : !draftQuery.data || draftQuery.data.status === 'failed' ? (
                  <div className="flex flex-col gap-2">
                    {draftQuery.data?.status === 'failed' && (
                      <p className="text-xs text-danger">تعذّر التوليد: {draftQuery.data.error_message}</p>
                    )}
                    {/* اجتماع تيمز: رسالة الباك-إند (مثل "لا يوجد تفريغ بعد") من
                        محاولة التوليد التلقائية تظهر هنا بدل Toast. */}
                    {isTeamsMeeting && !draftQuery.data && generateDraftMutation.isError && (
                      <p className="text-xs text-text-muted">{extractErrorMessage(generateDraftMutation.error)}</p>
                    )}
                    <Button
                      size="sm"
                      icon={<Upload size={14} />}
                      onClick={handleGenerateDraft}
                      loading={generateDraftMutation.isPending}
                    >
                      {isTeamsMeeting ? 'توليد مسودة من تفريغ تيمز' : 'توليد مسودة من التسجيل'}
                    </Button>
                  </div>
                ) : draftQuery.data.status === 'processing' || draftQuery.data.status === 'pending' ? (
                  <div className="flex items-center gap-2 text-xs text-text-secondary">
                    <Spinner size={16} />
                    {isTeamsMeeting
                      ? 'جاري تحليل تفريغ تيمز بالذكاء الاصطناعي، قد يأخذ دقيقة...'
                      : 'جاري تحليل التسجيل بالذكاء الاصطناعي، قد يأخذ دقيقة أو أكثر...'}
                  </div>
                ) : (
                  <div className="flex flex-col gap-3 text-xs">
                    <div className="flex gap-1 border-b border-border-default">
                      <button
                        type="button"
                        onClick={() => setDraftTab('transcript')}
                        className={cn(
                          'border-b-2 px-2 pb-2 text-xs font-semibold transition-colors',
                          draftTab === 'transcript'
                            ? 'border-brand text-text-primary'
                            : 'border-transparent text-text-muted hover:text-text-secondary'
                        )}
                      >
                        التفريغ الصوتي
                      </button>
                      <button
                        type="button"
                        onClick={() => setDraftTab('summary')}
                        className={cn(
                          'border-b-2 px-2 pb-2 text-xs font-semibold transition-colors',
                          draftTab === 'summary'
                            ? 'border-brand text-text-primary'
                            : 'border-transparent text-text-muted hover:text-text-secondary'
                        )}
                      >
                        ملخص الاجتماع
                      </button>
                    </div>

                    {draftTab === 'transcript' ? (
                      !draftQuery.data.can_view_transcript ? (
                        <p className="text-text-muted">ليست لديك صلاحية عرض التفريغ الصوتي.</p>
                      ) : !draftQuery.data.full_transcript?.length ? (
                        <p className="text-text-muted">لا يوجد تفريغ متاح لهذه المسودة.</p>
                      ) : (
                        <div className="flex max-h-96 flex-col gap-2 overflow-y-auto rounded-sm border border-border-default bg-surface-secondary p-2">
                          {draftQuery.data.full_transcript.map((segment, i) => (
                            <div key={i} className="flex flex-col gap-0.5">
                              <div className="flex items-center gap-2">
                                <span className="font-semibold text-text-primary">{segment.speaker}</span>
                                <span className="font-mono text-[10px] text-text-muted">{segment.start_time}</span>
                              </div>
                              <p className="leading-relaxed text-text-secondary">{segment.text}</p>
                            </div>
                          ))}
                        </div>
                      )
                    ) : (
                      <div className="flex flex-col gap-3">
                        <div>
                          <p className="mb-1 font-semibold text-text-primary">الملخص</p>
                          {!draftQuery.data.can_view_summary ? (
                            <p className="text-text-muted">ليست لديك صلاحية عرض ملخص الاجتماع.</p>
                          ) : (
                            <p className="leading-relaxed text-text-secondary">{draftQuery.data.summary}</p>
                          )}
                        </div>
                        {!!draftQuery.data.decisions?.length && (
                          <div>
                            <p className="mb-1 font-semibold text-text-primary">القرارات المستخرجة</p>
                            <ul className="flex flex-col gap-1">
                              {draftQuery.data.decisions.map((d, i) => (
                                <li key={i} className="text-text-secondary">
                                  • {d.text} {d.proposed_by && <span className="text-text-muted">({d.proposed_by})</span>}
                                </li>
                              ))}
                            </ul>
                          </div>
                        )}
                        {!!draftQuery.data.action_items?.length && (
                          <div>
                            <p className="mb-1 font-semibold text-text-primary">المهام</p>
                            <ul className="flex flex-col gap-1">
                              {draftQuery.data.action_items.map((a, i) => (
                                <li key={i} className="text-text-secondary">
                                  • {a.text} {a.assignee && <span className="text-text-muted">({a.assignee})</span>}
                                </li>
                              ))}
                            </ul>
                          </div>
                        )}
                        {!!draftQuery.data.key_points?.length && (
                          <div>
                            <p className="mb-1 font-semibold text-text-primary">نقاط مهمة</p>
                            <ul className="flex flex-col gap-1">
                              {draftQuery.data.key_points.map((point, i) => (
                                <li key={i} className="text-text-secondary">
                                  • {point}
                                </li>
                              ))}
                            </ul>
                          </div>
                        )}
                        {!!draftQuery.data.recommendations?.length && (
                          <div>
                            <p className="mb-1 font-semibold text-text-primary">التوصيات</p>
                            <ul className="flex flex-col gap-1">
                              {draftQuery.data.recommendations.map((r, i) => (
                                <li key={i} className="text-text-secondary">
                                  • {r.text} {r.proposed_by && <span className="text-text-muted">({r.proposed_by})</span>}
                                </li>
                              ))}
                            </ul>
                          </div>
                        )}
                        {!!draftQuery.data.open_items?.length && (
                          <div>
                            <p className="mb-1 font-semibold text-text-primary">نقاط معلّقة / أسئلة مفتوحة</p>
                            <ul className="flex flex-col gap-1">
                              {draftQuery.data.open_items.map((o, i) => (
                                <li key={i} className="text-text-secondary">
                                  • {o.text} {o.raised_by && <span className="text-text-muted">({o.raised_by})</span>}
                                </li>
                              ))}
                            </ul>
                          </div>
                        )}
                        {!!draftQuery.data.compliance_notes?.length && (
                          <div>
                            <p className="mb-1 font-semibold text-text-primary">ملاحظات ومخاطر الالتزام</p>
                            <ul className="flex flex-col gap-1.5">
                              {draftQuery.data.compliance_notes.map((c, i) => (
                                <li key={i} className="flex items-start gap-1.5 text-text-secondary">
                                  <span>•</span>
                                  <span className="flex-1">{c.text}</span>
                                  {c.severity && (
                                    <span
                                      className={cn(
                                        'shrink-0 rounded-full border px-1.5 py-0.5 text-[10px] font-semibold',
                                        c.severity === 'مرتفع'
                                          ? 'border-danger-border/30 bg-danger-bg text-danger'
                                          : c.severity === 'متوسط'
                                            ? 'border-warning-border/30 bg-warning-bg text-warning'
                                            : 'border-success-border/30 bg-success-bg text-success'
                                      )}
                                    >
                                      {c.severity}
                                    </span>
                                  )}
                                </li>
                              ))}
                            </ul>
                          </div>
                        )}
                      </div>
                    )}
                  </div>
                )}
              </div>
            </div>
          </div>
        </Card>
      )}

      {minutesAvailable && (
        <Card className="p-0">
          <div className="flex items-center justify-between gap-2 border-b border-border-default px-4 py-3">
            <h3 className="flex items-center gap-2 text-sm font-semibold text-text-primary">
              <ClipboardList size={16} className="text-text-muted" />
              البنود المستخرجة
            </h3>
            {canManage && draftQuery.data?.status === 'completed' && (
              <Button
                size="sm"
                variant="secondary"
                icon={<Sparkles size={14} />}
                onClick={handleExtractItems}
                loading={extractItemsMutation.isPending}
              >
                استخراج بنود من الملخص
              </Button>
            )}
          </div>

          <div className="flex flex-col gap-3 px-4 py-3">
            {extractedItemsForbidden ? (
              <p className="text-xs text-text-muted">ليست لديك صلاحية عرض بنود هذا الاجتماع.</p>
            ) : (
              <>
                {canManage && (
                  <div className="flex gap-2">
                    <Input
                      placeholder="أضف بندًا يدويًا..."
                      value={manualItemText}
                      onChange={(e) => setManualItemText(e.target.value)}
                      className="flex-1"
                    />
                    <Button
                      size="sm"
                      variant="secondary"
                      icon={<Plus size={14} />}
                      onClick={handleAddManualItem}
                      loading={addManualItemMutation.isPending}
                      disabled={!manualItemText.trim()}
                    >
                      إضافة
                    </Button>
                  </div>
                )}

                {extractedItemsQuery.isLoading ? (
                  <Skeleton className="h-16 w-full" />
                ) : !extractedItemsQuery.data?.length ? (
                  <p className="text-xs text-text-muted">
                    {canManage
                      ? 'لا توجد بنود بعد — اضغط "استخراج بنود من الملخص" لتحويل نقاط الاجتماع إلى مهام أو قرارات، أو أضف بندًا يدويًا.'
                      : 'لا توجد بنود لهذا الاجتماع بعد.'}
                  </p>
                ) : (
                  <ul className="flex flex-col gap-2">
                    {extractedItemsQuery.data.map((item) => (
                      <li
                        key={item.item_id}
                        className="flex items-center justify-between gap-3 rounded-sm border border-border-default px-3 py-2 text-sm"
                      >
                        <span className="flex-1 text-text-primary">{item.text}</span>
                        {item.status === 'pending' ? (
                          <div className="flex shrink-0 items-center gap-1">
                            <Button
                              size="sm"
                              variant="ghost"
                              icon={<ArrowLeftRight size={14} />}
                              onClick={() => {
                                setAssignModalItem(item)
                                setAssignModalError(null)
                              }}
                            >
                              تعيين
                            </Button>
                            <button
                              onClick={() => setDeletingExtractedItemId(item.item_id)}
                              className="rounded-sm p-1.5 text-text-muted transition-colors hover:bg-danger-bg hover:text-danger"
                              aria-label="حذف البند"
                            >
                              <Trash2 size={14} />
                            </button>
                          </div>
                        ) : (
                          <span
                            className={cn(
                              'shrink-0 rounded-full border px-2 py-0.5 text-[10px] font-semibold',
                              item.status === 'assigned_task'
                                ? 'border-info-border/30 bg-info-bg text-info'
                                : 'border-success-border/30 bg-success-bg text-success',
                            )}
                          >
                            {item.status === 'assigned_task' ? 'حُوِّل لمهمة' : 'حُوِّل لقرار'}
                          </span>
                        )}
                      </li>
                    ))}
                  </ul>
                )}
              </>
            )}
          </div>
        </Card>
      )}

      <p className="text-xs text-text-muted">أُنشئ الاجتماع في {formatDateTime(meeting.created_at)}</p>

      {canManage && (
        <>
          {extendOpen && meeting.scheduled_end_at && (
            <ExtendMeetingModal
              open={extendOpen}
              onClose={() => setExtendOpen(false)}
              currentEndAt={meeting.scheduled_end_at}
              loading={extendMeetingMutation.isPending}
              serverError={extendError}
              onSubmit={(newEndAt) =>
                extendMeetingMutation.mutate(
                  { meetingId: meeting.meeting_id, newEndAt },
                  {
                    onSuccess: () => {
                      setExtendOpen(false)
                      showToast('تم تمديد الاجتماع وإشعار المشاركين', 'success')
                    },
                    onError: (err) => setExtendError(extractErrorMessage(err)),
                  },
                )
              }
            />
          )}
          <MeetingFormModal
            open={editOpen}
            onClose={() => setEditOpen(false)}
            committees={committee ? [committee] : []}
            meeting={meeting}
            onSubmit={handleUpdate}
            loading={updateMeetingMutation.isPending}
            serverError={editError}
          />
          <ConfirmDialog
            open={deleteOpen}
            onClose={() => setDeleteOpen(false)}
            onConfirm={handleDelete}
            title="حذف الاجتماع"
            description={`سيتم حذف اجتماع "${meeting.title}" نهائيًا، وسيُرسَل إشعار لكل المشاركين. هل أنت متأكد؟`}
            confirmLabel="حذف"
            loading={deleteMeetingMutation.isPending}
            errorMessage={deleteError}
          />
          <ConfirmDialog
            open={!!deletingItemId}
            onClose={() => setDeletingItemId(null)}
            onConfirm={confirmDeleteItem}
            title="حذف بند جدول الأعمال"
            description="سيتم حذف هذا البند نهائيًا من جدول الأعمال. هل أنت متأكد؟"
            confirmLabel="حذف"
            loading={deleteAgendaItemMutation.isPending}
          />
          <ConfirmDialog
            open={!!deletingAttachmentId}
            onClose={() => setDeletingAttachmentId(null)}
            onConfirm={confirmDeleteAttachment}
            title="حذف المرفق"
            description="سيتم حذف هذا المرفق نهائيًا. هل أنت متأكد؟"
            confirmLabel="حذف"
            loading={deleteAttachmentMutation.isPending}
          />
          <ConfirmDialog
            open={!!deletingExtractedItemId}
            onClose={() => setDeletingExtractedItemId(null)}
            onConfirm={confirmDeleteExtractedItem}
            title="حذف البند"
            description="سيُزال هذا البند نهائيًا من القائمة، بدون تحويله لمهمة أو قرار. هل أنت متأكد؟"
            confirmLabel="حذف"
            loading={deleteExtractedItemMutation.isPending}
          />
          <AssignExtractedItemModal
            open={!!assignModalItem}
            onClose={() => setAssignModalItem(null)}
            item={assignModalItem}
            committeeMembers={committeeAssignees}
            onSubmitTask={handleSubmitAssignAsTask}
            onSubmitDecision={handleSubmitAssignAsDecision}
            loading={assignAsTaskMutation.isPending || assignAsDecisionMutation.isPending}
            serverError={assignModalError}
          />
        </>
      )}

      {roomOpen && meetingId && (
        <MeetingRoom meetingId={meetingId} meetingTitle={meeting.title} onClose={() => setRoomOpen(false)} />
      )}

      {filePreview.modal}
    </div>
  )
}
