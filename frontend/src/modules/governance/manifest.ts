/**
 * الهدف:
 * تعريف وحدة "الإسناد والإحالة الحوكمية" في الواجهة (governance).
 *
 * المسؤولية:
 * - المرحلة 1: صفحة "مسارات الإسناد" تحت قسم "اللجان" لمن يملك gov.routes.manage.
 * - الفتحات (slots) تُضاف في المراحل 2 و3.
 *
 * ملاحظة: كل محتوى الوحدة يُحمَّل عند الحاجة فقط (lazy)، ولا يعمل إلا إذا
 * كانت الوحدة مفعلة في الباك-إند (ENABLED_MODULES).
 */
import { lazy } from 'react'
import { Route as RouteIcon } from 'lucide-react'
import type { ModuleManifest } from '../registry'

export const GOV_MANAGE_ROUTES = 'gov.routes.manage'

const RoutingRulesPage = lazy(() =>
  import('./pages/RoutingRulesPage').then((m) => ({ default: m.RoutingRulesPage })),
)

export const governanceModule: ModuleManifest = {
  key: 'governance',
  slots: {},
  routes: [{ path: '/committees/routing', element: RoutingRulesPage, anyPermission: [GOV_MANAGE_ROUTES] }],
  navItems: [
    {
      parentLabel: 'اللجان',
      label: 'مسارات الإسناد',
      path: '/committees/routing',
      icon: RouteIcon,
      requiredPermission: [GOV_MANAGE_ROUTES],
    },
  ],
}
