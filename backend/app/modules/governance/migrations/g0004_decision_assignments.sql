-- =====================================================================
-- governance / g0004_decision_assignments.sql
-- وحدة الحوكمة — إسناد القرارات وتعميمها (2026-12-06).
-- مرجع المتطلبات: claude/decision_assignments_spec.md (مشروع "ادارة اللجان").
--
-- المحتوى:
--   0) شيل "إحالة القرار" (g0003) بقرار صاحبة المشروع 2026-12-06، بشرط أن
--      تكون جداولها فارغة. لو فيها أي صف: يتوقف الملف كاملًا ولا يتغير شيء.
--   1) gov_decision_assignments            — إسناد قرار معتمد من لجنته إلى جهة (له حالة).
--   2) gov_decision_assignment_replies     — المحادثة بين الطرفين.
--   3) gov_decision_assignment_attachments — مرفقات الإسناد والردود.
--   4) gov_decision_assignment_events      — مسار الإسناد (للتدقيق).
--   5) gov_decision_shares                 — "تعميم قرار" على أعضاء اللجنة (للاطلاع فقط).
--   6) gov_core_grants                     — صلاحيات نواة منحتها الوحدة (لإزالتها بدقة).
--   7) الصلاحيات الجديدة ومنحها.
--
-- استثناء موثّق من قاعدة "مهاجرات الوحدة إضافة فقط" (docs/modules/README.md):
--   الخطوة 0 تحذف جداول g0003 وصلاحيتها، بقرار صريح من صاحبة المشروع.
--
-- المتطلبات قبله: مهاجرات النواة حتى 0054، ثم g0001 (الجهات والمسارات).
-- g0002 وg0003 غير مطلوبتين (الخطوة 0 تتعامل مع غياب g0003).
-- التشغيل مرتين آمن.
-- =====================================================================

BEGIN;

-- 0) شيل إحالة القرار (g0003) -------------------------------------------
DO $$
DECLARE
    has_rows BOOLEAN := FALSE;
BEGIN
    -- استعلام ديناميكي: الجدول قد لا يكون موجودًا (تشغيل ثاني، أو خادم ما طبّق g0003)،
    -- وPL/pgSQL يحلّل اسم الجدول قبل فحص وجوده لو كان الاستعلام ثابتًا.
    IF to_regclass('public.gov_decision_referrals') IS NOT NULL THEN
        EXECUTE 'SELECT EXISTS (SELECT 1 FROM gov_decision_referrals)' INTO has_rows;
    END IF;
    IF has_rows THEN
        RAISE EXCEPTION
            'g0004: جدول gov_decision_referrals فيه بيانات. توقف الملف بدون أي تغيير — ارجعي لصاحبة المشروع قبل الحذف.';
    END IF;
END
$$;

DROP TABLE IF EXISTS gov_referral_attachments;
DROP TABLE IF EXISTS gov_decision_referrals;
DELETE FROM notifications WHERE related_entity_type = 'gov_referral';
-- منح الصلاحية في role_permissions يُحذف معها (ON DELETE CASCADE).
DELETE FROM permissions WHERE code = 'gov.decisions.refer';


-- دوال مشتركة -----------------------------------------------------------

-- منع التعديل والحذف: الردود والمرفقات والمسار والتعميم سجلات ثابتة.
CREATE OR REPLACE FUNCTION gov_dec_block_change()
RETURNS trigger
LANGUAGE plpgsql
SET search_path = public, pg_temp
AS $$
BEGIN
    RAISE EXCEPTION USING
        ERRCODE = 'check_violation',
        MESSAGE = format('%s: السجل ثابت ولا يُعدَّل ولا يُحذف', TG_TABLE_NAME);
END;
$$;


-- 1) الإسناد --------------------------------------------------------------
CREATE TABLE IF NOT EXISTS gov_decision_assignments (
    assignment_id   UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    decision_id     UUID NOT NULL REFERENCES decisions (decision_id)   ON DELETE RESTRICT,
    from_entity_id  UUID NOT NULL REFERENCES gov_entities (entity_id)  ON DELETE RESTRICT,
    to_entity_id    UUID NOT NULL REFERENCES gov_entities (entity_id)  ON DELETE RESTRICT,
    note            TEXT NULL,
    status          VARCHAR(20) NOT NULL DEFAULT 'todo',
    created_by      UUID NOT NULL REFERENCES users (user_id) ON DELETE RESTRICT,
    -- صفة المرسل في لجنته وقت الإرسال (مثل "أمين السر") — تُحفظ ولا تتغير لو تغيّر دوره بعدين.
    sender_role     VARCHAR(100) NULL,
    completed_at    TIMESTAMPTZ NULL,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at      TIMESTAMPTZ NOT NULL DEFAULT now(),
    CONSTRAINT gov_dec_asg_not_self     CHECK (from_entity_id <> to_entity_id),
    CONSTRAINT gov_dec_asg_status_check CHECK (status IN ('todo', 'in_progress', 'on_hold', 'completed')),
    -- "مكتملة" ⇔ لها تاريخ اكتمال (إعادة الفتح تفرّغه).
    CONSTRAINT gov_dec_asg_completed_at CHECK ((status = 'completed') = (completed_at IS NOT NULL)),
    CONSTRAINT gov_dec_asg_note_check   CHECK (note IS NULL OR (length(btrim(note)) >= 1 AND length(note) <= 2000)),
    -- نفس القرار لا يُسند لنفس الجهة مرتين (DEC-ASG-FR-025).
    CONSTRAINT uq_gov_dec_asg_once UNIQUE (decision_id, to_entity_id)
);
CREATE INDEX IF NOT EXISTS ix_gov_dec_asg_to     ON gov_decision_assignments (to_entity_id, created_at DESC);
CREATE INDEX IF NOT EXISTS ix_gov_dec_asg_from   ON gov_decision_assignments (from_entity_id, created_at DESC);
CREATE INDEX IF NOT EXISTS ix_gov_dec_asg_author ON gov_decision_assignments (created_by);

-- عند الإنشاء: القرار معتمد وغير محذوف، والجهة المُسنِدة هي لجنة القرار نفسها.
-- (المسار النشط وصلاحية المُسنِد تُفحص في الباك إند لأنها تتغير مع الوقت.)
CREATE OR REPLACE FUNCTION gov_dec_asg_check_insert()
RETURNS trigger
LANGUAGE plpgsql
SET search_path = public, pg_temp
AS $$
DECLARE
    d_committee UUID;
    d_status    TEXT;
    d_deleted   TIMESTAMPTZ;
    from_committee UUID;
BEGIN
    SELECT committee_id, status::text, deleted_at
      INTO d_committee, d_status, d_deleted
      FROM decisions WHERE decision_id = NEW.decision_id;
    IF d_status IS DISTINCT FROM 'approved' OR d_deleted IS NOT NULL THEN
        RAISE EXCEPTION USING ERRCODE = 'check_violation', MESSAGE = 'لا يُسند إلا قرار معتمد';
    END IF;
    SELECT committee_id INTO from_committee FROM gov_entities WHERE entity_id = NEW.from_entity_id;
    IF from_committee IS DISTINCT FROM d_committee THEN
        RAISE EXCEPTION USING ERRCODE = 'check_violation', MESSAGE = 'الجهة المُسنِدة يجب أن تكون لجنة القرار نفسها';
    END IF;
    RETURN NEW;
END;
$$;

-- عند التعديل: الحالة وتاريخ الاكتمال فقط يتغيران (الإسناد لا يُعدَّل بعد إرساله).
CREATE OR REPLACE FUNCTION gov_dec_asg_guard_update()
RETURNS trigger
LANGUAGE plpgsql
SET search_path = public, pg_temp
AS $$
BEGIN
    IF NEW.assignment_id  IS DISTINCT FROM OLD.assignment_id
       OR NEW.decision_id    IS DISTINCT FROM OLD.decision_id
       OR NEW.from_entity_id IS DISTINCT FROM OLD.from_entity_id
       OR NEW.to_entity_id   IS DISTINCT FROM OLD.to_entity_id
       OR NEW.note           IS DISTINCT FROM OLD.note
       OR NEW.created_by     IS DISTINCT FROM OLD.created_by
       OR NEW.sender_role    IS DISTINCT FROM OLD.sender_role
       OR NEW.created_at     IS DISTINCT FROM OLD.created_at THEN
        RAISE EXCEPTION USING ERRCODE = 'check_violation', MESSAGE = 'الإسناد لا يُعدَّل بعد إرساله (الحالة فقط)';
    END IF;
    NEW.updated_at := now();
    RETURN NEW;
END;
$$;

DROP TRIGGER IF EXISTS trg_gov_dec_asg_check_insert ON gov_decision_assignments;
CREATE TRIGGER trg_gov_dec_asg_check_insert
    BEFORE INSERT ON gov_decision_assignments
    FOR EACH ROW EXECUTE FUNCTION gov_dec_asg_check_insert();

DROP TRIGGER IF EXISTS trg_gov_dec_asg_guard_update ON gov_decision_assignments;
CREATE TRIGGER trg_gov_dec_asg_guard_update
    BEFORE UPDATE ON gov_decision_assignments
    FOR EACH ROW EXECUTE FUNCTION gov_dec_asg_guard_update();

DROP TRIGGER IF EXISTS trg_gov_dec_asg_no_delete ON gov_decision_assignments;
CREATE TRIGGER trg_gov_dec_asg_no_delete
    BEFORE DELETE ON gov_decision_assignments
    FOR EACH ROW EXECUTE FUNCTION gov_dec_block_change();


-- 2) المحادثة -------------------------------------------------------------
-- تعديل الرد وحذفه مثل الواتساب: خلال 10 دقائق من إرساله فقط (قرار صاحبة
-- المشروع 2026-12-06). "صاحب الرد فقط" يُفحص في الباك إند، والمهلة هنا أيضًا.
-- الحذف ناعم (deleted_at): الرد يظهر "تم حذف هذا الرد" ويختفي نصه ومرفقاته في
-- الواجهة، ويبقى في القاعدة للتدقيق. والنص قبل التعديل يُحفظ في مسار الإسناد.
CREATE TABLE IF NOT EXISTS gov_decision_assignment_replies (
    reply_id       UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    assignment_id  UUID NOT NULL REFERENCES gov_decision_assignments (assignment_id) ON DELETE CASCADE,
    body           TEXT NULL,   -- فارغ مسموح إذا كان مع الرد مرفق واحد على الأقل (يُفحص عند الحفظ)
    author_id      UUID NOT NULL REFERENCES users (user_id) ON DELETE RESTRICT,
    created_at     TIMESTAMPTZ NOT NULL DEFAULT now(),
    edited_at      TIMESTAMPTZ NULL,   -- آخر تعديل (يضبطه الـ trigger)
    deleted_at     TIMESTAMPTZ NULL,   -- حذف ناعم (يضبطه الـ trigger)
    CONSTRAINT gov_dec_asg_reply_body CHECK (body IS NULL OR (length(btrim(body)) >= 1 AND length(body) <= 5000)),
    -- يسمح للمرفق بالإشارة للرد مع التأكد إنه من نفس الإسناد (مفتاح مركّب في جدول المرفقات).
    CONSTRAINT uq_gov_dec_asg_reply_in_asg UNIQUE (reply_id, assignment_id)
);
CREATE INDEX IF NOT EXISTS ix_gov_dec_asg_replies ON gov_decision_assignment_replies (assignment_id, created_at);

-- التعديل: النص فقط، أو الحذف الناعم، خلال 10 دقائق، وعلى رد غير محذوف.
-- الحذف الفعلي ممنوع دائمًا.
CREATE OR REPLACE FUNCTION gov_dec_asg_reply_guard()
RETURNS trigger
LANGUAGE plpgsql
SET search_path = public, pg_temp
AS $$
BEGIN
    IF TG_OP = 'DELETE' THEN
        RAISE EXCEPTION USING ERRCODE = 'check_violation', MESSAGE = 'الرد لا يُحذف نهائيًا (الحذف من المنصة يخفيه فقط)';
    END IF;
    IF NEW.reply_id      IS DISTINCT FROM OLD.reply_id
       OR NEW.assignment_id IS DISTINCT FROM OLD.assignment_id
       OR NEW.author_id     IS DISTINCT FROM OLD.author_id
       OR NEW.created_at    IS DISTINCT FROM OLD.created_at THEN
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
        IF NEW.body IS NULL AND NOT EXISTS (
            SELECT 1 FROM gov_decision_assignment_attachments a WHERE a.reply_id = NEW.reply_id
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

DROP TRIGGER IF EXISTS trg_gov_dec_asg_replies_fixed ON gov_decision_assignment_replies;
DROP TRIGGER IF EXISTS trg_gov_dec_asg_reply_guard ON gov_decision_assignment_replies;
CREATE TRIGGER trg_gov_dec_asg_reply_guard
    BEFORE UPDATE OR DELETE ON gov_decision_assignment_replies
    FOR EACH ROW EXECUTE FUNCTION gov_dec_asg_reply_guard();


-- 3) المرفقات -------------------------------------------------------------
CREATE TABLE IF NOT EXISTS gov_decision_assignment_attachments (
    attachment_id  UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    assignment_id  UUID NOT NULL REFERENCES gov_decision_assignments (assignment_id) ON DELETE CASCADE,
    reply_id       UUID NULL,   -- فارغ = مرفق الإسناد نفسه، وإلا = مرفق رد في نفس الإسناد
    file_name      VARCHAR(255) NOT NULL,
    mime_type      VARCHAR(150) NOT NULL,
    size_bytes     BIGINT NOT NULL,
    -- غير فريد عمدًا: مرفق الإسناد الجماعي ملف واحد في التخزين يظهر في كل إسناداته.
    storage_path   VARCHAR(500) NOT NULL,
    uploaded_by    UUID NOT NULL REFERENCES users (user_id) ON DELETE RESTRICT,
    created_at     TIMESTAMPTZ NOT NULL DEFAULT now(),
    CONSTRAINT gov_dec_asg_att_size CHECK (size_bytes > 0),
    CONSTRAINT gov_dec_asg_att_reply_same_asg FOREIGN KEY (reply_id, assignment_id)
        REFERENCES gov_decision_assignment_replies (reply_id, assignment_id) ON DELETE CASCADE,
    CONSTRAINT uq_gov_dec_asg_att_path UNIQUE (assignment_id, storage_path)
);
CREATE INDEX IF NOT EXISTS ix_gov_dec_asg_att ON gov_decision_assignment_attachments (assignment_id);

DROP TRIGGER IF EXISTS trg_gov_dec_asg_att_fixed ON gov_decision_assignment_attachments;
CREATE TRIGGER trg_gov_dec_asg_att_fixed
    BEFORE UPDATE OR DELETE ON gov_decision_assignment_attachments
    FOR EACH ROW EXECUTE FUNCTION gov_dec_block_change();

-- الرد لازم يكون فيه نص أو مرفق — يُفحص عند نهاية المعاملة (بعد ما تنحفظ مرفقاته).
CREATE OR REPLACE FUNCTION gov_dec_asg_reply_not_empty()
RETURNS trigger
LANGUAGE plpgsql
SET search_path = public, pg_temp
AS $$
BEGIN
    IF NEW.body IS NULL AND NOT EXISTS (
        SELECT 1 FROM gov_decision_assignment_attachments a WHERE a.reply_id = NEW.reply_id
    ) THEN
        RAISE EXCEPTION USING ERRCODE = 'check_violation', MESSAGE = 'الرد يجب أن يحتوي نصًا أو مرفقًا';
    END IF;
    RETURN NULL;
END;
$$;

DROP TRIGGER IF EXISTS trg_gov_dec_asg_reply_not_empty ON gov_decision_assignment_replies;
CREATE CONSTRAINT TRIGGER trg_gov_dec_asg_reply_not_empty
    AFTER INSERT ON gov_decision_assignment_replies
    DEFERRABLE INITIALLY DEFERRED
    FOR EACH ROW EXECUTE FUNCTION gov_dec_asg_reply_not_empty();


-- 4) مسار الإسناد ---------------------------------------------------------
CREATE TABLE IF NOT EXISTS gov_decision_assignment_events (
    event_id       UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    assignment_id  UUID NOT NULL REFERENCES gov_decision_assignments (assignment_id) ON DELETE CASCADE,
    event_type     VARCHAR(30) NOT NULL,
    actor_id       UUID NULL REFERENCES users (user_id) ON DELETE SET NULL,
    details        JSONB NOT NULL DEFAULT '{}'::jsonb,
    created_at     TIMESTAMPTZ NOT NULL DEFAULT now(),
    -- reply_edited يحفظ النص القديم في details، وreply_deleted يحفظ رقم الرد (للتدقيق).
    CONSTRAINT gov_dec_asg_event_type_check
        CHECK (event_type IN ('created', 'status_changed', 'replied', 'reply_edited', 'reply_deleted', 'attachment_added'))
);
CREATE INDEX IF NOT EXISTS ix_gov_dec_asg_events ON gov_decision_assignment_events (assignment_id, created_at);

DROP TRIGGER IF EXISTS trg_gov_dec_asg_events_fixed ON gov_decision_assignment_events;
CREATE TRIGGER trg_gov_dec_asg_events_fixed
    BEFORE UPDATE OR DELETE ON gov_decision_assignment_events
    FOR EACH ROW EXECUTE FUNCTION gov_dec_block_change();


-- 5) تعميم قرار -----------------------------------------------------------
-- صف لكل عضو. "كل الأعضاء" = الأعضاء الحاليين وقت التعميم (DEC-ASG-FR-033).
CREATE TABLE IF NOT EXISTS gov_decision_shares (
    share_id     UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    decision_id  UUID NOT NULL REFERENCES decisions (decision_id) ON DELETE RESTRICT,
    user_id      UUID NOT NULL REFERENCES users (user_id) ON DELETE RESTRICT,
    shared_by    UUID NOT NULL REFERENCES users (user_id) ON DELETE RESTRICT,
    created_at   TIMESTAMPTZ NOT NULL DEFAULT now(),
    CONSTRAINT gov_decision_shares_not_self CHECK (user_id <> shared_by),
    CONSTRAINT uq_gov_decision_shares_once  UNIQUE (decision_id, user_id)
);
CREATE INDEX IF NOT EXISTS ix_gov_decision_shares_user ON gov_decision_shares (user_id, created_at DESC);

-- عند الإنشاء: القرار معتمد وغير محذوف، والمستلم عضو في لجنة القرار (أو رئيسها).
CREATE OR REPLACE FUNCTION gov_decision_shares_check_insert()
RETURNS trigger
LANGUAGE plpgsql
SET search_path = public, pg_temp
AS $$
DECLARE
    d_committee UUID;
    d_status    TEXT;
    d_deleted   TIMESTAMPTZ;
BEGIN
    SELECT committee_id, status::text, deleted_at
      INTO d_committee, d_status, d_deleted
      FROM decisions WHERE decision_id = NEW.decision_id;
    IF d_status IS DISTINCT FROM 'approved' OR d_deleted IS NOT NULL THEN
        RAISE EXCEPTION USING ERRCODE = 'check_violation', MESSAGE = 'لا يُعمَّم إلا قرار معتمد';
    END IF;
    IF NOT EXISTS (
        SELECT 1 FROM committee_members m WHERE m.committee_id = d_committee AND m.user_id = NEW.user_id
    ) AND NOT EXISTS (
        SELECT 1 FROM committees c WHERE c.committee_id = d_committee AND c.chair_user_id = NEW.user_id
    ) THEN
        RAISE EXCEPTION USING ERRCODE = 'check_violation', MESSAGE = 'التعميم لأعضاء لجنة القرار فقط';
    END IF;
    RETURN NEW;
END;
$$;

DROP TRIGGER IF EXISTS trg_gov_decision_shares_check_insert ON gov_decision_shares;
CREATE TRIGGER trg_gov_decision_shares_check_insert
    BEFORE INSERT ON gov_decision_shares
    FOR EACH ROW EXECUTE FUNCTION gov_decision_shares_check_insert();

DROP TRIGGER IF EXISTS trg_gov_decision_shares_fixed ON gov_decision_shares;
CREATE TRIGGER trg_gov_decision_shares_fixed
    BEFORE UPDATE OR DELETE ON gov_decision_shares
    FOR EACH ROW EXECUTE FUNCTION gov_dec_block_change();


-- 6) صلاحيات نواة منحتها الوحدة ------------------------------------------
-- يسجّل فقط المنح اللي أضافته الوحدة فعلًا (مو اللي كان موجود قبلها)، عشان
-- uninstall.sql يشيله بدقة. لو شاله مدير النظام من الشاشة، ينشال السطر هنا تلقائيًا.
CREATE TABLE IF NOT EXISTS gov_core_grants (
    role_id        UUID NOT NULL,
    permission_id  UUID NOT NULL,
    granted_at     TIMESTAMPTZ NOT NULL DEFAULT now(),
    PRIMARY KEY (role_id, permission_id),
    CONSTRAINT gov_core_grants_role_permission FOREIGN KEY (role_id, permission_id)
        REFERENCES role_permissions (role_id, permission_id) ON DELETE CASCADE
);


-- 7) الصلاحيات -----------------------------------------------------------
INSERT INTO permissions (code, category, label_ar, sort_order, kind, module_key) VALUES
    ('gov.decisions.assign',             'decisions', 'إسناد قرار لجهة',                    131, 'committee', 'governance'),
    ('gov.decisions.share_members',      'decisions', 'تعميم القرار على أعضاء اللجنة',      132, 'committee', 'governance'),
    ('gov.decisions.respond',            'decisions', 'الرد على القرار المسند ومتابعته',     133, 'committee', 'governance'),
    ('gov.decisions.department_respond', 'decisions', 'الرد على القرارات المسندة للإدارة', 134, 'system',    'governance')
ON CONFLICT (code) DO NOTHING;

-- رئيس اللجنة وأمين السر: الإسناد والتعميم والرد (قابل للتعديل من شاشة الأدوار).
INSERT INTO role_permissions (role_id, permission_id, scope)
SELECT r.role_id, p.permission_id, 'all'
FROM roles r
CROSS JOIN permissions p
WHERE r.committee_role_slug IN ('chair', 'secretary')
  AND p.code IN ('gov.decisions.assign', 'gov.decisions.share_members', 'gov.decisions.respond')
ON CONFLICT (role_id, permission_id) DO NOTHING;

-- "الرد على القرارات المسندة للإدارة" لا تُمنح لأحد افتراضيًا: اسم دور مدير
-- الإدارة يختلف بين البيئات ('admin' محليًا و'ادمن' بالإنتاج — راجعي 0019).
-- يمنحها مدير النظام لدور مدير الإدارة من شاشة الأدوار.

-- صلاحيات القرار في النواة لرئيس اللجنة وأمين السر (DEC-ASG-FR-003، "مع الوحدة فقط"):
-- المنح الجديد فقط يُسجَّل في gov_core_grants.
WITH granted AS (
    INSERT INTO role_permissions (role_id, permission_id, scope)
    SELECT r.role_id, p.permission_id, 'all'
    FROM roles r
    CROSS JOIN permissions p
    WHERE r.committee_role_slug IN ('chair', 'secretary')
      AND p.code IN ('decisions.create', 'decisions.approve', 'decisions.attachments.add')
    ON CONFLICT (role_id, permission_id) DO NOTHING
    RETURNING role_id, permission_id
)
INSERT INTO gov_core_grants (role_id, permission_id)
SELECT role_id, permission_id FROM granted
ON CONFLICT (role_id, permission_id) DO NOTHING;


-- 8) RLS (نفس نمط النواة والوحدة) ----------------------------------------
ALTER TABLE gov_decision_assignments            ENABLE ROW LEVEL SECURITY;
ALTER TABLE gov_decision_assignment_replies     ENABLE ROW LEVEL SECURITY;
ALTER TABLE gov_decision_assignment_attachments ENABLE ROW LEVEL SECURITY;
ALTER TABLE gov_decision_assignment_events      ENABLE ROW LEVEL SECURITY;
ALTER TABLE gov_decision_shares                 ENABLE ROW LEVEL SECURITY;
ALTER TABLE gov_core_grants                     ENABLE ROW LEVEL SECURITY;

COMMIT;
