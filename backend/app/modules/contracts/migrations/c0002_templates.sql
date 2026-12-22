-- =====================================================================
-- contracts / c0002_templates.sql
-- وحدة العقود — قوالب يضيفها المراجع القانوني من المنصة (2026-12-22).
--
-- تُطبَّق بعد c0001_contracts.sql، وعلى الخادم الذي فيه الوحدة فقط.
-- الإزالة الكاملة: uninstall.sql في نفس المجلد.
--
-- الجدول:
--   ctr_templates — قالب عقد جهّزه المراجع القانوني من ملف Word.
--                   كل صف إصدار واحد من قالب (template_key + version).
--
-- قرارات (صاحب المشروع 2026-12-22):
--   - يرفع القالب ويجهّزه ويعتمده من يملك contracts.review، بلا صلاحية جديدة.
--   - document: نسخة العمل في شاشة بناء القالب.
--     source: القالب بالشكل الذي تقرؤه العقود، ويُثبَّت عند الاعتماد مع بصمته.
--   - نص القالب المعتمد لا يتغير أبدًا. التعديل إصدار جديد، والعقود القائمة
--     تبقى على إصدارها.
--   - الإيقاف يخفي القالب من «عقد جديد» فقط، والعقود القائمة تبقى تعرضه، ويمكن إرجاعه.
--   - لا يُحذف إلا المسودة، ولكل قالب مسودة واحدة في الوقت نفسه.
--   - ملف Word نفسه لا يُخزَّن (قد يحمل بيانات شخصية): اسمه وبصمته فقط.
--   - عقود هذه القوالب نوعها company، وهو مسموح أصلًا في ctr_contracts.
--
-- قواعد الأمان: إضافة فقط (جدول جديد)، ومفاتيحه الأجنبية تتجه إلى users فقط.
-- IF NOT EXISTS / OR REPLACE: تشغيل الملف مرتين آمن.
-- =====================================================================

BEGIN;

CREATE TABLE IF NOT EXISTS ctr_templates (
    template_row_id UUID         PRIMARY KEY DEFAULT gen_random_uuid(),
    template_key    VARCHAR(100) NOT NULL,
    version         INTEGER      NOT NULL,
    status          VARCHAR(10)  NOT NULL DEFAULT 'draft',
    name            VARCHAR(200) NOT NULL,
    group_key       VARCHAR(10)  NOT NULL,
    document        JSONB        NOT NULL,
    source          JSONB        NOT NULL,
    source_sha256   CHAR(64),
    file_name       VARCHAR(255) NOT NULL,
    file_sha256     CHAR(64)     NOT NULL,
    revision        INTEGER      NOT NULL DEFAULT 1,
    created_by      UUID         NOT NULL REFERENCES users(user_id) ON DELETE RESTRICT,
    created_at      TIMESTAMPTZ  NOT NULL DEFAULT now(),
    updated_by      UUID         NOT NULL REFERENCES users(user_id) ON DELETE RESTRICT,
    updated_at      TIMESTAMPTZ  NOT NULL DEFAULT now(),
    published_by    UUID         REFERENCES users(user_id) ON DELETE RESTRICT,
    published_at    TIMESTAMPTZ,
    CONSTRAINT ctr_templates_key_check CHECK (template_key ~ '^custom-[a-z0-9]{8,40}$'),
    CONSTRAINT ctr_templates_version_check CHECK (version >= 1),
    CONSTRAINT ctr_templates_status_check CHECK (status IN ('draft', 'published', 'retired')),
    CONSTRAINT ctr_templates_group_check CHECK (group_key IN ('hr', 'legal', 'other')),
    CONSTRAINT ctr_templates_name_check CHECK (length(btrim(name)) > 0),
    CONSTRAINT ctr_templates_revision_check CHECK (revision >= 1),
    -- المعتمد (أو الموقوف) فقط له معتمِد ووقت اعتماد وبصمة.
    CONSTRAINT ctr_templates_published_check CHECK (
        (status = 'draft') = (published_at IS NULL)
        AND (published_at IS NULL) = (published_by IS NULL)
        AND (published_at IS NULL) = (source_sha256 IS NULL)
    ),
    CONSTRAINT ctr_templates_key_version_unique UNIQUE (template_key, version)
);
CREATE UNIQUE INDEX IF NOT EXISTS ctr_templates_one_draft ON ctr_templates (template_key) WHERE status = 'draft';

-- ثبات القالب المعتمد في القاعدة نفسها، مو في الخادم فقط.
CREATE OR REPLACE FUNCTION ctr_templates_guard()
RETURNS trigger
LANGUAGE plpgsql
SET search_path = public, pg_temp
AS $$
BEGIN
    IF TG_OP = 'INSERT' THEN
        IF NEW.status <> 'draft' THEN
            RAISE EXCEPTION USING ERRCODE = 'check_violation', MESSAGE = 'القالب الجديد يبدأ مسودة';
        END IF;
        RETURN NEW;
    END IF;

    IF TG_OP = 'DELETE' THEN
        IF OLD.status <> 'draft' THEN
            RAISE EXCEPTION USING ERRCODE = 'check_violation', MESSAGE = 'لا يُحذف إلا القالب المسودة';
        END IF;
        RETURN OLD;
    END IF;

    IF (NEW.template_row_id, NEW.template_key, NEW.version, NEW.created_by, NEW.created_at)
       IS DISTINCT FROM
       (OLD.template_row_id, OLD.template_key, OLD.version, OLD.created_by, OLD.created_at) THEN
        RAISE EXCEPTION USING ERRCODE = 'check_violation', MESSAGE = 'رقم القالب وإصداره ومنشئه لا تتغير';
    END IF;

    IF OLD.status = 'draft' THEN
        IF NEW.status NOT IN ('draft', 'published') THEN
            RAISE EXCEPTION USING ERRCODE = 'check_violation', MESSAGE = 'المسودة تُعتمد أولًا';
        END IF;
        RETURN NEW;
    END IF;

    -- معتمد أو موقوف: لا يتغير إلا الإيقاف والإرجاع.
    IF NEW.status NOT IN ('published', 'retired') THEN
        RAISE EXCEPTION USING ERRCODE = 'check_violation', MESSAGE = 'القالب المعتمد لا يرجع مسودة';
    END IF;
    IF (NEW.name, NEW.group_key, NEW.document, NEW.source, NEW.source_sha256, NEW.file_name, NEW.file_sha256,
        NEW.published_by, NEW.published_at)
       IS DISTINCT FROM
       (OLD.name, OLD.group_key, OLD.document, OLD.source, OLD.source_sha256, OLD.file_name, OLD.file_sha256,
        OLD.published_by, OLD.published_at) THEN
        RAISE EXCEPTION USING ERRCODE = 'check_violation', MESSAGE = 'القالب المعتمد ثابت؛ التعديل إصدار جديد';
    END IF;
    RETURN NEW;
END;
$$;
DROP TRIGGER IF EXISTS trg_ctr_templates_guard ON ctr_templates;
CREATE TRIGGER trg_ctr_templates_guard
    BEFORE INSERT OR UPDATE OR DELETE ON ctr_templates
    FOR EACH ROW EXECUTE FUNCTION ctr_templates_guard();

-- RLS (نفس نمط c0001): الخادم الخلفي مالك الجدول فلا يتأثر، والواجهة العامة تُمنع.
ALTER TABLE ctr_templates ENABLE ROW LEVEL SECURITY;

COMMIT;
