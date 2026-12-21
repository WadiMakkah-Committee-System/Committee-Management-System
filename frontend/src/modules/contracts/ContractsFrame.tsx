/**
 * الهدف:
 * عرض شاشات العقود داخل المنصة: القائمة الجانبية والشريط العلوي يبقيان في
 * مكانهما، وتطبيق العقود (مستودع مستقل، يُخدم على /contracts-app) في إطار يملأ
 * مساحة المحتوى.
 *
 * المسؤولية:
 * - المسار: /contracts/... هنا = /... داخل التطبيق، متزامنان في الاتجاهين، فيعمل
 *   الرجوع والتحديث ومشاركة الرابط كأي صفحة.
 * - البقاء مركّبًا: يركّبه AppShell خارج Outlet، فلا يُعاد تحميله مع كل تنقل
 *   داخل العقود. عند مغادرة العقود يحفظ التطبيق آخر تعديل ثم يُغلق الإطار.
 * - التفاعل مع الهيكل: تعتيم القائمة والشريط عند فتح نافذة في العقود، وإغلاق
 *   قوائم الشريط المنسدلة عند الضغط داخل الإطار.
 *
 * الرسائل بين الصفحتين موصوفة في src/platform/shell.ts بمستودع العقود. الجلسة
 * والوضع الداكن لا يمرّان من هنا: يقرؤهما التطبيق من localStorage مباشرة.
 */
import { useEffect, useRef, useState } from 'react'
import { useLocation, useNavigate } from 'react-router-dom'
import { fetchMe } from '@/api/users'
import wadiMakkahMark from '@/assets/wadi-makkah-mark.png'
import { ErrorState } from '@/components/ui/ErrorState'
import { PageSpinner } from '@/components/ui/Spinner'
import { notify } from '@/components/ui/Toast'
import { COMPANY_INFO } from '@/lib/companyInfo'
import { USER_GUIDE } from '@/lib/userGuide'
import { cn } from '@/lib/utils'
import { useAuthStore } from '@/store/authStore'

const PAGE = '/contracts'
const APP = '/contracts-app'

type FrameMessage =
  | { type: 'loaded' | 'press' | 'session-ended' }
  | { type: 'ready'; path: string }
  | { type: 'navigate'; path: string; replace: boolean }
  | { type: 'dialog'; open: boolean }
  | { type: 'left'; saved: boolean }

/** مسار الصفحة داخل تطبيق العقود، أو null إذا كان المستخدم في صفحة ثانية. */
function innerPath({ pathname, search, hash }: { pathname: string; search: string; hash: string }): string | null {
  if (pathname !== PAGE && !pathname.startsWith(`${PAGE}/`)) return null
  return (pathname.slice(PAGE.length) || '/') + search + hash
}

/** من المتصفح مباشرة: React قد يتأخر عنه عند تنقلات متتابعة، فنعيد للتطبيق صفحة غادرها. */
const currentPath = () => innerPath(window.location)

/** العكس: "/" داخل التطبيق هي /contracts نفسها. */
const outerPath = (path: string) => PAGE + path.replace(/^\/(?=$|[?#])/, '')

export function ContractsFrame() {
  const path = innerPath(useLocation())
  const navigate = useNavigate()
  const frame = useRef<HTMLIFrameElement>(null)
  /** الإطار المفتوح: رقمه، والمسار الذي بدأ منه. null = لم يُفتح أو أُغلق. */
  const [opened, setOpened] = useState<{ id: number; start: string } | null>(null)
  const [status, setStatus] = useState<'loading' | 'ready' | 'failed'>('loading')
  const [dialogOpen, setDialogOpen] = useState(false)
  /** آخر مسار نعرف أن التطبيق يعرضه — حتى لا نعيد إليه ما أرسله هو. */
  const shown = useRef<string | null>(null)
  const loaded = useRef(false)
  const failTimer = useRef<number | undefined>(undefined)

  const send = (message: object) =>
    frame.current?.contentWindow?.postMessage({ source: 'wadi-platform', ...message }, window.location.origin)

  const open = (start: string) => {
    window.clearTimeout(failTimer.current)
    loaded.current = false
    shown.current = start
    setStatus('loading')
    setDialogOpen(false)
    setOpened((previous) => ({ id: (previous?.id ?? 0) + 1, start }))
  }

  useEffect(() => {
    const current = currentPath()
    if (current === null) {
      if (!opened) return
      if (status === 'ready') send({ type: 'leave' })
      else setOpened(null)
    } else if (!opened) {
      open(current)
    } else if (status === 'ready' && current !== shown.current) {
      shown.current = current
      send({ type: 'open', path: current })
    }
  }, [path, opened, status])

  useEffect(() => {
    const onMessage = (event: MessageEvent) => {
      if (event.origin !== window.location.origin || event.source !== frame.current?.contentWindow) return
      const message = event.data as (FrameMessage & { source?: string }) | null
      if (message?.source !== 'wadi-contracts') return
      switch (message.type) {
        case 'loaded':
          loaded.current = true
          send({ type: 'company', company: { ...COMPANY_INFO, logo: wadiMakkahMark, guide: USER_GUIDE } })
          break
        case 'ready':
          shown.current = message.path
          setStatus('ready')
          break
        case 'navigate':
          shown.current = message.path
          if (currentPath() !== null) navigate(outerPath(message.path), { replace: message.replace })
          break
        case 'dialog':
          setDialogOpen(message.open)
          break
        case 'press':
          // الضغط داخل الإطار لا يصل لهذه الصفحة، والقوائم المنسدلة تُغلق بـmousedown.
          document.dispatchEvent(new MouseEvent('mousedown'))
          break
        case 'left':
          if (currentPath() !== null) break
          if (message.saved) setOpened(null)
          else notify('آخر تعديل في العقود لم يُحفظ. ارجع إلى «العقود» لإعادة المحاولة.', 'error')
          break
        case 'session-ended':
          // طلب بجلسة المنصة: إذا انتهت فعلًا يسجّل apiClient الخروج ويحوّل لصفحة الدخول.
          if (useAuthStore.getState().accessToken) void fetchMe().catch(() => {}).finally(() => setStatus('failed'))
          break
      }
    }
    window.addEventListener('message', onMessage)
    return () => window.removeEventListener('message', onMessage)
  }, [navigate])

  // العقود تُمرَّر داخل إطارها. نبقي مكان شريط تمرير الصفحة محجوزًا كبقية الصفحات،
  // وإلا تحركت القائمة الجانبية بعرضه عند فتح العقود.
  const active = path !== null
  useEffect(() => {
    if (!active) return
    const page = document.documentElement
    page.style.overflowY = 'scroll'
    return () => {
      page.style.removeProperty('overflow-y')
    }
  }, [active])

  if (!opened) return null

  return (
    <main className={cn('relative h-[calc(100svh-4rem)]', !active && 'hidden')}>
      {/* تعتيم بقية الصفحة مع نافذة العقود: فوق القائمة الجانبية (z-40)، والإطار فوقه. */}
      {active && dialogOpen && (
        <div aria-hidden className="fixed inset-0 z-[45] bg-[#0a1430]/45 backdrop-blur-[3px]" />
      )}
      {status === 'failed' ? (
        <div className="px-4 py-6 sm:px-6 lg:px-8">
          <ErrorState
            title="صفحة العقود غير متاحة الآن"
            description="بقية المنصة تعمل كالمعتاد. حاول بعد قليل."
            onRetry={() => open(path ?? '/')}
          />
        </div>
      ) : (
        <>
          {status === 'loading' && (
            <div className="absolute inset-0 px-4 py-6 sm:px-6 lg:px-8">
              <PageSpinner />
            </div>
          )}
          <iframe
            key={opened.id}
            ref={frame}
            title="العقود"
            src={APP + opened.start}
            onLoad={() => {
              // صفحة خطأ بدل التطبيق (الحاوية واقفة مثلًا): لا تصل منها رسالة loaded.
              failTimer.current = window.setTimeout(() => {
                if (!loaded.current) setStatus('failed')
              }, 1500)
            }}
            className={cn(
              'relative block h-full w-full border-0 transition-opacity duration-500',
              dialogOpen && 'z-50',
              status !== 'ready' && 'opacity-0',
            )}
          />
        </>
      )}
    </main>
  )
}
