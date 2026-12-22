-- =====================================================================
-- contracts / uninstall.sql — الإزالة الكاملة لوحدة العقود.
--
-- ⚠️ يحذف كل العقود والقوالب المضافة من المنصة. لا يُشغَّل إلا بعد:
--   1) موافقة مكتوبة، 2) إيقاف الوحدة (حذفها من ENABLED_MODULES)،
--   3) نسخة احتياطية كاملة للقاعدة.
-- يحذف جداول الوحدة وصلاحياتها فقط؛ جداول النواة لا تُمس.
-- يُحدَّث هذا الملف مع كل مهاجرة جديدة للوحدة (بترتيب عكسي).
-- =====================================================================

BEGIN;

-- c0002
DROP TABLE IF EXISTS ctr_templates;
DROP FUNCTION IF EXISTS ctr_templates_guard();

-- c0001
DROP TABLE IF EXISTS ctr_events;
DROP TABLE IF EXISTS ctr_versions;
DROP TABLE IF EXISTS ctr_decisions;
DROP TABLE IF EXISTS ctr_comment_replies;
DROP TABLE IF EXISTS ctr_comments;
DROP TABLE IF EXISTS ctr_clauses;
DROP TABLE IF EXISTS ctr_contracts;
DROP FUNCTION IF EXISTS ctr_block_change();
DROP FUNCTION IF EXISTS ctr_contracts_guard();
DROP SEQUENCE IF EXISTS ctr_reference_seq;

DELETE FROM role_permissions
WHERE permission_id IN (SELECT permission_id FROM permissions WHERE module_key = 'contracts');
DELETE FROM permissions WHERE module_key = 'contracts';

COMMIT;
