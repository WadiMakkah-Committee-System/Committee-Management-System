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

DROP TABLE IF EXISTS gov_routing_rules;
DROP TABLE IF EXISTS gov_entities;

DELETE FROM role_permissions
WHERE permission_id IN (SELECT permission_id FROM permissions WHERE module_key = 'governance');
DELETE FROM permissions WHERE module_key = 'governance';

COMMIT;
