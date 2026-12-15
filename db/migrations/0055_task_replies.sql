-- =====================================================================
-- 0055_task_replies.sql
-- محادثة المهمة (طلب صاحب المشروع 2026-12-13).
--
-- المتطلبات (مشروع "ادارة اللجان" — claude/task_chat_spec.md):
--   - محادثة بين طرف اللجنة (رئيسها وأمين سرها) والشخص المكلّف بالمهمة، بنفس
--     نمط محادثة إسناد القرارات في وحدة الحوكمة (g0004).
--   - المحادثة مربوطة بالشخص المكلّف، مو بالمهمة (قرار صاحب المشروع 2026-12-14):
--     لكل مكلّف محادثته في المهمة (assignee_user_id). إعادة الإسناد لشخص جديد
--     تبدأ محادثة نظيفة، ورجوع المهمة لنفس الشخص يرجّع محادثته القديمة.
--     الكتابة في محادثة المكلّف الحالي فقط (يُفحص هنا)، والمحادثات القديمة
--     للقراءة فقط: يشوفها الرئيس والأمين وصاحبها (يُفحص في الباك إند).
--   - الرد نص أو مرفق أو الاثنين (حتى 5 مرفقات — يُفحص في الباك إند).
--   - تعديل الرد وحذفه مثل الواتساب: صاحب الرد فقط (يُفحص في الباك إند)،
--     خلال 10 دقائق من إرساله (يُفحص هنا أيضًا). الحذف ناعم: الرد يظهر
--     "تم حذف هذا الرد" ويبقى في القاعدة للتدقيق.
--   - المهمة المكتملة: المحادثة للقراءة فقط (لا رد جديد ولا تعديل ولا حذف).
--   - باقي أعضاء اللجنة ما يشوفون المحادثة (يُفحص في الباك إند).
--
-- لماذا جداول مستقلة وليس document_links مثل مرفقات المهمة؟
--   مرفقات الردود جزء من المحادثة (مثل مرفقات التذاكر وإسناد القرارات)، فما
--   تظهر في مكتبة الوثائق ولا في البحث الذكي.
--
-- الأثر على البيانات القائمة: لا شيء — جداول جديدة فارغة، ولا يُعدَّل أي جدول
-- موجود. آمن للتطبيق قبل نشر الكود الجديد (النسخة الحالية لا تعرفها).
-- التشغيل مرتين: يفشل من أول CREATE TABLE بدون أي تغيير (معاملة واحدة).
-- =====================================================================

BEGIN;

-- 1) الردود ------------------------------------------------------------------
CREATE TABLE task_replies (
    reply_id    UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    task_id     UUID NOT NULL REFERENCES tasks (task_id) ON DELETE CASCADE,
    -- صاحب المحادثة: المكلّف بالمهمة وقت كتابة الرد (لازم يكون المكلّف الحالي عند الإدخال).
    assignee_user_id UUID NOT NULL REFERENCES users (user_id) ON DELETE RESTRICT,
    body        TEXT NULL,   -- فارغ مسموح إذا كان مع الرد مرفق واحد على الأقل (يُفحص عند نهاية المعاملة)
    author_id   UUID NOT NULL REFERENCES users (user_id) ON DELETE RESTRICT,
    created_at  TIMESTAMPTZ NOT NULL DEFAULT now(),
    edited_at   TIMESTAMPTZ NULL,   -- آخر تعديل (يضبطه الـ trigger)
    deleted_at  TIMESTAMPTZ NULL,   -- حذف ناعم (يضبطه الـ trigger)
    CONSTRAINT task_replies_body_chk CHECK (body IS NULL OR (length(btrim(body)) >= 1 AND length(body) <= 5000)),
    -- يسمح للمرفق بالإشارة للرد مع التأكد إنه من نفس المهمة (مفتاح مركّب في جدول المرفقات).
    CONSTRAINT uq_task_replies_in_task UNIQUE (reply_id, task_id)
);
CREATE INDEX ix_task_replies_thread ON task_replies (task_id, assignee_user_id, created_at);

COMMENT ON TABLE task_replies IS
    'محادثات المهمة بين رئيس اللجنة وأمين سرها والمكلّف بالمهمة — محادثة لكل مكلّف (0055) — حذف ناعم وتعديل خلال 10 دقائق';

-- 1.أ) رد جديد: المهمة موجودة وغير مكتملة، وفي محادثة المكلّف الحالي فقط.
CREATE OR REPLACE FUNCTION task_reply_insert_guard()
RETURNS trigger
LANGUAGE plpgsql
SET search_path = public, pg_temp
AS $$
DECLARE
    v_status task_status;
    v_deleted TIMESTAMPTZ;
    v_assignee UUID;
BEGIN
    SELECT status, deleted_at, assignee_user_id INTO v_status, v_deleted, v_assignee
    FROM tasks WHERE task_id = NEW.task_id;
    IF v_deleted IS NOT NULL THEN
        RAISE EXCEPTION USING ERRCODE = 'check_violation', MESSAGE = 'المهمة محذوفة';
    END IF;
    IF v_status = 'completed' THEN
        RAISE EXCEPTION USING ERRCODE = 'check_violation', MESSAGE = 'المهمة مكتملة، والمحادثة للقراءة فقط';
    END IF;
    IF NEW.assignee_user_id IS DISTINCT FROM v_assignee THEN
        RAISE EXCEPTION USING ERRCODE = 'check_violation', MESSAGE = 'المحادثة مع مكلّف سابق للقراءة فقط';
    END IF;
    NEW.edited_at := NULL;
    NEW.deleted_at := NULL;
    RETURN NEW;
END;
$$;

CREATE TRIGGER trg_task_reply_insert_guard
    BEFORE INSERT ON task_replies
    FOR EACH ROW EXECUTE FUNCTION task_reply_insert_guard();

-- 1.ب) التعديل: النص فقط، أو الحذف الناعم، خلال 10 دقائق، على رد غير محذوف،
-- والمهمة غير مكتملة، والمحادثة للمكلّف الحالي. الحذف الفعلي ممنوع دائمًا
-- (إلا مع حذف المهمة نفسها).
CREATE OR REPLACE FUNCTION task_reply_guard()
RETURNS trigger
LANGUAGE plpgsql
SET search_path = public, pg_temp
AS $$
DECLARE
    v_status task_status;
    v_assignee UUID;
BEGIN
    IF TG_OP = 'DELETE' THEN
        -- الحذف المتسلسل من حذف المهمة نهائيًا مسموح (المهام عادةً تُحذف حذفًا ناعمًا).
        IF NOT EXISTS (SELECT 1 FROM tasks WHERE task_id = OLD.task_id) THEN
            RETURN OLD;
        END IF;
        RAISE EXCEPTION USING ERRCODE = 'check_violation', MESSAGE = 'الرد لا يُحذف نهائيًا (الحذف من المنصة يخفيه فقط)';
    END IF;
    IF NEW.reply_id   IS DISTINCT FROM OLD.reply_id
       OR NEW.task_id    IS DISTINCT FROM OLD.task_id
       OR NEW.author_id  IS DISTINCT FROM OLD.author_id
       OR NEW.assignee_user_id IS DISTINCT FROM OLD.assignee_user_id
       OR NEW.created_at IS DISTINCT FROM OLD.created_at THEN
        RAISE EXCEPTION USING ERRCODE = 'check_violation', MESSAGE = 'لا يتغير في الرد إلا نصه';
    END IF;
    IF OLD.deleted_at IS NOT NULL THEN
        RAISE EXCEPTION USING ERRCODE = 'check_violation', MESSAGE = 'الرد محذوف ولا يُعدَّل';
    END IF;
    SELECT status, assignee_user_id INTO v_status, v_assignee FROM tasks WHERE task_id = OLD.task_id;
    IF v_status = 'completed' THEN
        RAISE EXCEPTION USING ERRCODE = 'check_violation', MESSAGE = 'المهمة مكتملة، والمحادثة للقراءة فقط';
    END IF;
    IF OLD.assignee_user_id IS DISTINCT FROM v_assignee THEN
        RAISE EXCEPTION USING ERRCODE = 'check_violation', MESSAGE = 'المحادثة مع مكلّف سابق للقراءة فقط';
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
        IF NEW.body IS NULL AND NOT EXISTS (
            SELECT 1 FROM task_reply_attachments a WHERE a.reply_id = NEW.reply_id
        ) THEN
            RAISE EXCEPTION USING ERRCODE = 'check_violation', MESSAGE = 'الرد يجب أن يحتوي نصًا أو مرفقًا';
        END IF;
        NEW.edited_at := now();
    ELSE
        NEW.edited_at := OLD.edited_at;
    END IF;
    RETURN NEW;
END;
$$;

-- 2) مرفقات الردود -----------------------------------------------------------
CREATE TABLE task_reply_attachments (
    attachment_id  UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    task_id        UUID NOT NULL,
    reply_id       UUID NOT NULL,
    file_name      VARCHAR(255) NOT NULL,
    mime_type      VARCHAR(150) NOT NULL,
    size_bytes     BIGINT NOT NULL,
    storage_path   VARCHAR(500) NOT NULL,
    uploaded_by    UUID NOT NULL REFERENCES users (user_id) ON DELETE RESTRICT,
    created_at     TIMESTAMPTZ NOT NULL DEFAULT now(),
    CONSTRAINT task_reply_attachments_size_chk CHECK (size_bytes > 0),
    CONSTRAINT task_reply_attachments_reply_fk FOREIGN KEY (reply_id, task_id)
        REFERENCES task_replies (reply_id, task_id) ON DELETE CASCADE,
    CONSTRAINT uq_task_reply_attachments_path UNIQUE (storage_path)
);
CREATE INDEX ix_task_reply_attachments_task ON task_reply_attachments (task_id);
CREATE INDEX ix_task_reply_attachments_reply ON task_reply_attachments (reply_id);

COMMENT ON TABLE task_reply_attachments IS
    'مرفقات ردود محادثة المهمة (0055) — ما تنعدّل ولا تنحذف، ولا تظهر في مكتبة الوثائق';

-- الـ trigger على الردود يُنشأ هنا (بعد جدول المرفقات اللي تقرأه دالته).
CREATE TRIGGER trg_task_reply_guard
    BEFORE UPDATE OR DELETE ON task_replies
    FOR EACH ROW EXECUTE FUNCTION task_reply_guard();

-- المرفقات ثابتة: لا تعديل، ولا حذف إلا المتسلسل من حذف الرد مع حذف المهمة نهائيًا.
CREATE OR REPLACE FUNCTION task_reply_attachment_guard()
RETURNS trigger
LANGUAGE plpgsql
SET search_path = public, pg_temp
AS $$
BEGIN
    IF TG_OP = 'DELETE' AND NOT EXISTS (SELECT 1 FROM tasks WHERE task_id = OLD.task_id) THEN
        RETURN OLD;
    END IF;
    RAISE EXCEPTION USING ERRCODE = 'check_violation', MESSAGE = 'مرفقات الردود لا تُعدَّل ولا تُحذف';
END;
$$;

CREATE TRIGGER trg_task_reply_attachment_guard
    BEFORE UPDATE OR DELETE ON task_reply_attachments
    FOR EACH ROW EXECUTE FUNCTION task_reply_attachment_guard();

-- 3) الرد لازم يكون فيه نص أو مرفق — يُفحص عند نهاية المعاملة (بعد ما تنحفظ مرفقاته).
CREATE OR REPLACE FUNCTION task_reply_not_empty()
RETURNS trigger
LANGUAGE plpgsql
SET search_path = public, pg_temp
AS $$
BEGIN
    IF NEW.body IS NULL AND NOT EXISTS (
        SELECT 1 FROM task_reply_attachments a WHERE a.reply_id = NEW.reply_id
    ) THEN
        RAISE EXCEPTION USING ERRCODE = 'check_violation', MESSAGE = 'الرد يجب أن يحتوي نصًا أو مرفقًا';
    END IF;
    RETURN NULL;
END;
$$;

CREATE CONSTRAINT TRIGGER trg_task_reply_not_empty
    AFTER INSERT ON task_replies
    DEFERRABLE INITIALLY DEFERRED
    FOR EACH ROW EXECUTE FUNCTION task_reply_not_empty();

-- 4) RLS: نفس نمط الجداول الجديدة (0047، 0049، 0051) — يمنع الوصول المباشر من
-- واجهة Supabase العامة؛ الخادم الخلفي يتصل بصلاحية مالك الجداول فلا يتأثر.
ALTER TABLE task_replies ENABLE ROW LEVEL SECURITY;
ALTER TABLE task_reply_attachments ENABLE ROW LEVEL SECURITY;

COMMIT;
