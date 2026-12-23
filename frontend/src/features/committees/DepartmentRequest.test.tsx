import { beforeEach, describe, expect, it, vi } from 'vitest'
import { render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { MemoryRouter, Route, Routes } from 'react-router-dom'
import * as api from '@/api/committeeRequests'
import { ToastProvider } from '@/components/ui/Toast'
import { useAuthStore } from '@/store/authStore'
import type { CommitteeFormationRequest, UserDetail } from '@/types'
import { CommitteeRequestDetailPage } from './CommitteeRequestDetailPage'
import { CommitteeRequestFormModal } from './CommitteeRequestFormModal'

/**
 * واجهة رفع الطلب عن طريق مدير الإدارة (قرار 2026-12-23): أي أزرار تظهر لمن،
 * والملاحظة، والتسلسل، واختيار الإدارة. الـAPI وهمي هنا.
 */
vi.mock('@/api/committeeRequests')

const person = (id: string, first: string) => ({
  user_id: id,
  first_name: first,
  middle_name: '',
  last_name: 'الفقيه',
  email: `${id}@example.com`,
})

const base: CommitteeFormationRequest = {
  request_id: 'r1',
  committee_name: 'لجنة الجودة',
  statement: null,
  duration_type: 'temporary',
  start_date: '2027-01-01',
  end_date: '2027-06-01',
  status: 'department_review',
  requester: person('u1', 'محمد'),
  proposed_members: [{ ...person('u3', 'سارة'), job_title: null, department: null }],
  chair_user_id: 'u3',
  chair: person('u3', 'سارة'),
  secretary_user_id: null,
  secretary: null,
  committee_id: null,
  rejection_reason: null,
  return_reason: null,
  escalator: null,
  escalated_at: null,
  department: { dep_id: 'd1', name: 'تقنية المعلومات' },
  forwarder: null,
  forwarded_at: null,
  can_department_review: false,
  steps: null,
  created_at: '2026-12-23T10:00:00Z',
  updated_at: '2026-12-23T10:00:00Z',
}

function login(userId: string, permissions: string[]) {
  useAuthStore.setState({
    user: {
      user_id: userId,
      permissions,
      permission_scopes: Object.fromEntries(permissions.map((p) => [p, 'own'])),
    } as unknown as UserDetail,
  })
}

function wrap(ui: React.ReactNode) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  return render(
    <QueryClientProvider client={client}>
      <ToastProvider>{ui}</ToastProvider>
    </QueryClientProvider>,
  )
}

async function openPage(request: CommitteeFormationRequest) {
  vi.mocked(api.fetchCommitteeRequest).mockResolvedValue(request)
  wrap(
    <MemoryRouter initialEntries={['/committees/requests/r1']}>
      <Routes>
        <Route path="/committees/requests/:requestId" element={<CommitteeRequestDetailPage />} />
      </Routes>
    </MemoryRouter>,
  )
  await screen.findByRole('heading', { name: 'لجنة الجودة' })
}

const button = (name: string) => screen.queryByRole('button', { name })

beforeEach(() => {
  vi.resetAllMocks()
  vi.mocked(api.fetchCommitteeEligibleMembers).mockResolvedValue([])
})

describe('صفحة الطلب المرفوع عن طريق مدير الإدارة', () => {
  it('مدير الإدارة: يعدّل ويرجع ويرسل بملاحظة، ويشوف التسلسل', async () => {
    login('u2', ['committees.request.create', 'committees.request.department_review', 'committees.request.update'])
    vi.mocked(api.forwardCommitteeRequest).mockResolvedValue({ ...base, status: 'submitted' })
    await openPage({
      ...base,
      can_department_review: true,
      steps: [
        {
          step_id: 's1',
          action: 'sent_to_department',
          actor: person('u1', 'محمد'),
          actor_role_name: 'مستخدم نظام',
          note: 'يرجى قبول اللجنة',
          created_at: '2026-12-23T10:00:00Z',
        },
      ],
    })
    expect(screen.getByText('يرجى قبول اللجنة')).toBeInTheDocument()
    expect(button('تعديل')).toBeInTheDocument()
    expect(button('إرجاع لمقدّم الطلب')).toBeInTheDocument()

    await userEvent.click(button('إرسال للمكتب التنفيذي')!)
    await userEvent.type(await screen.findByLabelText('ملاحظة للمكتب التنفيذي (اختيارية)'), ' يرجى الاعتماد ')
    await userEvent.click(button('إرسال الطلب')!)
    await waitFor(() => expect(api.forwardCommitteeRequest).toHaveBeenCalledWith('r1', 'يرجى الاعتماد'))
  })

  it('مقدّم الطلب: بلا أزرار ولا تسلسل بعد الإرسال', async () => {
    login('u1', ['committees.request.propose'])
    await openPage(base)
    for (const name of ['تعديل', 'إرسال إلى مدير الإدارة', 'إرسال للمكتب التنفيذي', 'إرجاع لمقدّم الطلب']) {
      expect(button(name)).toBeNull()
    }
    expect(screen.queryByText('تسلسل الطلب والملاحظات')).toBeNull()
    expect(screen.getByText('لدى مدير الإدارة')).toBeInTheDocument()
  })

  it('مقدّم الطلب المُعاد: يشوف السبب ويعيد الإرسال لمدير الإدارة، حتى للجنة الدائمة', async () => {
    login('u1', ['committees.request.propose'])
    await openPage({ ...base, status: 'returned', return_reason: 'أضف عضوًا', duration_type: 'permanent' })
    expect(screen.getByText('أضف عضوًا')).toBeInTheDocument()
    expect(button('إرسال إلى مدير الإدارة')).toBeInTheDocument()
    expect(button('إنشاء اللجنة')).toBeNull()
  })

  it('مسودة مباشرة قديمة: دور "الرفع لمدير الإدارة" لا يرسلها', async () => {
    login('u1', ['committees.request.propose', 'committees.request.update'])
    await openPage({ ...base, status: 'draft', department: null })
    expect(button('إرسال الطلب')).toBeNull()
    expect(button('تعديل')).toBeNull()
  })

  it('المكتب التنفيذي: زر الإرجاع يوجّه لمدير الإدارة', async () => {
    login('u5', ['committees.request.view', 'committees.request.update', 'committees.request.escalate'])
    useAuthStore.setState((s) => ({
      user: { ...s.user!, permission_scopes: { 'committees.request.update': 'all' } },
    }))
    await openPage({ ...base, status: 'submitted' })
    expect(button('إرجاع لمدير الإدارة')).toBeInTheDocument()
    expect(button('رفع للرئيس التنفيذي')).toBeInTheDocument()
  })
})

describe('نموذج الطلب: الإدارة', () => {
  const open = (request: CommitteeFormationRequest | null, onSend = vi.fn()) => {
    wrap(
      <CommitteeRequestFormModal
        open
        viaDepartment
        request={request}
        onClose={vi.fn()}
        onSubmit={vi.fn()}
        onSubmitAndSend={onSend}
      />,
    )
    return onSend
  }

  it('أكثر من إدارة: الاختيار إلزامي، ويُرسل مع الملاحظة', async () => {
    vi.mocked(api.fetchMyRequestDepartments).mockResolvedValue([
      { dep_id: 'd1', name: 'تقنية المعلومات' },
      { dep_id: 'd2', name: 'القانونية' },
    ])
    const onSend = open({ ...base, status: 'draft', department: { dep_id: '', name: '' } })
    const select = await screen.findByLabelText(/يُرفع الطلب عن طريق مدير إدارة/)
    await userEvent.click(button('إرسال إلى مدير الإدارة')!)
    expect(await screen.findByText('يجب اختيار الإدارة')).toBeInTheDocument()
    expect(onSend).not.toHaveBeenCalled()

    await userEvent.selectOptions(select, 'd2')
    await userEvent.type(screen.getByLabelText('ملاحظة لمدير الإدارة (اختيارية)'), 'ملاحظة')
    await userEvent.click(button('إرسال إلى مدير الإدارة')!)
    await waitFor(() => expect(onSend).toHaveBeenCalledWith(expect.objectContaining({ dep_id: 'd2' }), 'ملاحظة'))
  })

  it('إدارة واحدة: تظهر بالاسم بلا اختيار', async () => {
    vi.mocked(api.fetchMyRequestDepartments).mockResolvedValue([{ dep_id: 'd1', name: 'تقنية المعلومات' }])
    open(null)
    expect(await screen.findByText('تقنية المعلومات')).toBeInTheDocument()
    expect(screen.queryByLabelText(/يُرفع الطلب عن طريق/)).toBeNull()
  })

  it('بلا إدارة: رسالة واضحة والإرسال معطّل', async () => {
    vi.mocked(api.fetchMyRequestDepartments).mockResolvedValue([])
    open(null)
    expect(await screen.findByText(/غير مرتبط بإدارة/)).toBeInTheDocument()
    expect(button('إرسال إلى مدير الإدارة')).toBeDisabled()
  })
})
