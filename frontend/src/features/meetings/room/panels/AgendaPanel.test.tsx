import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { render, screen, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { describe, expect, it, vi } from 'vitest'
import { ToastProvider } from '@/components/ui/Toast'
import type { MeetingAgendaItem, MeetingAttachment } from '@/types'
import { presentableKind, type PresentControls } from '../presentable'
import { AgendaPanel } from './AgendaPanel'

const uploader = { user_id: 'u1', first_name: 'ريفان', last_name: 'المفرجي' } as MeetingAttachment['uploaded_by']

function file(id: string, name: string, mime: string, itemId: string | null = 'a1'): MeetingAttachment {
  return {
    document_id: id,
    kind: itemId ? 'agenda' : 'attachment',
    agenda_item_id: itemId,
    title: name,
    file_name: name,
    mime_type: mime,
    file_size_bytes: 2048,
    uploaded_by: uploader,
    linked_at: '2026-11-30T09:00:00Z',
  }
}

const item: MeetingAgendaItem = {
  agenda_item_id: 'a1',
  meeting_id: 'm1',
  title: 'البند الاول',
  description: null,
  sort_order: 0,
  created_at: '',
  updated_at: '',
}

/** يرسم اللوحة ومرفقات الاجتماع جاهزة بالكاش (بدون طلب للخادم). */
function renderPanel(attachments: MeetingAttachment[], present?: PresentControls) {
  const client = new QueryClient({ defaultOptions: { queries: { staleTime: Infinity, retry: false } } })
  client.setQueryData(['meetings', 'm1', 'attachments', 'all'], attachments)
  return render(
    <QueryClientProvider client={client}>
      <ToastProvider>
        <AgendaPanel
          meetingId="m1"
          agendaItems={[item]}
          discussingAgendaItemId={null}
          onStartDiscussing={() => {}}
          canManage
          present={present}
        />
      </ToastProvider>
    </QueryClientProvider>,
  )
}

describe('presentableKind', () => {
  it('يميّز PDF والصور وملفات Word/PowerPoint ويرفض البقية', () => {
    expect(presentableKind('خطة.PDF', 'application/octet-stream')).toBe('pdf')
    expect(presentableKind('بدون امتداد', 'application/pdf')).toBe('pdf')
    expect(presentableKind('صورة.jpeg', 'image/jpeg')).toBe('image')
    expect(presentableKind('عرض.pptx', null)).toBe('office')
    expect(presentableKind('تقرير.docx', null)).toBe('office')
    expect(presentableKind('أرقام.xlsx', null)).toBeNull()
    expect(presentableKind('ملفات.zip', null)).toBeNull()
  })
})

describe('AgendaPanel — ملفات البند', () => {
  const attachments = [
    file('d1', 'عرض الميزانية.pptx', 'application/vnd.openxmlformats-officedocument.presentationml.presentation'),
    file('d2', 'أرقام.xlsx', 'application/vnd.ms-excel'),
    file('d3', 'مرفق عام.pdf', 'application/pdf', null),
  ]

  it('تظهر ملفات البند تحته (ومرفقات الاجتماع العامة لا)', () => {
    renderPanel(attachments)
    expect(screen.getByText('عرض الميزانية.pptx')).toBeInTheDocument()
    expect(screen.getByText('أرقام.xlsx')).toBeInTheDocument()
    expect(screen.queryByText('مرفق عام.pdf')).not.toBeInTheDocument()
    // بدون أدوات العرض: الملفات للفتح فقط.
    expect(screen.queryByRole('button', { name: /اعرض/ })).not.toBeInTheDocument()
  })

  it('زر "اعرض" للملفات القابلة للعرض فقط، ويرسل الملف المختار', async () => {
    const onPresent = vi.fn(async () => true)
    renderPanel(attachments, {
      canPresent: true,
      presentingDocumentId: null,
      onPresent,
      onStopPresenting: async () => true,
    })
    const buttons = screen.getAllByRole('button', { name: /اعرض/ })
    expect(buttons).toHaveLength(1) // Excel ما يُعرض
    await userEvent.click(buttons[0])
    expect(onPresent).toHaveBeenCalledWith(attachments[0])
  })

  it('الملف المعروض الآن عليه "إنهاء" بدل "اعرض"', async () => {
    const onStopPresenting = vi.fn(async () => true)
    renderPanel(attachments, {
      canPresent: true,
      presentingDocumentId: 'd1',
      onPresent: async () => true,
      onStopPresenting,
    })
    const row = screen.getByText('عرض الميزانية.pptx').closest('li') as HTMLElement
    expect(within(row).getByText('معروض للحضور الآن')).toBeInTheDocument()
    await userEvent.click(within(row).getByRole('button', { name: /إنهاء/ }))
    expect(onStopPresenting).toHaveBeenCalledOnce()
  })

  it('العضو بدون صلاحية العرض يشوف الملفات بدون أزرار عرض', () => {
    renderPanel(attachments, {
      canPresent: false,
      presentingDocumentId: null,
      onPresent: async () => true,
      onStopPresenting: async () => true,
    })
    expect(screen.getByText('عرض الميزانية.pptx')).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: /اعرض/ })).not.toBeInTheDocument()
  })
})
