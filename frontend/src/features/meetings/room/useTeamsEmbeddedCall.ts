import { useCallback, useEffect, useRef, useState } from 'react'
import type {
  CallClient,
  DeviceManager,
  TeamsCaptions,
  TeamsCaptionsInfo,
  Reaction,
  CallAgentCommon,
  CallCommon,
  JoinCallOptions,
  LocalVideoStream,
  RemoteParticipant,
  RemoteVideoStream,
} from '@azure/communication-calling'
import { getTeamsCallToken, getTeamsKnownGuests } from '@/api/meetings'
import { getMicrosoftTeamsToken, type MicrosoftTeamsToken } from '@/lib/microsoftSignIn'
import { useAuthStore } from '@/store/authStore'
import { extractErrorMessage } from '@/lib/utils'
import { getDevicePrefs } from './devicePrefs'

/** مراحل الاتصال المدمج: idle قبل البدء، joining أثناء الاتصال، lobby بانتظار
 * السماح بالدخول، connected داخل الاجتماع، ended بعد المغادرة/الإنهاء، error فشل،
 * needs_signin: جلسة Microsoft انتهت وتحتاج ضغطة (المتصفح يمنع فتح نافذة
 * تسجيل الدخول تلقائيًا بدون ضغطة من المستخدم). */
export type EmbeddedCallPhase = 'idle' | 'joining' | 'lobby' | 'connected' | 'ended' | 'error' | 'needs_signin'

/** نوع هوية المستخدم داخل الاجتماع: teams_user بحساب الشركة، guest ضيف. */
export type EmbeddedCallIdentity = 'teams_user' | 'guest'

/** مشارك ينتظر بالـLobby (يقبله المنظّم/الرئيس من داخل المنصة). */
export interface LobbyParticipant {
  key: string
  name: string
}

/** تفاعل ظاهر مؤقتًا فوق فيديو صاحبه (key = معرّف المشارك، أو 'local' لي). */
export interface FloatingReaction {
  id: string
  key: string
  type: Reaction
}

/** سطر ترجمة نصية ظاهر (آخر كلام كل متحدث؛ final=true جملة مكتملة). */
export interface CaptionLine {
  id: string
  speakerName: string
  text: string
  final: boolean
}

/** جملة مكتملة تُرسل للحفظ (جهاز الرئيس). */
export interface FinalCaption {
  clientKey: string
  speakerRawId: string | null
  speakerName: string
  text: string
  spokenAt: string
  language: string | null
}

/** جودة الاتصال (UserFacingDiagnostics): good/poor/bad، أو offline لو انقطع النت. */
export type NetworkQuality = 'good' | 'poor' | 'bad' | 'offline'

/** جهاز صوت/صورة للاختيار بإعدادات الأجهزة. */
export interface DeviceOption {
  id: string
  name: string
}

/** لقطة عرض لمشارك بعيد — تُشتق من كائنات SDK بعد كل حدث (لا تُخزَّن الكائنات الحية بالـState). */
export interface EmbeddedParticipant {
  key: string
  name: string
  isMuted: boolean
  isSpeaking: boolean
  video: RemoteVideoStream | null
  screen: RemoteVideoStream | null
}

/**
 * يوحّد معرّف ACS للمقارنة (بلاغ لاما 2026-11-03): المعرّف الخام شكله
 * "8:acs:{مورد}_{مستخدم}"، وقد يوصل من قاعة انتظار Teams ببادئة مختلفة —
 * فنقارن بالجزء الأخير (معرّف المستخدم الفريد) بأحرف صغيرة.
 */
function normalizeAcsId(rawId: string): string {
  const tail = rawId.split(':').pop() ?? rawId
  return (tail.split('_').pop() ?? tail).toLowerCase()
}

/**
 * الهدف (تجربة poc/acs-teams-embed — 2026-11-02):
 * الانضمام لاجتماع Microsoft Teams **من داخل غرفة الاجتماع بالمنصة** (نفس
 * الـframe الذي كان يعرض فيديو Agora) عبر Azure Communication Services —
 * بدل فتح تطبيق Teams. الاجتماع نفسه اجتماع Teams حقيقي (يسجَّل ويُفرَّغ هناك).
 *
 * المسؤولية:
 * - طلب توكن ACS + رابط الاجتماع من الباك-إند (فحص meetings.join هناك).
 * - إنشاء CallAgent والانضمام بـcallAgent.join({ meetingLink }).
 * - تتبّع الحالة (Lobby/متصل/انتهى) والمشاركين ومقاطع الفيديو والمايك.
 * - أدوات التحكم: كتم المايك، الكاميرا، مشاركة الشاشة، المغادرة.
 *
 * المدخلات: meetingId.
 * المخرجات: الحالة + الدوال أعلاه + localVideo (للمعاينة).
 * التأثيرات الجانبية: يطلب إذن الكاميرا/المايك من المتصفح، ويُنهي المكالمة
 * تلقائيًا عند إغلاق الغرفة (unmount).
 * ملاحظة أداء: مكتبة الاتصال كبيرة، فتُحمَّل ديناميكيًا (import()) عند
 * الضغط على "انضمام" فقط — لا تُثقل تحميل بقية صفحات المنصة.
 * نوعا الدخول:
 * - بحساب Microsoft (microsoftToken مُمرَّر لـjoin): createTeamsCallAgent —
 *   يدخل باسمه الحقيقي، بدون Lobby (موظف بالشركة)، والمنظّم/الرئيس يقدر
 *   يقبل المنتظرين (admit/admitAll). التوكن يُجدَّد تلقائيًا كل ساعة تقريبًا.
 * - ضيف: createCallAgent — ينتظر بالـLobby حتى يقبله أحد من الشركة.
 * قيود موثّقة (مايكروسوفت): لا أحد من الاثنين يقدر يشغّل التسجيل/التفريغ من
 * هنا — الاجتماع يُنشأ بتسجيل تلقائي (recordAutomatically) بالباك-إند.
 *
 * تحديث لاما 2026-11-03:
 * - start: الدخول يبدأ تلقائيًا أول ما تفتح الغرفة (MeetingRoom) — بدون زر
 *   انضمام ثاني داخل الإطار. يختار نوع الدخول حسب جلسة المنصة (Microsoft/كلمة مرور).
 * - قاعة الانتظار: reject + قبول تلقائي لأعضاء اللجنة اللي دخلوا كضيوف من
 *   المنصة (GET /teams/known-guests) — onAutoAdmitted يبلّغ الغرفة بأسمائهم.
 */
export function useTeamsEmbeddedCall(
  meetingId: string,
  options: { onAutoAdmitted?: (name: string) => void; onFinalCaption?: (c: FinalCaption) => void } = {},
) {
  const [phase, setPhase] = useState<EmbeddedCallPhase>('idle')
  const [errorMessage, setErrorMessage] = useState<string | null>(null)
  const [participants, setParticipants] = useState<EmbeddedParticipant[]>([])
  const [micMuted, setMicMuted] = useState(false)
  const [cameraOn, setCameraOn] = useState(false)
  const [screenSharing, setScreenSharing] = useState(false)
  const [localVideo, setLocalVideo] = useState<LocalVideoStream | null>(null)
  const [identity, setIdentity] = useState<EmbeddedCallIdentity | null>(null)
  const [lobbyParticipants, setLobbyParticipants] = useState<LobbyParticipant[]>([])
  const [reactions, setReactions] = useState<FloatingReaction[]>([])
  const [networkQuality, setNetworkQuality] = useState<NetworkQuality>('good')
  // مشاكل الأجهزة الحالية (رسائل عربية) — من UserFacingDiagnostics.
  const [mediaIssues, setMediaIssues] = useState<string[]>([])
  // الترجمة النصية الحية (قرار لاما 2026-11-03).
  const [captionsActive, setCaptionsActive] = useState(false)
  const [captionsError, setCaptionsError] = useState<string | null>(null)
  const [captionLines, setCaptionLines] = useState<CaptionLine[]>([])
  const captionsRef = useRef<TeamsCaptions | null>(null)
  const captionsStartingRef = useRef(false)
  const captionsHandlerRef = useRef<((d: TeamsCaptionsInfo) => void) | null>(null)
  const onFinalCaptionRef = useRef(options.onFinalCaption)
  useEffect(() => {
    onFinalCaptionRef.current = options.onFinalCaption
  }, [options.onFinalCaption])
  const callClientRef = useRef<CallClient | null>(null)
  const deviceManagerRef = useRef<DeviceManager | null>(null)
  const sdkRef = useRef<typeof import('@azure/communication-calling') | null>(null)

  const agentRef = useRef<CallAgentCommon | null>(null)
  const callRef = useRef<CallCommon | null>(null)
  const localVideoRef = useRef<LocalVideoStream | null>(null)
  const idOfRef = useRef<((p: RemoteParticipant) => string) | null>(null)
  const identityRef = useRef<EmbeddedCallIdentity | null>(null)
  const rawIdRef = useRef<typeof import('@azure/communication-common').getIdentifierRawId | null>(null)
  const joiningRef = useRef(false)
  // مفاتيح المنتظرين اللي بدأ قبولهم تلقائيًا — يمنع تكرار القبول لنفس الشخص.
  const autoAdmittingRef = useRef(new Set<string>())
  const onAutoAdmittedRef = useRef(options.onAutoAdmitted)
  useEffect(() => {
    onAutoAdmittedRef.current = options.onAutoAdmitted
  }, [options.onAutoAdmitted])

  /** يعيد اشتقاق لقطة المشاركين وحالة المايك/الشاشة من كائن المكالمة الحي. */
  const refresh = useCallback(() => {
    const call = callRef.current
    const idOf = idOfRef.current
    if (!call || !idOf) return
    setMicMuted(call.isMuted)
    setScreenSharing(call.isScreenSharingOn)
    setParticipants(
      call.remoteParticipants.map((p) => ({
        key: idOf(p),
        name: p.displayName || 'مشارك',
        isMuted: p.isMuted,
        isSpeaking: p.isSpeaking,
        video: p.videoStreams.find((s) => s.mediaStreamType === 'Video' && s.isAvailable) ?? null,
        screen: p.videoStreams.find((s) => s.mediaStreamType === 'ScreenSharing' && s.isAvailable) ?? null,
      })),
    )
  }, [])

  /** يعيد اشتقاق قائمة المنتظرين بالـLobby (تظهر فقط لمن يملك صلاحية القبول). */
  const refreshLobby = useCallback(() => {
    const call = callRef.current
    const idOf = idOfRef.current
    if (!call || !idOf) return
    setLobbyParticipants(call.lobby.participants.map((p) => ({ key: idOf(p), name: p.displayName || 'ضيف' })))
  }, [])

  /**
   * القبول التلقائي: لو أنا داخل بحساب Microsoft (أقدر أقبل)، أي منتظر هويته
   * صادرة من منصتنا لعضو مصرّح له بهذا الاجتماع يُقبل فورًا. غير المعروفين
   * (دخلوا برابط Teams من خارج المنصة) يبقون للقبول اليدوي. الفشل صامت —
   * مثلًا لو حسابي ما عنده صلاحية القبول بـTeams.
   */
  const autoAdmitKnownGuests = useCallback(async () => {
    const call = callRef.current
    const idOf = idOfRef.current
    if (!call || !idOf || identityRef.current !== 'teams_user' || call.state !== 'Connected') return
    const waiting = call.lobby.participants.filter((p) => !autoAdmittingRef.current.has(idOf(p)))
    if (waiting.length === 0) return
    let known: Set<string>
    try {
      known = new Set((await getTeamsKnownGuests(meetingId)).map((g) => normalizeAcsId(g.acs_user_id)))
    } catch (err) {
      console.info('[auto-admit] تعذّر جلب الضيوف المعروفين', err)
      return
    }
    for (const p of waiting) {
      const key = idOf(p)
      const match = known.has(normalizeAcsId(key))
      // تشخيص (بلاغ لاما 2026-11-03 — القبول التلقائي ما اشتغل): المعرّفات بالكونسول بدون أسماء.
      console.info('[auto-admit]', { lobbyId: key, matched: match, knownCount: known.size })
      if (!match) continue
      autoAdmittingRef.current.add(key)
      call.lobby
        .admit(p.identifier)
        .then(() => onAutoAdmittedRef.current?.(p.displayName || 'عضو باللجنة'))
        .catch((err) => {
          console.info('[auto-admit] فشل القبول', err)
          autoAdmittingRef.current.delete(key)
        })
    }
  }, [meetingId])

  /** يشترك بأحداث مشارك بعيد (فيديو/مايك/تحدّث/اسم) ليُحدَّث العرض لحظيًا. */
  const watchParticipant = useCallback(
    (p: RemoteParticipant) => {
      p.on('isMutedChanged', refresh)
      p.on('isSpeakingChanged', refresh)
      p.on('displayNameChanged', refresh)
      p.on('videoStreamsUpdated', (e) => {
        e.added.forEach((s) => s.on('isAvailableChanged', refresh))
        refresh()
      })
      p.videoStreams.forEach((s) => s.on('isAvailableChanged', refresh))
    },
    [refresh],
  )

  /**
   * الانضمام. microsoftToken (اختياري) ⇒ دخول بحساب Microsoft حق الشركة،
   * وبدونه ⇒ ضيف. الباك-إند يقرر النوع النهائي ويرجعه بـidentity.
   */
  const join = useCallback(async (microsoftToken?: MicrosoftTeamsToken | null) => {
    if (callRef.current || joiningRef.current) return
    joiningRef.current = true
    setPhase('joining')
    setErrorMessage(null)
    try {
      const [sdk, common, joinInfo] = await Promise.all([
        import('@azure/communication-calling'),
        import('@azure/communication-common'),
        getTeamsCallToken(meetingId, microsoftToken),
      ])
      idOfRef.current = (p) => common.getIdentifierRawId(p.identifier)
      rawIdRef.current = common.getIdentifierRawId
      setIdentity(joinInfo.identity)
      identityRef.current = joinInfo.identity

      sdkRef.current = sdk
      const callClient = new sdk.CallClient()
      callClientRef.current = callClient
      let agent: CallAgentCommon
      // الانضمام الفعلي يتأخر لما بعد تجهيز الكاميرا (joinOptions) — نحفظه كدالة.
      let startCall: (options: JoinCallOptions) => CallCommon
      if (joinInfo.identity === 'teams_user') {
        // توكن مستخدم Teams صالح ساعة تقريبًا ⇒ تجديد تلقائي قبل انتهائه بتوكن
        // Microsoft صامت جديد (اجتماعات اللجان قد تطول عن ساعة).
        const credential = new common.AzureCommunicationTokenCredential({
          token: joinInfo.token,
          refreshProactively: true,
          tokenRefresher: async () => {
            const fresh = await getMicrosoftTeamsToken()
            if (!fresh) throw new Error('انتهت جلسة حساب Microsoft — أعد تسجيل الدخول')
            return (await getTeamsCallToken(meetingId, fresh)).token
          },
        })
        const teamsAgent = await callClient.createTeamsCallAgent(credential)
        agent = teamsAgent
        startCall = (options) => teamsAgent.join({ meetingLink: joinInfo.join_url }, options)
      } else {
        const guestAgent = await callClient.createCallAgent(new common.AzureCommunicationTokenCredential(joinInfo.token), {
          displayName: joinInfo.display_name,
        })
        agent = guestAgent
        startCall = (options) => guestAgent.join({ meetingLink: joinInfo.join_url }, options)
      }
      agentRef.current = agent

      const deviceManager = await callClient.getDeviceManager()
      deviceManagerRef.current = deviceManager
      await deviceManager.askDevicePermission({ audio: true, video: true })
      // تفضيلات الجهاز (شاشة فحص الأجهزة): الكاميرا/المايك/السماعة، وهل يدخل
      // والكاميرا/المايك شغالين.
      const prefs = getDevicePrefs()
      const [cameras, microphones, speakers] = await Promise.all([
        deviceManager.getCameras(),
        deviceManager.getMicrophones().catch(() => []),
        deviceManager.getSpeakers().catch(() => []),
      ])
      const mic = microphones.find((m) => m.id === prefs.microphoneId)
      if (mic) await deviceManager.selectMicrophone(mic).catch(() => {})
      const speaker = speakers.find((m) => m.id === prefs.speakerId)
      if (speaker) await deviceManager.selectSpeaker(speaker).catch(() => {})
      const camera = cameras.find((c) => c.id === prefs.cameraId) ?? cameras[0]
      const video = camera ? new sdk.LocalVideoStream(camera) : null
      localVideoRef.current = video
      setLocalVideo(video)
      const startWithVideo = !!video && prefs.cameraOn
      setCameraOn(startWithVideo)

      const joinOptions: JoinCallOptions = {
        audioOptions: { muted: !prefs.micOn },
        videoOptions: startWithVideo && video ? { localVideoStreams: [video] } : undefined,
      }
      const call = startCall(joinOptions)
      callRef.current = call

      call.on('stateChanged', () => {
        if (call.state === 'InLobby') setPhase('lobby')
        else if (call.state === 'Connected') {
          setPhase('connected')
          // منتظرين كانوا قبل دخولي (مثلًا أعضاء دخلوا قبل الرئيس) ⇒ نقبلهم الحين.
          refreshLobby()
          void autoAdmitKnownGuests()
        }
        else if (call.state === 'Disconnected') {
          const reason = call.callEndReason
          // 0 = إنهاء طبيعي (مغادرة/إنهاء الاجتماع). غير ذلك = رفض/خطأ.
          if (reason && reason.code !== 0) {
            setErrorMessage(`انتهى الاتصال (رمز ${reason.code}${reason.subCode ? `/${reason.subCode}` : ''})`)
            setPhase('error')
          } else {
            setPhase('ended')
          }
          callRef.current = null
        }
        refresh()
      })
      call.on('remoteParticipantsUpdated', (e) => {
        e.added.forEach(watchParticipant)
        refresh()
      })
      call.on('isMutedChanged', refresh)
      call.on('isScreenSharingOnChanged', refresh)
      call.lobby.on('lobbyParticipantsUpdated', () => {
        refreshLobby()
        void autoAdmitKnownGuests()
      })
      call.remoteParticipants.forEach(watchParticipant)
      refresh()
      refreshLobby()
      watchReactions(call, sdk)
      watchDiagnostics(call, sdk)
      joiningRef.current = false
    } catch (err) {
      joiningRef.current = false
      setErrorMessage(extractErrorMessage(err))
      setPhase('error')
      callRef.current = null
      agentRef.current?.dispose().catch(() => {})
      agentRef.current = null
    }
  }, [meetingId, refresh, refreshLobby, watchParticipant, autoAdmitKnownGuests])

  /** التفاعلات (👍❤️😂😮👏) — ميزة Teams نفسها، فتظهر للي بتطبيق Teams كمان. */
  function watchReactions(call: CallCommon, sdk: typeof import('@azure/communication-calling')) {
    try {
      call.feature(sdk.Features.Reaction).on('reaction', (e) => {
        const key = rawIdRef.current ? rawIdRef.current(e.identifier) : 'unknown'
        pushReaction(key, e.reactionMessage.reactionType)
      })
    } catch {
      /* التفاعلات غير مدعومة بهالاجتماع — نتجاهل */
    }
  }

  function pushReaction(key: string, type: Reaction) {
    const id = `${Date.now()}-${Math.random()}`
    setReactions((prev) => [...prev.slice(-20), { id, key, type }])
    setTimeout(() => setReactions((prev) => prev.filter((r) => r.id !== id)), 3500)
  }

  /** جودة الاتصال ومشاكل الأجهزة (UserFacingDiagnostics) — تنبيه قبل ما ينقطع. */
  function watchDiagnostics(call: CallCommon, sdk: typeof import('@azure/communication-calling')) {
    try {
      const diagnostics = call.feature(sdk.Features.UserFacingDiagnostics)
      const recomputeNetwork = () => {
        const latest = diagnostics.network.getLatest()
        if (latest.noNetwork?.value === true) return setNetworkQuality('offline')
        const values = [latest.networkReceiveQuality?.value, latest.networkSendQuality?.value, latest.networkReconnect?.value]
        if (values.includes(3)) setNetworkQuality('bad')
        else if (values.includes(2)) setNetworkQuality('poor')
        else setNetworkQuality('good')
      }
      diagnostics.network.on('diagnosticChanged', recomputeNetwork)
      const issueText: Record<string, string> = {
        microphoneNotFunctioning: 'الميكروفون لا يعمل',
        microphonePermissionDenied: 'لم يسمح المتصفح باستخدام الميكروفون',
        noMicrophoneDevicesEnumerated: 'لا يوجد ميكروفون متصل',
        cameraStartFailed: 'تعذّر تشغيل الكاميرا',
        cameraPermissionDenied: 'المتصفح ما سمح بالكاميرا',
        cameraFreeze: 'الكاميرا متجمّدة',
        speakingWhileMicrophoneIsMuted: 'أنت تتحدث والميكروفون مكتوم',
        noSpeakerDevicesEnumerated: 'لا توجد سماعة متصلة',
      }
      diagnostics.media.on('diagnosticChanged', () => {
        const latest = diagnostics.media.getLatest() as Record<string, { value: unknown } | undefined>
        setMediaIssues(
          Object.entries(issueText)
            .filter(([k]) => latest[k]?.value === true)
            .map(([, text]) => text),
        )
      })
    } catch {
      /* التشخيص غير مدعوم — نتجاهل */
    }
  }

  /**
   * تشغيل الترجمة النصية بلغة الكلام (افتراضي العربي السعودي). لو اللغة غير
   * مدعومة بهالاجتماع نرجع خطأ واضح بدل ما تطلع إنجليزي غلط.
   */
  const startCaptions = useCallback(async (language = 'ar-sa') => {
    const call = callRef.current
    const sdk = sdkRef.current
    // حارس: الغرفة تنادي هذي الدالة مع كل تحديث لين تشتغل — نمنع تشغيل متكرر،
    // ولو فشلت مرة (لغة غير مدعومة) ما نعيد المحاولة بشكل متواصل.
    if (!call || !sdk || captionsStartingRef.current) return
    captionsStartingRef.current = true
    setCaptionsError(null)
    try {
      const feature = call.feature(sdk.Features.Captions).captions
      if (feature.kind !== 'TeamsCaptions') {
        setCaptionsError('الترجمة النصية غير متاحة في هذا الاجتماع')
        return
      }
      const captions = feature as TeamsCaptions
      const supported = captions.supportedSpokenLanguages.map((l) => l.toLowerCase())
      const wanted = supported.includes(language.toLowerCase())
        ? language
        : supported.find((l) => l.startsWith('ar')) ?? null
      if (!wanted) {
        setCaptionsError('اللغة العربية غير مدعومة بالترجمة النصية هنا')
        console.info('[captions] اللغات المدعومة:', captions.supportedSpokenLanguages)
        return
      }
      if (!captionsHandlerRef.current) {
        const handler = (d: TeamsCaptionsInfo) => {
          const rawId = d.speaker.identifier && rawIdRef.current ? rawIdRef.current(d.speaker.identifier) : null
          const speakerName = d.speaker.displayName || 'مشارك'
          const lineId = `${rawId ?? speakerName}`
          const text = (d.spokenText || d.captionText || '').trim()
          if (!text) return
          setCaptionLines((prev) => {
            const withoutPartial = prev.filter((l) => !(l.id === lineId && !l.final))
            const next = [...withoutPartial, { id: d.resultType === 'Final' ? `${lineId}-${Date.now()}` : lineId, speakerName, text, final: d.resultType === 'Final' }]
            return next.slice(-4)
          })
          if (d.resultType === 'Final') {
            const spokenAt = new Date(d.timestamp ?? Date.now()).toISOString()
            onFinalCaptionRef.current?.({
              clientKey: `${spokenAt}|${rawId ?? speakerName}`,
              speakerRawId: rawId,
              speakerName,
              text,
              spokenAt,
              language: d.spokenLanguage || wanted,
            })
          }
        }
        captions.on('CaptionsReceived', handler)
        captionsHandlerRef.current = handler
      }
      captionsRef.current = captions
      if (!captions.isCaptionsFeatureActive) await captions.startCaptions({ spokenLanguage: wanted })
      else if (captions.activeSpokenLanguage?.toLowerCase() !== wanted.toLowerCase()) await captions.setSpokenLanguage(wanted)
      setCaptionsActive(true)
    } catch (err) {
      setCaptionsError(`تعذّر تشغيل الترجمة النصية: ${extractErrorMessage(err)}`)
    }
  }, [])

  const stopCaptions = useCallback(async () => {
    captionsStartingRef.current = false
    setCaptionsError(null)
    const captions = captionsRef.current
    if (captions && captionsHandlerRef.current) captions.off('CaptionsReceived', captionsHandlerRef.current)
    captionsHandlerRef.current = null
    captionsRef.current = null
    setCaptionsActive(false)
    setCaptionLines([])
    await captions?.stopCaptions().catch(() => {})
  }, [])

  /** إرسال تفاعل للكل (ويظهر فوق فيديوي فورًا). */
  const sendReaction = useCallback(async (type: Reaction) => {
    const call = callRef.current
    const sdk = sdkRef.current
    if (!call || !sdk) return
    pushReaction('local', type)
    await call.feature(sdk.Features.Reaction).sendReaction({ reactionType: type }).catch(() => {})
  }, [])

  /** الأجهزة المتاحة (لإعدادات الأجهزة داخل الاجتماع). */
  const listDevices = useCallback(async () => {
    const dm = deviceManagerRef.current
    if (!dm) return { cameras: [], microphones: [], speakers: [] }
    const [cameras, microphones, speakers] = await Promise.all([
      dm.getCameras(),
      dm.getMicrophones().catch(() => []),
      dm.getSpeakers().catch(() => []),
    ])
    const toOption = (d: { id: string; name: string }): DeviceOption => ({ id: d.id, name: d.name })
    return { cameras: cameras.map(toOption), microphones: microphones.map(toOption), speakers: speakers.map(toOption) }
  }, [])

  /** تبديل الأجهزة أثناء الاجتماع بدون خروج. */
  const switchDevices = useCallback(
    async (choice: { cameraId?: string | null; microphoneId?: string | null; speakerId?: string | null }) => {
      const dm = deviceManagerRef.current
      if (!dm) return
      if (choice.microphoneId) {
        const mic = (await dm.getMicrophones()).find((m) => m.id === choice.microphoneId)
        if (mic) await dm.selectMicrophone(mic).catch(() => {})
      }
      if (choice.speakerId) {
        const sp = (await dm.getSpeakers().catch(() => [])).find((m) => m.id === choice.speakerId)
        if (sp) await dm.selectSpeaker(sp).catch(() => {})
      }
      if (choice.cameraId && localVideoRef.current) {
        const cam = (await dm.getCameras()).find((c) => c.id === choice.cameraId)
        if (cam) await localVideoRef.current.switchSource(cam).catch(() => {})
      }
    },
    [],
  )

  /**
   * بدء الدخول حسب جلسة المنصة: دخل بحساب Microsoft ⇒ توكن Teams صامت (بهويته)،
   * وإلا ضيف. interactive=true فقط من ضغطة زر (يسمح بنافذة Microsoft لو انتهت
   * جلستها) — بدونه ننتقل لـneeds_signin بدل نافذة يحجبها المتصفح.
   */
  const start = useCallback(
    async (interactive = false) => {
      if (callRef.current || joiningRef.current) return
      if (useAuthStore.getState().authMethod !== 'microsoft') {
        await join(null)
        return
      }
      setPhase('joining')
      setErrorMessage(null)
      const token = await getMicrosoftTeamsToken(interactive).catch(() => null)
      if (!token) {
        setPhase('needs_signin')
        return
      }
      await join(token)
    },
    [join],
  )

  const leave = useCallback(async () => {
    const call = callRef.current
    callRef.current = null
    await call?.hangUp().catch(() => {})
    await agentRef.current?.dispose().catch(() => {})
    agentRef.current = null
    setPhase('ended')
  }, [])

  const toggleMic = useCallback(async () => {
    const call = callRef.current
    if (!call) return
    await (call.isMuted ? call.unmute() : call.mute()).catch(() => {})
  }, [])

  const toggleCamera = useCallback(async () => {
    const call = callRef.current
    const video = localVideoRef.current
    if (!call || !video) return
    try {
      if (call.localVideoStreams.some((s) => s.mediaStreamType === 'Video')) {
        await call.stopVideo(video)
        setCameraOn(false)
      } else {
        await call.startVideo(video)
        setCameraOn(true)
      }
    } catch {
      /* تجاهل: المتصفح رفض أو الكاميرا مستخدمة — الحالة تبقى كما هي */
    }
  }, [])

  const toggleScreenShare = useCallback(async () => {
    const call = callRef.current
    if (!call) return
    await (call.isScreenSharingOn ? call.stopScreenSharing() : call.startScreenSharing()).catch(() => {})
  }, [])

  /** قبول مشارك من الـLobby (للمنظّم/الرئيس الداخل بحساب Microsoft). key فارغ ⇒ قبول الكل. */
  const admit = useCallback(async (key?: string) => {
    const call = callRef.current
    const idOf = idOfRef.current
    if (!call || !idOf) return
    if (!key) {
      await call.lobby.admitAll()
      return
    }
    const target = call.lobby.participants.find((p) => idOf(p) === key)
    if (target) await call.lobby.admit(target.identifier)
  }, [])

  /** رفض منتظر من قاعة الانتظار (يطلع من الاجتماع). */
  const reject = useCallback(async (key: string) => {
    const call = callRef.current
    const idOf = idOfRef.current
    if (!call || !idOf) return
    const target = call.lobby.participants.find((p) => idOf(p) === key)
    if (target) await call.lobby.reject(target.identifier)
  }, [])

  // إغلاق الغرفة (unmount) ⇒ إنهاء المكالمة وتحرير الموارد حتى لا يبقى المستخدم
  // "داخل" اجتماع Teams بعد مغادرة الصفحة.
  useEffect(() => {
    return () => {
      callRef.current?.hangUp().catch(() => {})
      agentRef.current?.dispose().catch(() => {})
    }
  }, [])

  return {
    phase,
    errorMessage,
    participants,
    micMuted,
    cameraOn,
    screenSharing,
    localVideo,
    identity,
    lobbyParticipants,
    admit,
    reject,
    reactions,
    sendReaction,
    networkQuality,
    mediaIssues,
    listDevices,
    switchDevices,
    captionsActive,
    captionsError,
    captionLines,
    startCaptions,
    stopCaptions,
    start,
    join,
    leave,
    toggleMic,
    toggleCamera,
    toggleScreenShare,
  }
}

export type TeamsEmbeddedCall = ReturnType<typeof useTeamsEmbeddedCall>
