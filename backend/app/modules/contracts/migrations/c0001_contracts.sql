-- =====================================================================
-- contracts / c0001_contracts.sql
-- وحدة العقود — الخطوة 1: الجداول والصلاحيات (2026-12-21).
-- المرجع: "خطة ربط منصة العقود بمنصة إدارة اللجان" — الخطة 5.
--
-- تُطبَّق فقط على خادم يريد الوحدة، وبعد كل مهاجرات النواة (db/migrations).
-- الإزالة الكاملة: uninstall.sql في نفس المجلد.
--
-- الجداول:
--   1) ctr_contracts        — العقد: حالته، صاحبه، إدارته، قالبه، وبيانات نموذجه.
--   2) ctr_clauses          — بنود العقد، ومعها تعديل المراجع على نص البند.
--   3) ctr_comments         — ملاحظات المراجع (على العقد كله أو على بند).
--   4) ctr_comment_replies  — ردود معدّ العقد على الملاحظات.
--   5) ctr_decisions        — قرار المراجعة (إعادة أو اعتماد)، واحد لكل جولة.
--   6) ctr_versions         — نسخة ثابتة من العقد عند كل رفع واعتماد.
--   7) ctr_events           — سجل العقد (من سوّى وش ومتى).
--   + أربع صلاحيات (module_key = 'contracts') ممنوحة لدور super_admin فقط؛
--     بقية الأدوار تُمنح من شاشة "الأدوار والصلاحيات".
--
-- قرارات:
--   - دورة العقد: مسودة ← قيد المراجعة ← (معاد ← قيد المراجعة...) أو معتمد.
--     يفرضها trigger هنا أيضًا، مو الخادم فقط. المعتمد نهائي.
--   - حقول النموذج (data) تبقى JSONB لأنها تختلف من قالب لقالب (حتى مئات الخانات
--     يعرّفها ملف القالب في الواجهة). ومثلها نتائج المراجعة الذكية (findings،
--     review_runs): مخرجات أداة تُستبدل كاملة مع كل حفظ.
--   - الحالة "approved" هنا تقابل "approved_demo" في واجهة العقود، والتحويل في الـ API.
--   - المراجع يقدر يعتمد عقدًا أنشأه (قرار صاحب المشروع 2026-12-21)، فلا قيد يمنعه.
--   - التوقيع الإلكتروني مرحلة ثانية وليس هنا.
--
-- قواعد الأمان:
--   - إضافة فقط: جداول جديدة وصفوف جديدة. لا تعديل ولا حذف لأي بيانات نواة.
--   - المفاتيح الأجنبية تتجه من جداول الوحدة إلى النواة فقط (لا العكس).
--   - IF NOT EXISTS / ON CONFLICT: تشغيل الملف مرتين آمن.
-- =====================================================================

BEGIN;

-- رقم متسلسل للأرقام المرجعية (قد تظهر فيه فجوات إذا أُلغيت عملية حفظ).
CREATE SEQUENCE IF NOT EXISTS ctr_reference_seq;

-- 1) العقود -------------------------------------------------------------
CREATE TABLE IF NOT EXISTS ctr_contracts (
    contract_id       UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    reference         VARCHAR(40)  NOT NULL UNIQUE,
    template_id       VARCHAR(100) NOT NULL,
    template_version  VARCHAR(60)  NOT NULL,
    category          VARCHAR(20)  NOT NULL,
    title             VARCHAR(500) NOT NULL DEFAULT '',
    status            VARCHAR(20)  NOT NULL DEFAULT 'draft',
    submission_round  INTEGER      NOT NULL DEFAULT 0,
    -- يزيد مع كل حفظ؛ يمنع حفظ نسخة قديمة فوق تعديل أحدث.
    version           INTEGER      NOT NULL DEFAULT 1,
    owner_id          UUID NOT NULL REFERENCES users (user_id)      ON DELETE RESTRICT,
    -- إدارة العقد وقت إنشائه: عليها يُحسب نطاق department و department_tree.
    -- فارغة لمن ليس له إدارة، فلا يراه إلا صاحبه ومن نطاقه all.
    department_id     UUID NULL     REFERENCES departments (dep_id) ON DELETE RESTRICT,
    data              JSONB        NOT NULL DEFAULT '{}'::jsonb,
    findings          JSONB        NOT NULL DEFAULT '[]'::jsonb,
    review_runs       JSONB        NOT NULL DEFAULT '[]'::jsonb,
    submitted_at      TIMESTAMPTZ NULL,
    created_at        TIMESTAMPTZ  NOT NULL DEFAULT now(),
    updated_at        TIMESTAMPTZ  NOT NULL DEFAULT now(),
    CONSTRAINT ctr_contracts_status_check
        CHECK (status IN ('draft', 'under_review', 'returned', 'approved')),
    CONSTRAINT ctr_contracts_category_check
        CHECK (category IN ('supply', 'lease', 'services', 'technology', 'engineering', 'operations', 'catering', 'company')),
    CONSTRAINT ctr_contracts_version_positive CHECK (version >= 1),
    CONSTRAINT ctr_contracts_json_shapes CHECK (
        jsonb_typeof(data) = 'object' AND jsonb_typeof(findings) = 'array' AND jsonb_typeof(review_runs) = 'array'
    ),
    -- المسودة لم تُرفع بعد؛ وكل حالة بعدها لها جولة ووقت رفع وعنوان.
    CONSTRAINT ctr_contracts_round_matches_status CHECK (
        (status = 'draft' AND submission_round = 0 AND submitted_at IS NULL) OR
        (status <> 'draft' AND submission_round >= 1 AND submitted_at IS NOT NULL AND length(btrim(title)) >= 1)
    )
);
CREATE INDEX IF NOT EXISTS ix_ctr_contracts_owner      ON ctr_contracts (owner_id, updated_at DESC);
CREATE INDEX IF NOT EXISTS ix_ctr_contracts_department ON ctr_contracts (department_id, updated_at DESC);
CREATE INDEX IF NOT EXISTS ix_ctr_contracts_status     ON ctr_contracts (status, updated_at DESC);

-- 2) البنود -------------------------------------------------------------
CREATE TABLE IF NOT EXISTS ctr_clauses (
    contract_id              UUID NOT NULL REFERENCES ctr_contracts (contract_id) ON DELETE CASCADE,
    -- معرّف البند كما في القالب، أو معرّف الشرط الخاص؛ فريد داخل العقد.
    clause_key               VARCHAR(100) NOT NULL,
    definition_key           VARCHAR(100) NULL,
    title                    TEXT         NOT NULL,
    kind                     VARCHAR(20)  NOT NULL,
    body                     TEXT         NOT NULL DEFAULT '',
    original_body            TEXT         NOT NULL DEFAULT '',
    selected_alternative_id  VARCHAR(100) NULL,
    position                 INTEGER      NOT NULL,
    -- للشرط الخاص: البند الذي يظهر بعده. بلا مفتاح أجنبي: إذا غاب البند يظهر الشرط آخر العقد.
    after_clause_key         VARCHAR(100) NULL,
    updated_at               TIMESTAMPTZ  NOT NULL DEFAULT now(),
    -- تعديل المراجع: نصه يحل محل نص البند، والسابق = النص قبل أول تعديل له.
    reviewer_body            TEXT        NULL,
    reviewer_previous_body   TEXT        NULL,
    reviewer_edited_at       TIMESTAMPTZ NULL,
    reviewer_round           INTEGER     NULL,
    reviewer_id              UUID        NULL REFERENCES users (user_id) ON DELETE RESTRICT,
    PRIMARY KEY (contract_id, clause_key),
    CONSTRAINT ctr_clauses_kind_check CHECK (kind IN ('locked', 'generated', 'editable', 'custom')),
    CONSTRAINT ctr_clauses_position_check CHECK (position >= 0),
    CONSTRAINT ctr_clauses_reviewer_edit_complete CHECK (
        num_nonnulls(reviewer_body, reviewer_previous_body, reviewer_edited_at, reviewer_round, reviewer_id) IN (0, 5)
    ),
    CONSTRAINT ctr_clauses_reviewer_body_not_blank CHECK (reviewer_body IS NULL OR length(btrim(reviewer_body)) >= 1)
);

-- 3) ملاحظات المراجع ----------------------------------------------------
CREATE TABLE IF NOT EXISTS ctr_comments (
    comment_id    UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    contract_id   UUID NOT NULL REFERENCES ctr_contracts (contract_id) ON DELETE CASCADE,
    scope         VARCHAR(10) NOT NULL,
    -- بلا مفتاح أجنبي للبند: حذف شرط خاص بعد إعادة العقد لا يحذف ملاحظة المراجع عليه.
    clause_key    VARCHAR(100) NULL,
    round         INTEGER     NOT NULL,
    body          TEXT        NOT NULL,
    author_id     UUID        NOT NULL REFERENCES users (user_id) ON DELETE RESTRICT,
    created_at    TIMESTAMPTZ NOT NULL DEFAULT now(),
    status        VARCHAR(10) NOT NULL DEFAULT 'open',
    addressed_at  TIMESTAMPTZ NULL,
    CONSTRAINT ctr_comments_scope_check CHECK (
        (scope = 'clause' AND clause_key IS NOT NULL) OR (scope = 'contract' AND clause_key IS NULL)
    ),
    CONSTRAINT ctr_comments_status_check CHECK (
        (status = 'open' AND addressed_at IS NULL) OR (status = 'addressed' AND addressed_at IS NOT NULL)
    ),
    CONSTRAINT ctr_comments_round_check CHECK (round >= 1),
    CONSTRAINT ctr_comments_body_check CHECK (length(btrim(body)) >= 1 AND length(body) <= 10000)
);
CREATE INDEX IF NOT EXISTS ix_ctr_comments_contract ON ctr_comments (contract_id, created_at);

-- 4) الردود -------------------------------------------------------------
CREATE TABLE IF NOT EXISTS ctr_comment_replies (
    reply_id    UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    comment_id  UUID NOT NULL REFERENCES ctr_comments (comment_id) ON DELETE CASCADE,
    body        TEXT NOT NULL,
    author_id   UUID NOT NULL REFERENCES users (user_id) ON DELETE RESTRICT,
    created_at  TIMESTAMPTZ NOT NULL DEFAULT now(),
    CONSTRAINT ctr_comment_replies_body_check CHECK (length(btrim(body)) >= 1 AND length(body) <= 10000)
);
CREATE INDEX IF NOT EXISTS ix_ctr_comment_replies_comment ON ctr_comment_replies (comment_id, created_at);

-- 5) القرارات -----------------------------------------------------------
CREATE TABLE IF NOT EXISTS ctr_decisions (
    decision_id                 UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    contract_id                 UUID NOT NULL REFERENCES ctr_contracts (contract_id) ON DELETE CASCADE,
    kind                        VARCHAR(10) NOT NULL,
    round                       INTEGER     NOT NULL,
    reason                      TEXT        NOT NULL DEFAULT '',
    -- عدد الملاحظات الذكية عالية الأولوية التي أقر المراجع بوجودها عند الاعتماد.
    acknowledged_high_findings  INTEGER     NOT NULL DEFAULT 0,
    author_id                   UUID        NOT NULL REFERENCES users (user_id) ON DELETE RESTRICT,
    created_at                  TIMESTAMPTZ NOT NULL DEFAULT now(),
    CONSTRAINT ctr_decisions_kind_check CHECK (kind IN ('returned', 'approved')),
    CONSTRAINT ctr_decisions_round_check CHECK (round >= 1),
    CONSTRAINT ctr_decisions_reason_check CHECK (length(reason) <= 10000),
    CONSTRAINT ctr_decisions_high_check CHECK (acknowledged_high_findings >= 0),
    CONSTRAINT uq_ctr_decisions_round UNIQUE (contract_id, round)
);

-- 6) النسخ الثابتة ------------------------------------------------------
CREATE TABLE IF NOT EXISTS ctr_versions (
    version_id   UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    contract_id  UUID NOT NULL REFERENCES ctr_contracts (contract_id) ON DELETE CASCADE,
    round        INTEGER     NOT NULL,
    reason       VARCHAR(10) NOT NULL,
    -- صورة كاملة من البيانات والبنود وقتها؛ JSONB عمدًا لأنها لا تتغير بعد الحفظ.
    data         JSONB       NOT NULL,
    clauses      JSONB       NOT NULL,
    created_at   TIMESTAMPTZ NOT NULL DEFAULT now(),
    CONSTRAINT ctr_versions_reason_check CHECK (reason IN ('submitted', 'approved')),
    CONSTRAINT ctr_versions_round_check CHECK (round >= 1),
    CONSTRAINT ctr_versions_json_shapes CHECK (jsonb_typeof(data) = 'object' AND jsonb_typeof(clauses) = 'array'),
    CONSTRAINT uq_ctr_versions_round_reason UNIQUE (contract_id, round, reason)
);

-- 7) سجل العقد ----------------------------------------------------------
CREATE TABLE IF NOT EXISTS ctr_events (
    event_id     UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    contract_id  UUID NOT NULL REFERENCES ctr_contracts (contract_id) ON DELETE CASCADE,
    event_type   VARCHAR(30) NOT NULL,
    message      TEXT        NOT NULL,
    actor_id     UUID        NOT NULL REFERENCES users (user_id) ON DELETE RESTRICT,
    created_at   TIMESTAMPTZ NOT NULL DEFAULT now(),
    CONSTRAINT ctr_events_type_check CHECK (event_type IN (
        'created', 'data_updated', 'submitted', 'resubmitted', 'reviewer_comment', 'reviewer_edit',
        'employee_reply', 'comment_addressed', 'decision_returned', 'decision_approved'
    ))
);
CREATE INDEX IF NOT EXISTS ix_ctr_events_contract ON ctr_events (contract_id, created_at);

-- 8) حماية دورة العقد والسجلات -------------------------------------------
CREATE OR REPLACE FUNCTION ctr_contracts_guard()
RETURNS trigger
LANGUAGE plpgsql
SET search_path = public, pg_temp
AS $$
BEGIN
    IF TG_OP = 'INSERT' THEN
        IF NEW.status <> 'draft' THEN
            RAISE EXCEPTION USING ERRCODE = 'check_violation', MESSAGE = 'العقد الجديد يبدأ مسودة';
        END IF;
        RETURN NEW;
    END IF;

    IF TG_OP = 'DELETE' THEN
        IF OLD.status <> 'draft' THEN
            RAISE EXCEPTION USING ERRCODE = 'check_violation', MESSAGE = 'لا يُحذف إلا العقد المسودة';
        END IF;
        RETURN OLD;
    END IF;

    IF OLD.status = 'approved' THEN
        RAISE EXCEPTION USING ERRCODE = 'check_violation', MESSAGE = 'العقد المعتمد نهائي ولا يُعدَّل';
    END IF;
    IF (NEW.contract_id, NEW.reference, NEW.template_id, NEW.template_version, NEW.owner_id, NEW.created_at)
       IS DISTINCT FROM
       (OLD.contract_id, OLD.reference, OLD.template_id, OLD.template_version, OLD.owner_id, OLD.created_at) THEN
        RAISE EXCEPTION USING ERRCODE = 'check_violation', MESSAGE = 'رقم العقد وقالبه وصاحبه لا تتغير';
    END IF;

    IF NEW.status = OLD.status THEN
        IF NEW.submission_round <> OLD.submission_round THEN
            RAISE EXCEPTION USING ERRCODE = 'check_violation', MESSAGE = 'جولة الرفع تتغير مع الرفع فقط';
        END IF;
        -- أثناء المراجعة لا تتغير بيانات النموذج (المراجع يعدّل نص البند فقط).
        IF OLD.status = 'under_review' AND (NEW.data, NEW.title) IS DISTINCT FROM (OLD.data, OLD.title) THEN
            RAISE EXCEPTION USING ERRCODE = 'check_violation', MESSAGE = 'لا تُعدَّل بيانات العقد أثناء المراجعة';
        END IF;
    ELSIF OLD.status IN ('draft', 'returned') AND NEW.status = 'under_review' THEN
        IF NEW.submission_round <> OLD.submission_round + 1 THEN
            RAISE EXCEPTION USING ERRCODE = 'check_violation', MESSAGE = 'كل رفع يبدأ جولة جديدة';
        END IF;
    ELSIF OLD.status = 'under_review' AND NEW.status IN ('returned', 'approved') THEN
        IF NEW.submission_round <> OLD.submission_round THEN
            RAISE EXCEPTION USING ERRCODE = 'check_violation', MESSAGE = 'جولة الرفع تتغير مع الرفع فقط';
        END IF;
    ELSE
        RAISE EXCEPTION USING ERRCODE = 'check_violation',
            MESSAGE = format('انتقال غير مسموح في حالة العقد: %s ← %s', OLD.status, NEW.status);
    END IF;
    RETURN NEW;
END;
$$;
DROP TRIGGER IF EXISTS trg_ctr_contracts_guard ON ctr_contracts;
CREATE TRIGGER trg_ctr_contracts_guard
    BEFORE INSERT OR UPDATE OR DELETE ON ctr_contracts
    FOR EACH ROW EXECUTE FUNCTION ctr_contracts_guard();

-- القرارات والنسخ والردود وسجل العقد لا تُعدَّل. ولا تُحذف إلا مع حذف العقد نفسه
-- (مسودة فقط)، وعندها يكون صف العقد أو الملاحظة قد حُذف قبلها.
CREATE OR REPLACE FUNCTION ctr_block_change()
RETURNS trigger
LANGUAGE plpgsql
SET search_path = public, pg_temp
AS $$
DECLARE
    parent_exists BOOLEAN;
BEGIN
    IF TG_OP = 'DELETE' THEN
        IF TG_TABLE_NAME = 'ctr_comment_replies' THEN
            SELECT EXISTS (SELECT 1 FROM ctr_comments WHERE comment_id = OLD.comment_id) INTO parent_exists;
        ELSE
            SELECT EXISTS (SELECT 1 FROM ctr_contracts WHERE contract_id = OLD.contract_id) INTO parent_exists;
        END IF;
        IF NOT parent_exists THEN
            RETURN OLD;
        END IF;
    END IF;
    RAISE EXCEPTION USING
        ERRCODE = 'check_violation',
        MESSAGE = format('%s: السجل ثابت ولا يُعدَّل ولا يُحذف', TG_TABLE_NAME);
END;
$$;
DROP TRIGGER IF EXISTS trg_ctr_comment_replies_fixed ON ctr_comment_replies;
CREATE TRIGGER trg_ctr_comment_replies_fixed BEFORE UPDATE OR DELETE ON ctr_comment_replies
    FOR EACH ROW EXECUTE FUNCTION ctr_block_change();
DROP TRIGGER IF EXISTS trg_ctr_decisions_fixed ON ctr_decisions;
CREATE TRIGGER trg_ctr_decisions_fixed BEFORE UPDATE OR DELETE ON ctr_decisions
    FOR EACH ROW EXECUTE FUNCTION ctr_block_change();
DROP TRIGGER IF EXISTS trg_ctr_versions_fixed ON ctr_versions;
CREATE TRIGGER trg_ctr_versions_fixed BEFORE UPDATE OR DELETE ON ctr_versions
    FOR EACH ROW EXECUTE FUNCTION ctr_block_change();
DROP TRIGGER IF EXISTS trg_ctr_events_fixed ON ctr_events;
CREATE TRIGGER trg_ctr_events_fixed BEFORE UPDATE OR DELETE ON ctr_events
    FOR EACH ROW EXECUTE FUNCTION ctr_block_change();

-- 9) الصلاحيات الأربع (تخص الوحدة: module_key = 'contracts') ----------------
INSERT INTO permissions (code, category, label_ar, sort_order, kind, module_key) VALUES
    ('contracts.access', 'contracts', 'الدخول إلى منصة العقود', 130, 'system', 'contracts'),
    ('contracts.create', 'contracts', 'إنشاء العقود',           131, 'system', 'contracts'),
    ('contracts.review', 'contracts', 'مراجعة العقود',          132, 'system', 'contracts'),
    ('contracts.manage', 'contracts', 'إدارة منصة العقود',      133, 'system', 'contracts')
ON CONFLICT (code) DO NOTHING;

INSERT INTO role_permissions (role_id, permission_id, scope)
SELECT r.role_id, p.permission_id, 'all'
FROM roles r
CROSS JOIN permissions p
WHERE r.is_super_admin = TRUE
  AND p.module_key = 'contracts'
ON CONFLICT (role_id, permission_id) DO NOTHING;

-- 10) RLS (نفس نمط النواة): الخادم الخلفي مالك الجداول فلا يتأثر،
--     وواجهة Supabase العامة (anon/authenticated) تُمنع.
ALTER TABLE ctr_contracts       ENABLE ROW LEVEL SECURITY;
ALTER TABLE ctr_clauses         ENABLE ROW LEVEL SECURITY;
ALTER TABLE ctr_comments        ENABLE ROW LEVEL SECURITY;
ALTER TABLE ctr_comment_replies ENABLE ROW LEVEL SECURITY;
ALTER TABLE ctr_decisions       ENABLE ROW LEVEL SECURITY;
ALTER TABLE ctr_versions        ENABLE ROW LEVEL SECURITY;
ALTER TABLE ctr_events          ENABLE ROW LEVEL SECURITY;

COMMIT;
