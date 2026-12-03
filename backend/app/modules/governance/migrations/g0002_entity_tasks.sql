-- =====================================================================
-- governance / g0002_entity_tasks.sql
-- وحدة الإسناد والإحالة الحوكمية — المرحلة 2: مهام الجهات (2026-12-02).
--
-- الجداول:
--   1) gov_entity_tasks        — المهمة المسندة من لجنة إلى جهة.
--   2) gov_task_replies        — الردود داخل المهمة (الطريق الوحيد للأعلى).
--   3) gov_task_attachments    — مرفقات المهمة والردود (عبر التخزين الحالي).
--   4) gov_task_events         — مسار المهمة (إنشاء، حالة، رد، مرفق) للتدقيق.
--   + صلاحيات: gov.tasks.assign و gov.tasks.respond (أدوار اللجان — تُمنح
--     لأمين السر افتراضيًا)، و gov.tasks.department_respond (أدوار النظام —
--     لا تُمنح لأحد افتراضيًا؛ يمنحها مدير النظام لموظف الإدارة المستلمة).
--
-- قواعد الأمان: إضافة فقط، ولا تعديل على جداول النواة. التشغيل مرتين آمن.
-- المتطلب: g0001_entities_and_routing.sql مطبّق قبله.
-- =====================================================================

BEGIN;

-- 1) المهام ------------------------------------------------------------
CREATE TABLE IF NOT EXISTS gov_entity_tasks (
    task_id         UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    from_entity_id  UUID NOT NULL REFERENCES gov_entities (entity_id) ON DELETE RESTRICT,
    to_entity_id    UUID NOT NULL REFERENCES gov_entities (entity_id) ON DELETE RESTRICT,
    title           VARCHAR(255) NOT NULL,
    description     TEXT NULL,
    priority        VARCHAR(10)  NOT NULL DEFAULT 'medium',
    status          VARCHAR(20)  NOT NULL DEFAULT 'todo',
    start_date      DATE NULL,
    end_date        DATE NULL,
    created_by      UUID NOT NULL REFERENCES users (user_id) ON DELETE RESTRICT,
    completed_at    TIMESTAMPTZ NULL,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at      TIMESTAMPTZ NOT NULL DEFAULT now(),
    CONSTRAINT gov_entity_tasks_not_self CHECK (from_entity_id <> to_entity_id),
    CONSTRAINT gov_entity_tasks_title_not_blank CHECK (length(btrim(title)) >= 2),
    CONSTRAINT gov_entity_tasks_priority_check CHECK (priority IN ('low', 'medium', 'high')),
    CONSTRAINT gov_entity_tasks_status_check CHECK (status IN ('todo', 'in_progress', 'on_hold', 'completed')),
    CONSTRAINT gov_entity_tasks_dates_order CHECK (start_date IS NULL OR end_date IS NULL OR end_date >= start_date)
);
CREATE INDEX IF NOT EXISTS ix_gov_entity_tasks_to     ON gov_entity_tasks (to_entity_id, created_at DESC);
CREATE INDEX IF NOT EXISTS ix_gov_entity_tasks_from   ON gov_entity_tasks (from_entity_id, created_at DESC);
CREATE INDEX IF NOT EXISTS ix_gov_entity_tasks_author ON gov_entity_tasks (created_by);

-- 2) الردود ------------------------------------------------------------
CREATE TABLE IF NOT EXISTS gov_task_replies (
    reply_id    UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    task_id     UUID NOT NULL REFERENCES gov_entity_tasks (task_id) ON DELETE CASCADE,
    body        TEXT NOT NULL,
    author_id   UUID NOT NULL REFERENCES users (user_id) ON DELETE RESTRICT,
    created_at  TIMESTAMPTZ NOT NULL DEFAULT now(),
    CONSTRAINT gov_task_replies_body_not_blank CHECK (length(btrim(body)) >= 1)
);
CREATE INDEX IF NOT EXISTS ix_gov_task_replies_task ON gov_task_replies (task_id, created_at);

-- 3) المرفقات ----------------------------------------------------------
CREATE TABLE IF NOT EXISTS gov_task_attachments (
    attachment_id  UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    task_id        UUID NOT NULL REFERENCES gov_entity_tasks (task_id) ON DELETE CASCADE,
    reply_id       UUID NULL REFERENCES gov_task_replies (reply_id) ON DELETE CASCADE,
    file_name      VARCHAR(255) NOT NULL,
    mime_type      VARCHAR(150) NOT NULL,
    size_bytes     BIGINT NOT NULL,
    storage_path   VARCHAR(500) NOT NULL UNIQUE,
    uploaded_by    UUID NOT NULL REFERENCES users (user_id) ON DELETE RESTRICT,
    created_at     TIMESTAMPTZ NOT NULL DEFAULT now(),
    CONSTRAINT gov_task_attachments_size_positive CHECK (size_bytes > 0)
);
CREATE INDEX IF NOT EXISTS ix_gov_task_attachments_task ON gov_task_attachments (task_id);

-- 4) مسار المهمة -------------------------------------------------------
CREATE TABLE IF NOT EXISTS gov_task_events (
    event_id    UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    task_id     UUID NOT NULL REFERENCES gov_entity_tasks (task_id) ON DELETE CASCADE,
    event_type  VARCHAR(30) NOT NULL,
    actor_id    UUID NULL REFERENCES users (user_id) ON DELETE SET NULL,
    details     JSONB NOT NULL DEFAULT '{}'::jsonb,
    created_at  TIMESTAMPTZ NOT NULL DEFAULT now(),
    CONSTRAINT gov_task_events_type_check
        CHECK (event_type IN ('created', 'status_changed', 'replied', 'attachment_added'))
);
CREATE INDEX IF NOT EXISTS ix_gov_task_events_task ON gov_task_events (task_id, created_at);

-- 5) الصلاحيات ---------------------------------------------------------
INSERT INTO permissions (code, category, label_ar, sort_order, kind, module_key) VALUES
    ('gov.tasks.assign',             'tasks', 'إسناد مهمة لجهة',                         121, 'committee', 'governance'),
    ('gov.tasks.respond',            'tasks', 'متابعة مهمة الجهة والرد عليها',            122, 'committee', 'governance'),
    ('gov.tasks.department_respond', 'tasks', 'متابعة مهام الإدارة الواردة والرد عليها', 123, 'system',    'governance')
ON CONFLICT (code) DO NOTHING;

-- أمين سر اللجنة يملك الإسناد والمتابعة افتراضيًا (قابل للتعديل من شاشة الأدوار).
INSERT INTO role_permissions (role_id, permission_id, scope)
SELECT r.role_id, p.permission_id, 'all'
FROM roles r
CROSS JOIN permissions p
WHERE r.committee_role_slug = 'secretary'
  AND p.code IN ('gov.tasks.assign', 'gov.tasks.respond')
ON CONFLICT (role_id, permission_id) DO NOTHING;

-- 6) RLS -----------------------------------------------------------------
ALTER TABLE gov_entity_tasks     ENABLE ROW LEVEL SECURITY;
ALTER TABLE gov_task_replies     ENABLE ROW LEVEL SECURITY;
ALTER TABLE gov_task_attachments ENABLE ROW LEVEL SECURITY;
ALTER TABLE gov_task_events      ENABLE ROW LEVEL SECURITY;

COMMIT;
