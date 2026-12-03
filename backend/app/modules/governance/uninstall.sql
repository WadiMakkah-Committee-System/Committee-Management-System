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

-- g0003 (إحالة القرارات) — ملفاتها في التخزين تُحذف يدويًا من مسار governance/referrals/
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
DELETE FROM notifications WHERE related_entity_type IN ('gov_task', 'gov_referral');

COMMIT;
