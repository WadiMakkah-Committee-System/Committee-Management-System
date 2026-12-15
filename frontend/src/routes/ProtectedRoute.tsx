import { Navigate, Outlet } from 'react-router-dom'
import { RoleSwitchPrompt } from '@/components/layout/RoleSwitchPrompt'
import { otherRolesGrantingAccess } from '@/lib/utils'
import { useAuthStore } from '@/store/authStore'

interface ProtectedRouteProps {
  /**
   * يكفي أن يملك المستخدم واحدة على الأقل من هذه الصلاحيات للوصول — نفس
   * منطق require_permission في الباك-إند (core/dependencies.py)، عشان
   * قيود الفرونت تطابق قيود الـ API الفعلية بدل افتراض قائمة أدوار ثابتة.
   * لا يوجد تجاوز تلقائي لـsuper_admin (قرار موثّق من صاحبة المشروع
   * 2026-08-27) — المسار الآمن الوحيد المتبقّي هو superAdminOnly أدناه.
   */
  anyPermission?: string[]
  /** يقيّد الوصول بدور الجذر (is_super_admin) فقط — لشاشات إدارة الأدوار نفسها. */
  superAdminOnly?: boolean
}

export function ProtectedRoute({ anyPermission, superAdminOnly }: ProtectedRouteProps = {}) {
  const accessToken = useAuthStore((s) => s.accessToken)
  const user = useAuthStore((s) => s.user)

  if (!accessToken) {
    return <Navigate to="/login" replace />
  }

  // حساب الضيف (migration 0047) لا يملك أي صفحة بالمنصة غير غرفة اجتماعه.
  if (user?.is_guest) {
    return <Navigate to="/guest-meeting" replace />
  }

  if (user) {
    const isSuperAdmin = !!user.role?.is_super_admin
    if (superAdminOnly && !isSuperAdmin) {
      // تعدد الأدوار (migration 0046): لو دور آخر من أدواره يفتح الصفحة،
      // نعرض زر التبديل إليه بدل التحويل بصمت.
      const candidates = otherRolesGrantingAccess(user, { superAdminOnly: true })
      if (candidates.length > 0) return <RoleSwitchPrompt currentRole={user.role} candidates={candidates} />
      return <Navigate to="/profile" replace />
    }
    // بلاغ لاما 2026-09-01: عضو لجنة (رئيس/عضو) قد يملك وصولًا فعليًا
    // لصفحة "اللجان المعتمدة" عبر عضوية اللجنة نفسها فقط، بدون أي صلاحية
    // committees.view على مستوى System Role (permissions العامة أدناه لا
    // تعكس هذا إطلاقًا) — راجعي has_committee_membership_access بـ
    // types/index.ts وcommittee_service.user_has_committee_role_view_access
    // بالباك-إند لتفاصيل الحساب الكامل.
    const hasCommitteeMembershipBypass =
      !!anyPermission?.includes('committees.view') && user.has_committee_membership_access
    // قرار توحيد سلوك القائمة الجانبية بين "اللجان" و"الاجتماعات"
    // (2026-09-01): نفس فكرة الالتفافة أعلاه بالضبط لمسار /meetings —
    // راجعي has_any_committee_membership بـtypes/index.ts وSidebar.tsx.
    const hasMeetingsMembershipBypass =
      !!anyPermission?.includes('meetings.view') && user.has_any_committee_membership
    // نفس المبدأ لمسار /decisions.
    // ومع وحدة الحوكمة (feature_flags.decisions_inbox): الجهة المستلمة للقرارات (أو من وصله قرار
    // مسند أو معمّم) تدخل صفحة القرارات — تفتح لها "القرارات المسندة" فقط، والخادم يفحص كل عنصر.
    const hasDecisionsMembershipBypass =
      !!anyPermission?.includes('decisions.view') &&
      (user.has_any_committee_membership || !!user.feature_flags?.decisions_inbox)
    // نفس المبدأ لمسار /tasks — عضو اللجنة (رئيس أو عادي) يملك وصولًا
    // فعليًا لمهامه على الأقل، حتى بدون tasks.view على مستوى System Role.
    // ومع وحدة الحوكمة (feature_flags.tasks_inbox — 2026-12-08): الجهة المستلمة للمهام (مثل
    // الرئيس التنفيذي) تدخل صفحة المهام — قائمة النواة ترجع فاضية لمن ما يملك عرضها، وقسم
    // "مهام الجهات" يعرض ما يخصه فقط (الخادم يفحص كل عنصر).
    const hasTasksMembershipBypass =
      !!anyPermission?.includes('tasks.view') &&
      (user.has_any_committee_membership || !!user.feature_flags?.tasks_inbox)
    // نفس المبدأ لمسار /minutes (طلب لاما 2026-09-08: قسم "المحاضر"
    // المستقل بالقائمة الجانبية) — راجعي نفس الملاحظة أعلاه وSidebar.tsx.
    const hasMinutesMembershipBypass =
      !!anyPermission?.includes('minutes.view') && user.has_any_committee_membership
    // بلاغ لجين 2026-11-01: على عكس الالتفافات أعلاه (عضوية مجردة بأي
    // لجنة)، هذي دقيقة — تتحقق فعليًا من committee.documents.view ضمن دور
    // اللجنة (راجعي has_committee_documents_view_access بـtypes/index.ts
    // وcommittee_service.user_has_committee_role_documents_view_access
    // بالباك-إند للتفصيل الكامل وسبب اختيار الفحص الدقيق هنا تحديدًا).
    const hasDocumentsMembershipBypass =
      !!anyPermission?.includes('documents.view') && user.has_committee_documents_view_access
    if (
      anyPermission &&
      !anyPermission.some((code) => user.permissions.includes(code)) &&
      !hasCommitteeMembershipBypass &&
      !hasMeetingsMembershipBypass &&
      !hasDecisionsMembershipBypass &&
      !hasTasksMembershipBypass &&
      !hasMinutesMembershipBypass &&
      !hasDocumentsMembershipBypass
    ) {
      // تعدد الأدوار (migration 0046): نفس فكرة superAdminOnly أعلاه — صفحة
      // (أو رابط إشعار) تتبع دورًا آخر من أدواره → زر تبديل بدل تحويل صامت.
      const candidates = otherRolesGrantingAccess(user, { anyPermission })
      if (candidates.length > 0) return <RoleSwitchPrompt currentRole={user.role} candidates={candidates} />
      return <Navigate to="/profile" replace />
    }
  }

  return <Outlet />
}
