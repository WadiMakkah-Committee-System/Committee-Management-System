-- =====================================================================
-- 0056_committee_request_department_review_enums.sql
-- رفع طلب تشكيل لجنة عن طريق مدير الإدارة (قرار 2026-12-23) — الجزء 1 من 2.
--
-- المتطلبات: مشروع "ادارة اللجان" — claude/committee_request_department_review_spec.md
--
-- التغييرات:
--   1) حالة جديدة لطلب التشكيل: department_review ("لدى مدير الإدارة").
--   2) قيمة جديدة بسجل التدقيق: forward (الآدمن أرسل الطلب للمكتب التنفيذي).
--
-- لماذا ملف مستقل وبدون BEGIN/COMMIT؟
--   PostgreSQL لا يسمح باستخدام قيمة enum جديدة داخل نفس المعاملة التي
--   أضافتها، والملف 0057 يستخدمها في القيود. لا يُشغَّل الملفان داخل معاملة
--   واحدة (psql --single-transaction): يُطبَّق 0056 ثم 0057.
--
-- الأثر على البيانات القائمة: لا شيء. آمن للتطبيق قبل نشر الكود الجديد.
-- التشغيل مرتين: آمن (IF NOT EXISTS).
-- =====================================================================

ALTER TYPE committee_request_status ADD VALUE IF NOT EXISTS 'department_review' BEFORE 'submitted';
ALTER TYPE audit_action ADD VALUE IF NOT EXISTS 'forward';
