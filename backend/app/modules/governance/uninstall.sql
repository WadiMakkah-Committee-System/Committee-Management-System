-- =====================================================================
-- governance / uninstall.sql — الإزالة الكاملة لوحدة الإسناد والإحالة الحوكمية.
--
-- ⚠️ لا تُشغَّل إلا بعد:
--   1) موافقة مكتوبة، 2) إيقاف الوحدة (حذفها من ENABLED_MODULES)،
--   3) نسخة احتياطية كاملة للقاعدة.
-- تحذف جداول الوحدة وصلاحياتها فقط؛ جداول النواة لا تُمس.
-- يُحدَّث هذا الملف مع كل مهاجرة جديدة للوحدة (بترتيب عكسي).
-- =====================================================================

BEGIN;

-- g0004 (إسناد القرارات وتعميمها) — ملفاتها في التخزين تُحذف يدويًا من مسار governance/decisions/
-- أولًا: سحب صلاحيات النواة اللي منحتها الوحدة فقط (المسجّلة في gov_core_grants).
DO $$
BEGIN
    IF to_regclass('public.gov_core_grants') IS NOT NULL THEN
        DELETE FROM role_permissions rp
        USING gov_core_grants g
        WHERE rp.role_id = g.role_id AND rp.permission_id = g.permission_id;
    END IF;
END
$$;
DROP TABLE IF EXISTS gov_core_grants;
DROP TABLE IF EXISTS gov_decision_shares;
DROP TABLE IF EXISTS gov_decision_assignment_events;
DROP TABLE IF EXISTS gov_decision_assignment_attachments;
DROP TABLE IF EXISTS gov_decision_assignment_replies;
DROP TABLE IF EXISTS gov_decision_assignments;
DROP FUNCTION IF EXISTS gov_dec_asg_check_insert();
DROP FUNCTION IF EXISTS gov_dec_asg_guard_update();
DROP FUNCTION IF EXISTS gov_dec_asg_reply_not_empty();
DROP FUNCTION IF EXISTS gov_dec_asg_reply_guard();
DROP FUNCTION IF EXISTS gov_decision_shares_check_insert();
DROP FUNCTION IF EXISTS gov_dec_block_change();
-- ملاحظة: 0054 (التاريخ الاختياري في جدول القرارات) من النواة ويبقى. القرارات
-- اللي انحفظت بدون تاريخ تبقى كما هي.

-- g0003 (إحالة القرارات — انشالت في g0004، والسطرين للخوادم اللي ما طبّقت g0004)
DROP TABLE IF EXISTS gov_referral_attachments;
DROP TABLE IF EXISTS gov_decision_referrals;

-- g0002 (مهام الجهات) — ملفاتها في التخزين تُحذف يدويًا من مسار governance/tasks/
DROP TABLE IF EXISTS gov_task_events;
DROP TABLE IF EXISTS gov_task_attachments;
DROP TABLE IF EXISTS gov_task_replies;
DROP TABLE IF EXISTS gov_entity_tasks;

-- g0001
DROP TABLE IF EXISTS gov_routing_rules;
DROP TABLE IF EXISTS gov_entities;

DELETE FROM role_permissions
WHERE permission_id IN (SELECT permission_id FROM permissions WHERE module_key = 'governance');
DELETE FROM permissions WHERE module_key = 'governance';
DELETE FROM notifications
WHERE related_entity_type IN ('gov_task', 'gov_referral', 'gov_decision_assignment', 'gov_decision_share');

COMMIT;
