import { describe, expect, it } from 'vitest'
import type { CommitteeFormationRequest } from '@/types'
import { requestSubmitter, stepRoleLabel } from './requestPeople'

const person = (first_name: string) => ({
  user_id: first_name, first_name, middle_name: '', last_name: 'س', email: 'a@example.com',
})
const request = (status: CommitteeFormationRequest['status'], forwarded: boolean) => ({
  status,
  requester: person('ريفان'),
  forwarder: forwarded ? person('لجين') : null,
})

describe('requestSubmitter', () => {
  it('بعد إرسال مدير الإدارة: باسمه مع صاحب الطلب الأصلي', () => {
    for (const status of ['submitted', 'under_review', 'pending_approval', 'approved', 'rejected'] as const) {
      expect(requestSubmitter(request(status, true))).toEqual({ name: 'لجين س', onBehalfOf: 'ريفان س' })
    }
  })

  it('لدى الإدارة، أو معاد، أو طلب مباشر: باسم من أنشأه', () => {
    expect(requestSubmitter(request('department_review', true))).toEqual({ name: 'ريفان س', onBehalfOf: null })
    expect(requestSubmitter(request('returned', true))).toEqual({ name: 'ريفان س', onBehalfOf: null })
    expect(requestSubmitter(request('submitted', false))).toEqual({ name: 'ريفان س', onBehalfOf: null })
  })
})

describe('stepRoleLabel', () => {
  it('كل الأدوار النظامية بالعربي، والمخصصة كما هي', () => {
    expect(stepRoleLabel('admin')).toBe('مسؤول إدارة')
    expect(stepRoleLabel('executive_office_manager')).toBe('المكتب التنفيذي')
    expect(stepRoleLabel('executive_office_secretary')).toBe('المكتب التنفيذي')
    expect(stepRoleLabel('executive_president')).toBe('الرئيس التنفيذي')
    expect(stepRoleLabel('super_admin')).toBe('سوبر أدمن')
    expect(stepRoleLabel('مستخدم نظام')).toBe('مستخدم نظام')
  })
})
