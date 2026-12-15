-- =====================================================================
-- g0005_task_reply_edit_delete.sql
-- الهدف: تعديل ردود "مهام الجهات" (gov_task_replies) وحذفها خلال مهلة
-- محدودة من إرسالها — طلب لجين 2026-12-13: "زي القرار بالضبط" (نفس
-- آلية ردود إسناد القرارات حرفيًا — راجعي g0004_decision_assignments.sql،
-- gov_dec_asg_reply_guard)، بدون أي مرفق إضافي بهذا التغيير (قرار لجين
-- صريح: "لا تحط مرفق، أنا ما أبغى مرفق لسه في المهام").
--
-- تعديل الرد وحذفه (حذف ناعم) خلال REPLY_EDIT_WINDOW_MINUTES (10 دقائق،
-- نفس قيمة القرارات) من إرساله، لصاحبه فقط. الحذف لا يمسح النص من
-- القاعدة (يبقى للتدقيق)، فقط يُخفيه عن الواجهة (deleted_at).
--
-- قواعد الأمان: إضافة فقط (أعمدة + trigger)، لا تعديل على جداول أخرى.
-- التشغيل مرتين آمن.
-- =====================================================================

BEGIN;

ALTER TABLE gov_task_replies
    ADD COLUMN IF NOT EXISTS edited_at  TIMESTAMPTZ NULL,
    ADD COLUMN IF NOT EXISTS deleted_at TIMESTAMPTZ NULL;

-- التعديل: النص فقط، أو الحذف الناعم، خلال 10 دقائق، وعلى رد غير محذوف.
-- الحذف الفعلي ممنوع دائمًا. نفس منطق gov_dec_asg_reply_guard بالضبط،
-- عدا فحص "نص أو مرفق" غير لازم هنا (body عمودها NOT NULL أصلًا —
-- لا ردود بمرفق فقط بمهام الجهات، بعكس القرارات).
CREATE OR REPLACE FUNCTION gov_task_reply_guard()
RETURNS trigger
LANGUAGE plpgsql
SET search_path = public, pg_temp
AS $$
BEGIN
    IF TG_OP = 'DELETE' THEN
        RAISE EXCEPTION USING ERRCODE = 'check_violation', MESSAGE = 'الرد لا يُحذف نهائيًا (الحذف من المنصة يخفيه فقط)';
    END IF;
    IF NEW.reply_id   IS DISTINCT FROM OLD.reply_id
       OR NEW.task_id    IS DISTINCT FROM OLD.task_id
       OR NEW.author_id  IS DISTINCT FROM OLD.author_id
       OR NEW.created_at IS DISTINCT FROM OLD.created_at THEN
        RAISE EXCEPTION USING ERRCODE = 'check_violation', MESSAGE = 'لا يتغير في الرد إلا نصه';
    END IF;
    IF OLD.deleted_at IS NOT NULL THEN
        RAISE EXCEPTION USING ERRCODE = 'check_violation', MESSAGE = 'الرد محذوف ولا يُعدَّل';
    END IF;
    IF now() > OLD.created_at + interval '10 minutes' THEN
        RAISE EXCEPTION USING ERRCODE = 'check_violation', MESSAGE = 'انتهت مهلة تعديل الرد أو حذفه (10 دقائق)';
    END IF;
    IF NEW.deleted_at IS NOT NULL THEN
        NEW.deleted_at := now();
        NEW.body := OLD.body;        -- الحذف ما يغيّر النص المحفوظ للتدقيق
        NEW.edited_at := OLD.edited_at;
        RETURN NEW;
    END IF;
    IF NEW.body IS DISTINCT FROM OLD.body THEN
        NEW.edited_at := now();
    ELSE
        NEW.edited_at := OLD.edited_at;
    END IF;
    RETURN NEW;
END;
$$;

DROP TRIGGER IF EXISTS trg_gov_task_reply_guard ON gov_task_replies;
CREATE TRIGGER trg_gov_task_reply_guard
    BEFORE UPDATE OR DELETE ON gov_task_replies
    FOR EACH ROW EXECUTE FUNCTION gov_task_reply_guard();

COMMIT;
