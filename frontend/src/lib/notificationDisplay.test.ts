import { describe, expect, it } from 'vitest'
import { notificationEntityLabel, notificationIcon, notificationLinkPath } from './notificationDisplay'
import type { Notification } from '@/types'

describe('notificationLinkPath — التذاكر', () => {
  it('إشعار التذكرة يفتح صفحتها (نفس الرابط للطرفين)', () => {
    const notification = { related_entity_type: 'ticket', related_entity_id: 't-42' } as Notification
    expect(notificationLinkPath(notification)).toBe('/tickets/t-42')
  })
})

describe('أنواع إشعارات الوحدات (وحدة الحوكمة — المرحلة 2)', () => {
  const notification = { related_entity_type: 'gov_task', related_entity_id: 'g-7' } as unknown as Notification

  it('إشعار مهمة الجهة يفتح صفحتها', () => {
    expect(notificationLinkPath(notification)).toBe('/tasks/entity/g-7')
  })

  it('إشعار القرار المسند يفتح صفحة الإسناد (g0004)', () => {
    const assignment = { related_entity_type: 'gov_decision_assignment', related_entity_id: 'a-3' } as unknown as Notification
    expect(notificationLinkPath(assignment)).toBe('/decisions/assigned/a-3')
    expect(notificationEntityLabel('gov_decision_assignment')).toBe('قرارات مسندة')
  })

  it('إشعار تعميم القرار يفتح صفحة القرار نفسه', () => {
    const share = { related_entity_type: 'gov_decision_share', related_entity_id: 'd-9' } as unknown as Notification
    expect(notificationLinkPath(share)).toBe('/decisions/d-9')
    expect(notificationEntityLabel('gov_decision_share')).toBe('تعميم قرار')
  })

  it('إحالة القرار القديمة حُذفت (gov_referral) ⇐ بلا رابط', () => {
    const old = { related_entity_type: 'gov_referral', related_entity_id: 'r-3' } as unknown as Notification
    expect(notificationLinkPath(old)).toBeNull()
  })

  it('له اسم وأيقونة (لا ينكسر العرض)', () => {
    expect(notificationEntityLabel('gov_task')).toBe('مهام الجهات')
    expect(notificationIcon(notification)).toBeTruthy()
  })

  it('نوع غير معروف ⇐ بلا رابط وبلا اسم', () => {
    const unknown = { related_entity_type: 'xyz', related_entity_id: '1' } as unknown as Notification
    expect(notificationLinkPath(unknown)).toBeNull()
    expect(notificationEntityLabel('xyz')).toBe('')
  })
})
