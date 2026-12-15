import { describe, expect, it } from 'vitest'
import { filePreviewKind, filePreviewMediaType } from './filePreview'

describe('filePreviewKind', () => {
  it('يعرض PDF من الامتداد بأي حالة أحرف، أو من نوع MIME لو ما فيه امتداد', () => {
    expect(filePreviewKind('تقرير اللجنة.pdf')).toBe('pdf')
    expect(filePreviewKind('REPORT.PDF')).toBe('pdf')
    expect(filePreviewKind('محضر', 'application/pdf')).toBe('pdf')
  })

  it('يعرض الصور المسموحة فقط (نفس قائمة العرض للحضور بالخادم)', () => {
    for (const name of ['a.png', 'a.jpg', 'a.JPEG', 'a.gif', 'a.webp']) {
      expect(filePreviewKind(name)).toBe('image')
    }
  })

  it('ما يعرض SVG حتى لو أرسل المتصفح نوع صورة (قد يحتوي سكربت)', () => {
    expect(filePreviewKind('logo.svg', 'image/svg+xml')).toBeNull()
  })

  it('Word وExcel وPowerPoint تبقى تنزيل في هذي المرحلة', () => {
    expect(filePreviewKind('خطة.docx')).toBeNull()
    expect(filePreviewKind('ميزانية.xlsx')).toBeNull()
    expect(filePreviewKind('عرض.pptx')).toBeNull()
    expect(filePreviewKind('بدون امتداد')).toBeNull()
  })
})

describe('filePreviewMediaType', () => {
  it('يرجع النوع الصحيح للعرض حتى لو انحفظ نوع عام وقت الرفع', () => {
    expect(filePreviewMediaType('a.pdf', 'application/octet-stream')).toBe('application/pdf')
    expect(filePreviewMediaType('صورة.JPG', 'application/octet-stream')).toBe('image/jpeg')
    expect(filePreviewMediaType('a.webp')).toBe('image/webp')
  })

  it('null للأنواع اللي ما تُعرض', () => {
    expect(filePreviewMediaType('a.docx')).toBeNull()
  })
})
