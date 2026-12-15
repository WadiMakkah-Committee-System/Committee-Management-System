import { useState } from 'react'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { SignatureImageUpload } from './SignatureImageUpload'

const cleanSignatureImage = vi.fn<(file: File) => Promise<string>>()
vi.mock('@/api/userSignature', () => ({ cleanSignatureImage: (file: File) => cleanSignatureImage(file) }))

const CLEANED = 'data:image/png;base64,iVBORw0KGgo='

function Harness({ onChange }: { onChange: (v: string | null) => void }) {
  const [value, setValue] = useState<string | null>(null)
  return (
    <SignatureImageUpload
      value={value}
      onChange={(v) => {
        setValue(v)
        onChange(v)
      }}
    />
  )
}

function renderUpload(onChange = vi.fn()) {
  const client = new QueryClient({ defaultOptions: { mutations: { retry: false } } })
  render(
    <QueryClientProvider client={client}>
      <Harness onChange={onChange} />
    </QueryClientProvider>,
  )
  return onChange
}

describe('SignatureImageUpload', () => {
  beforeEach(() => {
    cleanSignatureImage.mockReset()
  })

  it('يرفع الصورة ويعرض التوقيع بعد إزالة الخلفية للمراجعة', async () => {
    cleanSignatureImage.mockResolvedValue(CLEANED)
    const onChange = renderUpload()
    const file = new File(['x'], 'توقيعي.jpg', { type: 'image/jpeg' })
    await userEvent.upload(screen.getByLabelText('اختيار صورة التوقيع'), file)

    const preview = await screen.findByRole('img', { name: 'معاينة التوقيع بعد إزالة الخلفية' })
    expect(preview).toHaveAttribute('src', CLEANED)
    expect(cleanSignatureImage).toHaveBeenCalledWith(file)
    expect(onChange).toHaveBeenLastCalledWith(CLEANED)
    expect(screen.getByRole('button', { name: 'اختيار صورة أخرى' })).toBeInTheDocument()
  })

  it('يعرض رسالة الخادم لو الصورة ما فيها توقيع واضح', async () => {
    cleanSignatureImage.mockImplementation(async () => {
      throw Object.assign(new Error('Request failed with status code 400'), {
        isAxiosError: true,
        response: { status: 400, data: { detail: 'لم يتم العثور على توقيع واضح في الصورة.' } },
      })
    })
    renderUpload()
    await userEvent.upload(
      screen.getByLabelText('اختيار صورة التوقيع'),
      new File(['x'], 'ورقة.png', { type: 'image/png' }),
    )
    expect(await screen.findByText('لم يتم العثور على توقيع واضح في الصورة.')).toBeInTheDocument()
  })

  it('يرفض الصيغة غير المدعومة بدون ما يرسلها للخادم', async () => {
    renderUpload()
    await userEvent.upload(
      screen.getByLabelText('اختيار صورة التوقيع'),
      new File(['x'], 'توقيع.gif', { type: 'image/gif' }),
      { applyAccept: false },
    )
    expect(screen.getByText('صيغة الصورة غير مدعومة. الصيغ المسموحة: PNG وJPG وWEBP.')).toBeInTheDocument()
    expect(cleanSignatureImage).not.toHaveBeenCalled()
  })
})
