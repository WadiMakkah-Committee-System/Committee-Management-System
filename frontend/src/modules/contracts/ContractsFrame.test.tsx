import { act, render, screen, waitFor } from '@testing-library/react'
import { BrowserRouter, useNavigate, type NavigateFunction } from 'react-router-dom'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { ContractsFrame } from './ContractsFrame'

const frame = () => screen.queryByTitle<HTMLIFrameElement>('العقود')

/** رسالة من تطبيق العقود نفسه (event.source هو الإطار). */
async function fromContracts(message: object, source: MessageEventSource | null = frame()!.contentWindow) {
  await act(async () => {
    window.dispatchEvent(
      new MessageEvent('message', { data: { source: 'wadi-contracts', ...message }, origin: window.location.origin, source }),
    )
  })
}

/** يعرضه كما في AppShell: خارج الصفحات، فيبقى مركّبًا مع كل تنقل. */
function open(path: string) {
  window.history.pushState(null, '', path)
  let navigate!: NavigateFunction
  const Page = () => {
    navigate = useNavigate()
    return <ContractsFrame />
  }
  render(<Page />, { wrapper: BrowserRouter })
  const sent = vi.fn()
  if (frame()) vi.spyOn(frame()!.contentWindow!, 'postMessage').mockImplementation(sent)
  const address = () => window.location.pathname + window.location.search
  return { go: (to: string) => act(async () => navigate(to)), sent, address }
}

afterEach(() => vi.restoreAllMocks())

describe('ContractsFrame', () => {
  it('لا يفتح إطار العقود في بقية الصفحات', () => {
    open('/committees')
    expect(frame()).toBeNull()
  })

  it('يفتح الصفحة نفسها داخل التطبيق من الرابط المباشر', () => {
    open('/contracts/contracts/7/data?tab=1')
    expect(frame()).toHaveAttribute('src', '/contracts-app/contracts/7/data?tab=1')
  })

  it('يكتب تنقل العقود في عنوان المتصفح دون إعادة تحميل الإطار، ويرسل له الرجوع', async () => {
    const { sent, address } = open('/contracts')
    const element = frame()
    await fromContracts({ type: 'ready', path: '/' })
    await fromContracts({ type: 'navigate', path: '/contracts?status=draft', replace: false })
    expect(address()).toBe('/contracts/contracts?status=draft')
    expect(sent).not.toHaveBeenCalled()

    act(() => window.history.back())
    await waitFor(() => expect(address()).toBe('/contracts'))
    await waitFor(() => expect(sent).toHaveBeenCalled())
    expect(sent).toHaveBeenLastCalledWith({ source: 'wadi-platform', type: 'open', path: '/' }, window.location.origin)
    expect(frame()).toBe(element)
  })

  it('لا يعيد التطبيق إلى صفحة غادرها إذا تتابع التنقل', async () => {
    const { sent, address } = open('/contracts')
    await act(async () => {
      for (const message of [
        { type: 'navigate', path: '/reviewer', replace: true },
        { type: 'ready', path: '/reviewer' },
        { type: 'navigate', path: '/reviewer/contracts/7', replace: false },
      ])
        window.dispatchEvent(
          new MessageEvent('message', {
            data: { source: 'wadi-contracts', ...message },
            origin: window.location.origin,
            source: frame()!.contentWindow,
          }),
        )
    })
    expect(address()).toBe('/contracts/reviewer/contracts/7')
    expect(sent).not.toHaveBeenCalled()
  })

  it('عند المغادرة يطلب الحفظ، ولا يغلق الإطار إلا بعد نجاحه', async () => {
    const { go, sent } = open('/contracts')
    await fromContracts({ type: 'ready', path: '/' })
    await go('/committees')
    expect(sent).toHaveBeenLastCalledWith({ source: 'wadi-platform', type: 'leave' }, window.location.origin)
    await fromContracts({ type: 'left', saved: false })
    expect(frame()).not.toBeNull()
    await fromContracts({ type: 'left', saved: true })
    expect(frame()).toBeNull()
  })

  it('يغلق القوائم المنسدلة في الشريط عند الضغط داخل العقود', async () => {
    open('/contracts')
    const closed = vi.fn()
    document.addEventListener('mousedown', closed, { once: true })
    await fromContracts({ type: 'press' })
    expect(closed).toHaveBeenCalled()
  })

  it('يتجاهل رسائل أي صفحة غير إطار العقود', async () => {
    const { address } = open('/contracts')
    await fromContracts({ type: 'navigate', path: '/contracts', replace: false }, window)
    expect(address()).toBe('/contracts')
  })

  it('يعرض رسالة بدل الإطار إذا كانت الحاوية واقفة', async () => {
    vi.useFakeTimers({ toFake: ['setTimeout', 'clearTimeout'] })
    open('/contracts')
    act(() => {
      frame()!.dispatchEvent(new Event('load'))
      vi.advanceTimersByTime(2000)
    })
    vi.useRealTimers()
    await waitFor(() => expect(screen.getByText('صفحة العقود غير متاحة الآن')).toBeInTheDocument())
    expect(frame()).toBeNull()
  })
})
