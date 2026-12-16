-- =====================================================================
-- g0006_task_events_reply_edit_delete_type.sql
-- الهدف: إصلاح خلل — تعديل/حذف رد مهمة الجهة (g0005، ميزة 2026-12-13)
-- يفشل دايمًا (IntegrityError ⇐ 400 "تعذّر تعديل الرد" / "تعذّر حذف الرد")
-- لأن task_services.edit_reply/delete_reply يسجّلان بمسار المهمة
-- (gov_task_events) حدثين جديدين: 'reply_edited' و'reply_deleted'،
-- بينما القيد gov_task_events_type_check (من g0002) ما يسمح إلا بـ
-- ('created', 'status_changed', 'replied', 'attachment_added') —
-- نفس الحدثين مضافين فعلًا بقيد إسناد القرارات المماثل (g0004)،
-- نُسيا هنا سهوًا. التشغيل مرتين آمن.
-- =====================================================================

BEGIN;

ALTER TABLE gov_task_events DROP CONSTRAINT IF EXISTS gov_task_events_type_check;

ALTER TABLE gov_task_events ADD CONSTRAINT gov_task_events_type_check
    CHECK (event_type IN ('created', 'status_changed', 'replied', 'attachment_added', 'reply_edited', 'reply_deleted'));

COMMIT;
