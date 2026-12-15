import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import type { ReactNode } from 'react'
import { FilePreviewModal } from './FilePreviewModal'

function renderWithClient(ui: ReactNode) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  return render(<QueryClientProvider client={client}>{ui}</QueryClientProvider>)
}

describe('FilePreviewModal', () => {
  beforeEach(() => {
    // jsdom ما فيه روابط Blob.
    URL.createObjectURL = vi.fn(() => 'blob:preview')
    URL.revokeObjectURL = vi.fn()
  })
  afterEach(() => vi.restoreAllMocks())

  it('يعرض الصورة بعد جلبها، ويصحح نوعها لو رجع الخادم نوعًا عامًا', async () => {
    const fetchBlob = vi.fn(async () => new Blob(['x'], { type: 'application/octet-stream' }))
    renderWithClient(
      <FilePreviewModal open onClose={() => {}} fileName="لقطة.png" mimeType="image/png" fetchBlob={fetchBlob} />,
    )
    const img = await screen.findByRole('img', { name: 'لقطة.png' })
    expect(img).toHaveAttribute('src', 'blob:preview')
    expect(fetchBlob).toHaveBeenCalledTimes(1)
    const blob = vi.mocked(URL.createObjectURL).mock.calls[0][0] as Blob
    expect(blob.type).toBe('image/png')
  })

  it('النوع غير المدعوم: ما يجلب الملف أصلًا، ويعرض رسالة وزر التنزيل', async () => {
    const fetchBlob = vi.fn(async () => new Blob(['x']))
    const onDownload = vi.fn()
    renderWithClient(
      <FilePreviewModal open onClose={() => {}} fileName="خطة.docx" fetchBlob={fetchBlob} onDownload={onDownload} />,
    )
    expect(screen.getByText('لا يمكن عرض هذا النوع من الملفات داخل المنصة.')).toBeInTheDocument()
    expect(fetchBlob).not.toHaveBeenCalled()
    await userEvent.click(screen.getByRole('button', { name: 'تنزيل الملف' }))
    expect(onDownload).toHaveBeenCalled()
  })

  it('بدون صلاحية تنزيل (onDownload غير ممرر): ما يظهر زر التنزيل', async () => {
    renderWithClient(
      <FilePreviewModal
        open
        onClose={() => {}}
        fileName="لقطة.jpg"
        fetchBlob={async () => new Blob(['x'], { type: 'image/jpeg' })}
      />,
    )
    await screen.findByRole('img', { name: 'لقطة.jpg' })
    expect(screen.queryByRole('button', { name: /تنزيل/ })).not.toBeInTheDocument()
  })

  it('خطأ الخادم: يعرض رسالته مع إعادة المحاولة', async () => {
    const fetchBlob = vi
      .fn<() => Promise<Blob>>()
      .mockRejectedValueOnce({ isAxiosError: true, response: { status: 403, data: { detail: 'ليست لديك صلاحية' } } })
      .mockResolvedValueOnce(new Blob(['x'], { type: 'image/png' }))
    renderWithClient(<FilePreviewModal open onClose={() => {}} fileName="a.png" fetchBlob={fetchBlob} />)
    await userEvent.click(await screen.findByRole('button', { name: 'إعادة المحاولة' }))
    await waitFor(() => expect(screen.getByRole('img', { name: 'a.png' })).toBeInTheDocument())
    expect(fetchBlob).toHaveBeenCalledTimes(2)
  })
})
