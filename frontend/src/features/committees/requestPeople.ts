import type { CommitteeFormationRequest } from '@/types'
import { roleLabel } from '@/lib/utils'

const fullName = (person: { first_name: string; last_name: string }) => `${person.first_name} ${person.last_name}`

/**
 * الهدف: الاسم المعروض كـ"مقدّم الطلب" (طلب صاحب المشروع 2026-12-23): الطلب
 * المرفوع عن طريق مدير الإدارة يظهر باسم المدير بعد ما يرسله، ومعه صاحب
 * الطلب الأصلي. وهو لدى الإدارة، أو طلب مباشر، يظهر باسم من أنشأه.
 * المخرجات: name، وonBehalfOf (صاحب الطلب الأصلي، أو null).
 * ملاحظة: الباك-إند لا يرسل forwarder لصاحب الطلب، فيبقى طلبه باسمه عنده.
 */
export function requestSubmitter(
  request: Pick<CommitteeFormationRequest, 'requester' | 'forwarder' | 'status'>,
): { name: string; onBehalfOf: string | null } {
  const requester = fullName(request.requester)
  const atDepartment = ['draft', 'returned', 'department_review'].includes(request.status)
  if (!request.forwarder || atDepartment) return { name: requester, onBehalfOf: null }
  return { name: fullName(request.forwarder), onBehalfOf: requester }
}

/** صفات التسلسل بأسماء الجهات (المكتب التنفيذي) بدل المسمى التفصيلي للدور. */
const STEP_ROLE_LABELS: Record<string, string> = {
  executive_office_manager: 'المكتب التنفيذي',
  executive_office_secretary: 'المكتب التنفيذي',
  executive_president: 'الرئيس التنفيذي',
}

/** صفة الفاعل بالعربي في تسلسل الطلب. الأدوار المخصصة أسماؤها عربية أصلًا. */
export function stepRoleLabel(roleName: string): string {
  return STEP_ROLE_LABELS[roleName] ?? roleLabel({ name: roleName })
}
