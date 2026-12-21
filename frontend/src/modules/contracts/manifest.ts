/**
 * الهدف:
 * تعريف وحدة "العقود" في الواجهة (contracts).
 *
 * المسؤولية: زر "العقود" في القائمة الجانبية، ومسار /contracts لمن يملك contracts.access.
 *
 * شاشات العقود نفسها ليست هنا: هي تطبيق مستقل بمستودعه يُخدم على /contracts-app
 * (راجعي frontend/nginx.conf)، ويعرضه ContractsFrame داخل هيكل المنصة.
 */
import { lazy } from 'react'
import { ScrollText } from 'lucide-react'
import type { ModuleManifest } from '../registry'

export const contractsModule: ModuleManifest = {
  key: 'contracts',
  slots: {},
  routes: [
    {
      path: '/contracts/*',
      element: lazy(() => import('./ContractsFrame').then((m) => ({ default: m.ContractsFrame }))),
      anyPermission: ['contracts.access'],
      fullPage: true,
    },
  ],
  navItems: [
    {
      afterLabel: 'الوثائق',
      label: 'العقود',
      path: '/contracts',
      icon: ScrollText,
      requiredPermission: ['contracts.access'],
    },
  ],
}
