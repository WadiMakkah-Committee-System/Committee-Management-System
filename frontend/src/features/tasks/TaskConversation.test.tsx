/**
 * اختبارات محادثة المهمة (0055 — 2026-12-13): العرض، والإرسال، وأزرار التعديل
 * والحذف ضمن المهلة فقط، والقراءة فقط بعد اكتمال المهمة.
 * طبقة الـAPI مُستبدلة (vi.mock) — منطق الخادم مُختبر في test_task_conversation.py.
 */
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { render, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { ToastProvider } from '@/components/ui/Toast'
import type { TaskConversation as Convo, TaskReply, TaskThread } from '@/types'
import { TaskConversation } from './TaskConversation'

const api = vi.hoisted(() => ({
  fetchTaskConversation: vi.fn<(taskId: string, assigneeId?: string | null) => Promise<Convo>>(),
  addTaskReply: vi.fn<(taskId: string, body: string, files: File[]) => Promise<Convo>>(),
  editTaskReply: vi.fn(),
  deleteTaskReply: vi.fn(),
  fetchTaskReplyAttachmentBlob: vi.fn(),
}))
vi.mock('@/api/tasks', () => api)

const TASK_ID = 'task-1'

function reply(overrides: Partial<TaskReply> = {}): TaskReply {
  return {
    reply_id: 'r1',
    body: 'يرجى رفع التقرير',
    author: { user_id: 'u1', full_name: 'سارة أحمد', role_label: 'رئيس اللجنة' },
    author_side: 'outgoing',
    attachments: [],
    is_edited: false,
    is_deleted: false,
    can_edit: false,
    editable_until: null,
    created_at: '2026-12-14T07:00:00Z',
    ...overrides,
  }
}

function thread(userId: string, name: string, isCurrent: boolean): TaskThread {
  return {
    assignee: { user_id: userId, full_name: name, role_label: isCurrent ? 'المكلّف بالمهمة' : 'المكلّف سابقًا' },
    is_current: isCurrent,
    reply_count: 0,
    last_reply_at: null,
  }
}

const CURRENT = thread('u2', 'خالد علي', true)

function convo(overrides: Partial<Convo> = {}): Convo {
  return {
    thread: CURRENT,
    threads: [CURRENT],
    replies: [],
    can_reply: true,
    read_only_reason: null,
    max_chars: 5000,
    max_files: 5,
    edit_window_minutes: 10,
    ...overrides,
  }
}

function renderChat() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } })
  render(
    <QueryClientProvider client={client}>
      <ToastProvider>
        <TaskConversation taskId={TASK_ID} />
      </ToastProvider>
    </QueryClientProvider>,
  )
}

describe('TaskConversation', () => {
  beforeEach(() => {
    Object.values(api).forEach((fn) => fn.mockReset())
  })

  it('يعرض الردود مع اسم الكاتب وصفته، والرد المحذوف بدون نصه', async () => {
    api.fetchTaskConversation.mockResolvedValue(
      convo({
        replies: [
          reply(),
          reply({
            reply_id: 'r2',
            body: null,
            is_deleted: true,
            author: { user_id: 'u2', full_name: 'خالد علي', role_label: 'المكلّف بالمهمة' },
            author_side: 'incoming',
          }),
        ],
      }),
    )
    renderChat()
    expect(await screen.findByText('يرجى رفع التقرير')).toBeInTheDocument()
    expect(screen.getByText('سارة أحمد · رئيس اللجنة')).toBeInTheDocument()
    expect(screen.getByText('تم حذف هذا الرد')).toBeInTheDocument()
    // رد غير قابل للتعديل: ما تظهر أزرار التعديل والحذف.
    expect(screen.queryByRole('button', { name: /تعديل/ })).not.toBeInTheDocument()
  })

  it('يرسل الرد ويفرّغ الحقل بعد النجاح', async () => {
    api.fetchTaskConversation.mockResolvedValue(convo())
    api.addTaskReply.mockResolvedValue(convo({ replies: [reply({ body: 'تم الإنجاز' })] }))
    renderChat()
    const field = await screen.findByLabelText('نص الرد')
    const sendButton = screen.getByRole('button', { name: 'إرسال' })
    expect(sendButton).toBeDisabled()

    await userEvent.type(field, '  تم الإنجاز ')
    await userEvent.click(sendButton)

    await waitFor(() => expect(api.addTaskReply).toHaveBeenCalledWith(TASK_ID, 'تم الإنجاز', []))
    expect(await screen.findByText('تم الإنجاز')).toBeInTheDocument()
    expect(field).toHaveValue('')
  })

  it('يظهر التعديل والحذف لصاحب الرد خلال المهلة فقط', async () => {
    const until = new Date(Date.now() + 5 * 60_000).toISOString()
    api.fetchTaskConversation.mockResolvedValue(
      convo({ replies: [reply({ can_edit: true, editable_until: until })] }),
    )
    renderChat()
    expect(await screen.findByRole('button', { name: /تعديل/ })).toBeInTheDocument()
    expect(screen.getByRole('button', { name: /حذف/ })).toBeInTheDocument()
  })

  it('المهمة المكتملة: لا يوجد حقل رد، ويظهر سبب القراءة فقط', async () => {
    api.fetchTaskConversation.mockResolvedValue(
      convo({ replies: [reply()], can_reply: false, read_only_reason: 'المهمة مكتملة، والمحادثة للقراءة فقط.' }),
    )
    renderChat()
    expect(await screen.findByText('المهمة مكتملة، والمحادثة للقراءة فقط.')).toBeInTheDocument()
    expect(screen.queryByLabelText('نص الرد')).not.toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'إرسال' })).not.toBeInTheDocument()
  })

  it('يعرض رسالة مع إعادة المحاولة لو فشل التحميل', async () => {
    api.fetchTaskConversation.mockRejectedValue(new Error('network'))
    renderChat()
    expect(await screen.findByText('تعذّر تحميل المحادثة.')).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'إعادة المحاولة' })).toBeInTheDocument()
  })

  it('الرئيس يتنقّل بين محادثة المكلّف الحالي ومحادثة مكلّف سابق (للقراءة فقط)', async () => {
    const former = thread('u3', 'محمد سعد', false)
    api.fetchTaskConversation.mockImplementation(async (_taskId, assigneeId) =>
      assigneeId === 'u3'
        ? convo({
            thread: former,
            threads: [CURRENT, former],
            replies: [reply({ body: 'رد قديم مع محمد' })],
            can_reply: false,
            read_only_reason: 'هذه محادثة مع مكلّف سابق، وهي للقراءة فقط.',
          })
        : convo({ threads: [CURRENT, former], replies: [reply({ body: 'رد مع خالد' })] }),
    )
    renderChat()
    expect(await screen.findByText('رد مع خالد')).toBeInTheDocument()
    const tabs = screen.getByRole('tablist', { name: 'محادثات المكلّفين' })
    expect(within(tabs).getByRole('tab', { name: /خالد علي/ })).toHaveAttribute('aria-selected', 'true')
    expect(screen.getByLabelText('نص الرد')).toBeInTheDocument()

    await userEvent.click(within(tabs).getByRole('tab', { name: /محمد سعد/ }))
    expect(await screen.findByText('رد قديم مع محمد')).toBeInTheDocument()
    expect(api.fetchTaskConversation).toHaveBeenLastCalledWith(TASK_ID, 'u3')
    expect(screen.getByText('هذه محادثة مع مكلّف سابق، وهي للقراءة فقط.')).toBeInTheDocument()
    expect(screen.queryByLabelText('نص الرد')).not.toBeInTheDocument()
  })

  it('محادثة واحدة: لا يظهر شريط التنقّل', async () => {
    api.fetchTaskConversation.mockResolvedValue(convo())
    renderChat()
    expect(await screen.findByLabelText('نص الرد')).toBeInTheDocument()
    expect(screen.queryByRole('tablist')).not.toBeInTheDocument()
  })
})
