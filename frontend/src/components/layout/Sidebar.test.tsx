import { render, screen } from '@testing-library/react'
import { MemoryRouter } from 'react-router-dom'
import { afterEach, describe, expect, it } from 'vitest'
import { useAuthStore } from '@/store/authStore'
import type { UserDetail } from '@/types'
import { Sidebar } from './Sidebar'

function renderSidebar(enabled_modules: string[], permissions: string[]) {
  useAuthStore.setState({ user: { permissions, enabled_modules } as unknown as UserDetail })
  render(
    <MemoryRouter>
      <Sidebar mobileOpen={false} onCloseMobile={() => {}} />
    </MemoryRouter>,
  )
}
const contracts = () => screen.queryByRole('link', { name: 'العقود' })

afterEach(() => useAuthStore.setState({ user: null }))

describe('Sidebar — زر العقود', () => {
  it('يظهر رابطًا كاملًا إلى /contracts/ بعد الوثائق', () => {
    renderSidebar(['contracts'], ['contracts.access', 'documents.view'])
    expect(contracts()).toHaveAttribute('href', '/contracts/')
    const labels = screen.getAllByRole('link').map((a) => a.textContent)
    expect(labels.indexOf('العقود')).toBe(labels.indexOf('الوثائق') + 1)
  })
  it('يختفي بدون صلاحية الدخول', () => {
    renderSidebar(['contracts'], ['documents.view'])
    expect(contracts()).toBeNull()
  })
  it('يختفي إذا كانت الوحدة موقوفة', () => {
    renderSidebar([], ['contracts.access'])
    expect(contracts()).toBeNull()
  })
  it('يبقي عناصر الوحدات داخل أقسامها', () => {
    renderSidebar(['governance', 'contracts'], ['gov.routes.manage'])
    expect(screen.getByRole('button', { name: 'اللجان' })).toBeInTheDocument()
  })
})
