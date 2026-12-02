-- =====================================================================
-- governance / g0001_entities_and_routing.sql
-- وحدة "الإسناد والإحالة الحوكمية" — المرحلة 1 (2026-12-02).
--
-- تُطبَّق فقط على خادم يريد الوحدة، وبعد كل مهاجرات النواة (db/migrations).
-- الإزالة الكاملة: uninstall.sql في نفس المجلد.
--
-- الجداول:
--   1) gov_entities       — "الجهات": لجنة دائمة، أو شخص (مثل الرئيس
--                           التنفيذي)، أو إدارة (مثل المراجعة الداخلية).
--   2) gov_routing_rules  — "مسارات الإسناد": من جهة ← إلى جهة، باتجاه واحد.
--   + صلاحية gov.routes.manage (module_key = 'governance') ممنوحة لدور super_admin.
--
-- قواعد الأمان:
--   - إضافة فقط: جداول جديدة وصفوف جديدة. لا تعديل ولا حذف لأي بيانات نواة.
--   - المفاتيح الأجنبية تتجه من جداول الوحدة إلى النواة فقط (لا العكس).
--   - IF NOT EXISTS / ON CONFLICT: تشغيل الملف مرتين آمن.
-- =====================================================================

BEGIN;

-- 1) الجهات ------------------------------------------------------------
CREATE TABLE IF NOT EXISTS gov_entities (
    entity_id      UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    entity_type    VARCHAR(20)  NOT NULL,
    name_ar        VARCHAR(200) NOT NULL,
    committee_id   UUID NULL REFERENCES committees (committee_id) ON DELETE RESTRICT,
    user_id        UUID NULL REFERENCES users (user_id)           ON DELETE RESTRICT,
    department_id  UUID NULL REFERENCES departments (dep_id)      ON DELETE RESTRICT,
    is_active      BOOLEAN      NOT NULL DEFAULT TRUE,
    created_by     UUID NULL REFERENCES users (user_id) ON DELETE SET NULL,
    created_at     TIMESTAMPTZ  NOT NULL DEFAULT now(),
    updated_at     TIMESTAMPTZ  NOT NULL DEFAULT now(),
    CONSTRAINT gov_entities_type_check
        CHECK (entity_type IN ('committee', 'user', 'department')),
    -- كل جهة تشير لهدف واحد بالضبط يطابق نوعها.
    CONSTRAINT gov_entities_target_matches_type CHECK (
        (entity_type = 'committee'  AND committee_id IS NOT NULL AND user_id IS NULL AND department_id IS NULL) OR
        (entity_type = 'user'       AND user_id IS NOT NULL AND committee_id IS NULL AND department_id IS NULL) OR
        (entity_type = 'department' AND department_id IS NOT NULL AND committee_id IS NULL AND user_id IS NULL)
    ),
    CONSTRAINT gov_entities_name_not_blank CHECK (length(btrim(name_ar)) >= 2)
);

-- اللجنة أو الإدارة لا تُعرَّف كجهة أكثر من مرة.
CREATE UNIQUE INDEX IF NOT EXISTS uq_gov_entities_committee
    ON gov_entities (committee_id) WHERE committee_id IS NOT NULL;
CREATE UNIQUE INDEX IF NOT EXISTS uq_gov_entities_department
    ON gov_entities (department_id) WHERE department_id IS NOT NULL;
CREATE UNIQUE INDEX IF NOT EXISTS uq_gov_entities_name
    ON gov_entities (lower(btrim(name_ar)));

-- 2) مسارات الإسناد -----------------------------------------------------
CREATE TABLE IF NOT EXISTS gov_routing_rules (
    rule_id         UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    from_entity_id  UUID NOT NULL REFERENCES gov_entities (entity_id) ON DELETE CASCADE,
    to_entity_id    UUID NOT NULL REFERENCES gov_entities (entity_id) ON DELETE CASCADE,
    allow_task      BOOLEAN NOT NULL DEFAULT TRUE,
    allow_decision  BOOLEAN NOT NULL DEFAULT TRUE,
    is_active       BOOLEAN NOT NULL DEFAULT TRUE,
    created_by      UUID NULL REFERENCES users (user_id) ON DELETE SET NULL,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at      TIMESTAMPTZ NOT NULL DEFAULT now(),
    CONSTRAINT gov_routing_rules_not_self CHECK (from_entity_id <> to_entity_id),
    CONSTRAINT gov_routing_rules_allows_something CHECK (allow_task OR allow_decision),
    CONSTRAINT uq_gov_routing_rules_pair UNIQUE (from_entity_id, to_entity_id)
);

-- البحث الأكثر تكرارًا: "إلى أين تُسند هذه الجهة؟"
CREATE INDEX IF NOT EXISTS ix_gov_routing_rules_from_active
    ON gov_routing_rules (from_entity_id) WHERE is_active;

-- 3) الصلاحية (تخص الوحدة: module_key = 'governance') ----------------------
INSERT INTO permissions (code, category, label_ar, sort_order, kind, module_key) VALUES
    ('gov.routes.manage', 'committees', 'إدارة جهات ومسارات الإسناد', 120, 'system', 'governance')
ON CONFLICT (code) DO NOTHING;

INSERT INTO role_permissions (role_id, permission_id, scope)
SELECT r.role_id, p.permission_id, 'all'
FROM roles r
CROSS JOIN permissions p
WHERE r.is_super_admin = TRUE
  AND p.code = 'gov.routes.manage'
ON CONFLICT (role_id, permission_id) DO NOTHING;

-- 4) RLS (نفس نمط النواة): الخادم الخلفي مالك الجداول فلا يتأثر،
--    وواجهة Supabase العامة (anon/authenticated) تُمنع.
ALTER TABLE gov_entities      ENABLE ROW LEVEL SECURITY;
ALTER TABLE gov_routing_rules ENABLE ROW LEVEL SECURITY;

COMMIT;
