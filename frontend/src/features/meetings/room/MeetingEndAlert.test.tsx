import { act, fireEvent, render, screen } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import type { ReactNode } from 'react'
import { MeetingEndAlert } from './MeetingEndAlert'
import { formatMinutesLeft, meetingEndAlertInfo } from './meetingEndAlert'

const MIN = 60_000

// حركة الإخفاء (AnimatePresence) تكتمل بمؤقتات حقيقية فقط، فمع المؤقتات الوهمية يبقى
// العنصر المختفي بالصفحة. هنا يختفي فورًا — المختبَر هو منطق الظهور والإخفاء.
vi.mock('framer-motion', async (importOriginal) => ({
  ...(await importOriginal<typeof import('framer-motion')>()),
  AnimatePresence: ({ children }: { children: ReactNode }) => <>{children}</>,
}))

describe('meetingEndAlertInfo', () => {
  const end = Date.parse('2026-12-13T10:00:00Z')

  it('ما فيه تنبيه قبل آخر عشر دقائق ولا بعد النهاية', () => {
    expect(meetingEndAlertInfo(end, end - 10 * MIN - 1000)).toBeNull()
    expect(meetingEndAlertInfo(end, end)).toBeNull()
    expect(meetingEndAlertInfo(end, end + MIN)).toBeNull()
  })

  it('مرحلة العشر دقائق بين 10 و5، ومرحلة الخمس من 5 وأقل', () => {
    expect(meetingEndAlertInfo(end, end - 10 * MIN)).toEqual({ stage: 10, minutesLeft: 10 })
    expect(meetingEndAlertInfo(end, end - 7 * MIN)).toEqual({ stage: 10, minutesLeft: 7 })
    expect(meetingEndAlertInfo(end, end - 5 * MIN)).toEqual({ stage: 5, minutesLeft: 5 })
    expect(meetingEndAlertInfo(end, end - 20_000)).toEqual({ stage: 5, minutesLeft: 1 })
  })
})

describe('formatMinutesLeft', () => {
  it('صيغة عربية سليمة للعدد', () => {
    expect(formatMinutesLeft(1)).toBe('دقيقة واحدة')
    expect(formatMinutesLeft(2)).toBe('دقيقتان')
    expect(formatMinutesLeft(5)).toBe('5 دقائق')
    expect(formatMinutesLeft(10)).toBe('10 دقائق')
  })
})

describe('MeetingEndAlert', () => {
  const start = Date.parse('2026-12-13T09:00:00Z')
  const endIso = new Date(start + 12 * MIN).toISOString()

  beforeEach(() => {
    vi.useFakeTimers()
    vi.setSystemTime(start)
  })
  afterEach(() => vi.useRealTimers())

  function advance(ms: number) {
    act(() => {
      vi.advanceTimersByTime(ms)
    })
  }

  it('يظهر قبل النهاية بعشر دقائق ثم بخمس، مع زر التمديد لمن يملكه', () => {
    const onExtend = vi.fn()
    render(<MeetingEndAlert endAt={endIso} enabled canExtend onExtend={onExtend} />)
    advance(10)
    expect(screen.queryByRole('alert')).not.toBeInTheDocument()

    advance(2 * MIN)
    expect(screen.getByRole('alert')).toHaveTextContent('يتبقى على انتهاء الاجتماع 10 دقائق')
    fireEvent.click(screen.getByRole('button', { name: 'تمديد الاجتماع' }))
    expect(onExtend).toHaveBeenCalledTimes(1)
    advance(10)
    expect(screen.queryByRole('alert')).not.toBeInTheDocument()

    // إغلاق تنبيه العشر ما يمنع تنبيه الخمس.
    advance(5 * MIN)
    expect(screen.getByRole('alert')).toHaveTextContent('5 دقائق')
  })

  it('بدون صلاحية التمديد: تنبيه فقط بدون الزر', () => {
    render(<MeetingEndAlert endAt={endIso} enabled canExtend={false} onExtend={() => {}} />)
    advance(3 * MIN)
    expect(screen.getByRole('alert')).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'تمديد الاجتماع' })).not.toBeInTheDocument()
  })

  it('التمديد يصفّر التنبيه، ويرجع حسب الموعد الجديد', () => {
    const { rerender } = render(<MeetingEndAlert endAt={endIso} enabled canExtend onExtend={() => {}} />)
    advance(3 * MIN)
    expect(screen.getByRole('alert')).toBeInTheDocument()

    const extendedIso = new Date(start + 42 * MIN).toISOString()
    rerender(<MeetingEndAlert endAt={extendedIso} enabled canExtend onExtend={() => {}} />)
    advance(10)
    expect(screen.queryByRole('alert')).not.toBeInTheDocument()

    // الموعد الجديد بعد 42 دقيقة من البداية: تنبيه العشر دقائق عند الدقيقة 32.
    advance(29 * MIN - 10)
    expect(screen.getByRole('alert')).toHaveTextContent('يتبقى على انتهاء الاجتماع 10 دقائق')
  })

  it('ما يظهر لما الاجتماع منتهي (enabled=false)', () => {
    render(<MeetingEndAlert endAt={endIso} enabled={false} canExtend onExtend={() => {}} />)
    advance(5 * MIN)
    expect(screen.queryByRole('alert')).not.toBeInTheDocument()
  })
})
