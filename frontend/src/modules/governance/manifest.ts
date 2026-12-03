/**
 * الهدف:
 * تعريف وحدة "الإسناد والإحالة الحوكمية" في الواجهة (governance).
 *
 * المسؤولية:
 * - المرحلة 1: صفحة "مسارات الإسناد" تحت قسم "اللجان" لمن يملك gov.routes.manage.
 * - المرحلة 2: قسم "مهام الجهات" داخل صفحة المهام (فتحة tasks.list.top)، وصفحة
 *   تفاصيل مهمة الجهة /tasks/entity/:taskId، ونوع إشعار gov_task.
 * - المرحلة 3: لوحة "إحالة لجهة" في صفحة القرار (decisions.detail.actions)، وقسم
 *   "قرارات محالة" في صفحة القرارات (decisions.list.top)، وصفحة القرار المحال
 *   /decisions/referred/:referralId، ونوع إشعار gov_referral.
 *
 * ملاحظة: كل محتوى الوحدة يُحمَّل عند الحاجة فقط (lazy)، ولا يعمل إلا إذا
 * كانت الوحدة مفعلة في الباك-إند (ENABLED_MODULES).
 */
import { lazy } from 'react'
import { Forward, Route as RouteIcon, Users2 } from 'lucide-react'
import type { ModuleManifest } from '../registry'

export const GOV_MANAGE_ROUTES = 'gov.routes.manage'

const RoutingRulesPage = lazy(() =>
  import('./pages/RoutingRulesPage').then((m) => ({ default: m.RoutingRulesPage })),
)
const EntityTaskDetailPage = lazy(() =>
  import('./pages/EntityTaskDetailPage').then((m) => ({ default: m.EntityTaskDetailPage })),
)
const EntityTasksSection = lazy(() => import('./components/EntityTasksSection'))
const ReferredDecisionPage = lazy(() =>
  import('./pages/ReferredDecisionPage').then((m) => ({ default: m.ReferredDecisionPage })),
)
const DecisionReferralPanel = lazy(() => import('./components/DecisionReferralPanel'))
const ReferredDecisionsSection = lazy(() => import('./components/ReferredDecisionsSection'))

export const governanceModule: ModuleManifest = {
  key: 'governance',
  slots: {
    'tasks.list.top': EntityTasksSection,
    'decisions.detail.actions': DecisionReferralPanel,
    'decisions.list.top': ReferredDecisionsSection,
  },
  routes: [
    { path: '/committees/routing', element: RoutingRulesPage, anyPermission: [GOV_MANAGE_ROUTES] },
    // بلا صلاحية في الواجهة: الباك-إند يقرر الرؤية لكل مهمة (404 لغير المخوّل).
    { path: '/tasks/entity/:taskId', element: EntityTaskDetailPage },
    { path: '/decisions/referred/:referralId', element: ReferredDecisionPage },
  ],
  navItems: [
    {
      parentLabel: 'اللجان',
      label: 'مسارات الإسناد',
      path: '/committees/routing',
      icon: RouteIcon,
      requiredPermission: [GOV_MANAGE_ROUTES],
    },
  ],
  notificationTypes: {
    gov_task: { label: 'مهام الجهات', icon: Users2, linkPath: (id) => `/tasks/entity/${id}` },
    gov_referral: { label: 'قرارات محالة', icon: Forward, linkPath: (id) => `/decisions/referred/${id}` },
  },
}
