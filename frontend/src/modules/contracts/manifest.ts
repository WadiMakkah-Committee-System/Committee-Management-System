/**
 * الهدف:
 * تعريف وحدة "العقود" في الواجهة (contracts).
 *
 * المسؤولية: زر "العقود" في القائمة الجانبية لمن يملك contracts.access.
 *
 * شاشات العقود نفسها ليست هنا: هي تطبيق مستقل بمستودعه، يُخدم على /contracts
 * في النطاق نفسه (راجعي frontend/nginx.conf)، ويقرأ جلسة الدخول نفسها من
 * localStorage. لذلك الرابط خارجي (تحميل صفحة كاملة) وليس مسارًا في هذا التطبيق.
 */
import { ScrollText } from 'lucide-react'
import type { ModuleManifest } from '../registry'

export const contractsModule: ModuleManifest = {
  key: 'contracts',
  slots: {},
  navItems: [
    {
      afterLabel: 'الوثائق',
      label: 'العقود',
      path: '/contracts/',
      external: true,
      icon: ScrollText,
      requiredPermission: ['contracts.access'],
    },
  ],
}
