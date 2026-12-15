/**
 * الهدف:
 * تعريف وحدة "الإسناد الحوكمي" في الواجهة (governance).
 *
 * المسؤولية:
 * - المرحلة 1: صفحة "مسارات الإسناد" تحت قسم "اللجان" لمن يملك gov.routes.manage.
 * - المرحلة 2: قسم "مهام الجهات" داخل صفحة المهام (فتحة tasks.list.top)، وصفحة
 *   تفاصيل مهمة الجهة /tasks/entity/:taskId، ونوع إشعار gov_task.
 * - إسناد القرارات (g0004 — يحل محل "إحالة القرار" المحذوفة):
 *   - تبويب "قرارات الاجتماعات" في صفحة القرارات (decisions.page).
 *   - قسم "القرارات المسندة" مضمّن أعلى صفحة القرارات (فتحة decisions.list.top —
 *     2026-12-08: كان تبويبًا مستقلًا standalone، تحوّل لفتحة Slot بنفس منطق
 *     tasks.list.top/EntityTasksSection بطلب لجين، حتى تصير صفحة القرارات
 *     بلا تبويب-تبديل منفصل لهذا الجزء، تمامًا كصفحة المهام).
 *   - لوحة "إسناد قرار / تعميم قرار" في صفحة القرار (decisions.detail.actions).
 *   - صفحة القرار المسند /decisions/assigned/:assignmentId.
 *   - نوعا إشعار: gov_decision_assignment و gov_decision_share.
 *
 * ملاحظة: كل محتوى الوحدة يُحمَّل عند الحاجة فقط (lazy)، ولا يعمل إلا إذا
 * كانت الوحدة مفعلة في الباك-إند (ENABLED_MODULES).
 */
import { lazy } from 'react'
import { CalendarClock, Forward, Megaphone, Route as RouteIcon, Users2 } from 'lucide-react'
import type { ModuleManifest } from '../registry'

export const GOV_MANAGE_ROUTES = 'gov.routes.manage'

const RoutingRulesPage = lazy(() =>
  import('./pages/RoutingRulesPage').then((m) => ({ default: m.RoutingRulesPage })),
)
const EntityTaskDetailPage = lazy(() =>
  import('./pages/EntityTaskDetailPage').then((m) => ({ default: m.EntityTaskDetailPage })),
)
const EntityTasksSection = lazy(() => import('./components/EntityTasksSection'))
const DecisionAssignPanel = lazy(() => import('./components/decisions/DecisionAssignPanel'))
const MeetingDecisionsTab = lazy(() => import('./pages/decisions/MeetingDecisionsTab'))
const AssignedDecisionsTab = lazy(() => import('./pages/decisions/AssignedDecisionsTab'))
const AssignmentDetailPage = lazy(() =>
  import('./pages/decisions/AssignmentDetailPage').then((m) => ({ default: m.AssignmentDetailPage })),
)

export const governanceModule: ModuleManifest = {
  key: 'governance',
  slots: {
    'tasks.list.top': EntityTasksSection,
    'decisions.list.top': AssignedDecisionsTab,
    'decisions.detail.actions': DecisionAssignPanel,
  },
  pageTabs: {
    'decisions.page': [
      // لأعضاء هيكل الحوكمة بس — غيرهم يشوف صفحة القرارات العادية (2026-12-15).
      {
        key: 'meetings',
        label: 'قرارات الاجتماعات',
        icon: CalendarClock,
        element: MeetingDecisionsTab,
        requiresFlag: 'governance_member',
      },
    ],
  },
  routes: [
    { path: '/committees/routing', element: RoutingRulesPage, anyPermission: [GOV_MANAGE_ROUTES] },
    // بلا صلاحية في الواجهة: الباك-إند يقرر الرؤية لكل عنصر (404 لغير المخوّل).
    { path: '/tasks/entity/:taskId', element: EntityTaskDetailPage },
    { path: '/decisions/assigned/:assignmentId', element: AssignmentDetailPage },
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
    gov_decision_assignment: {
      label: 'قرارات مسندة',
      icon: Forward,
      linkPath: (id) => `/decisions/assigned/${id}`,
    },
    gov_decision_share: { label: 'تعميم قرار', icon: Megaphone, linkPath: (id) => `/decisions/${id}` },
  },
}
