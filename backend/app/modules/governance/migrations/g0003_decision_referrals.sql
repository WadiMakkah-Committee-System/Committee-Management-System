-- =====================================================================
-- governance / g0003_decision_referrals.sql
-- وحدة الإسناد والإحالة الحوكمية — المرحلة 3: إحالة القرار المعتمد لجهة (2026-12-02).
--
-- الجداول:
--   1) gov_decision_referrals      — إحالة قرار معتمد من لجنته إلى جهة (للاطلاع فقط).
--   2) gov_referral_attachments    — مرفقات الإحالة (اختيارية).
--   + صلاحية gov.decisions.refer (أدوار اللجان — تُمنح لأمين السر افتراضيًا).
--
-- قواعد: إضافة فقط، لا تعديل على جداول النواة (القرار نفسه لا يُلمس).
-- الإحالة نهائية: لا تعديل ولا رد ولا تصويت. التشغيل مرتين آمن.
-- المتطلب: g0001 مطبّق قبله.
-- =====================================================================

BEGIN;

CREATE TABLE IF NOT EXISTS gov_decision_referrals (
    referral_id     UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    decision_id     UUID NOT NULL REFERENCES decisions (decision_id) ON DELETE RESTRICT,
    from_entity_id  UUID NOT NULL REFERENCES gov_entities (entity_id) ON DELETE RESTRICT,
    to_entity_id    UUID NOT NULL REFERENCES gov_entities (entity_id) ON DELETE RESTRICT,
    note            TEXT NULL,
    created_by      UUID NOT NULL REFERENCES users (user_id) ON DELETE RESTRICT,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT now(),
    CONSTRAINT gov_decision_referrals_not_self CHECK (from_entity_id <> to_entity_id),
    CONSTRAINT gov_decision_referrals_note_len CHECK (note IS NULL OR length(note) <= 2000),
    -- نفس القرار لا يُحال لنفس الجهة مرتين.
    CONSTRAINT uq_gov_decision_referrals_once UNIQUE (decision_id, to_entity_id)
);
CREATE INDEX IF NOT EXISTS ix_gov_decision_referrals_to   ON gov_decision_referrals (to_entity_id, created_at DESC);
CREATE INDEX IF NOT EXISTS ix_gov_decision_referrals_from ON gov_decision_referrals (from_entity_id, created_at DESC);

CREATE TABLE IF NOT EXISTS gov_referral_attachments (
    attachment_id  UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    referral_id    UUID NOT NULL REFERENCES gov_decision_referrals (referral_id) ON DELETE CASCADE,
    file_name      VARCHAR(255) NOT NULL,
    mime_type      VARCHAR(150) NOT NULL,
    size_bytes     BIGINT NOT NULL,
    storage_path   VARCHAR(500) NOT NULL UNIQUE,
    uploaded_by    UUID NOT NULL REFERENCES users (user_id) ON DELETE RESTRICT,
    created_at     TIMESTAMPTZ NOT NULL DEFAULT now(),
    CONSTRAINT gov_referral_attachments_size_positive CHECK (size_bytes > 0)
);
CREATE INDEX IF NOT EXISTS ix_gov_referral_attachments_referral ON gov_referral_attachments (referral_id);

INSERT INTO permissions (code, category, label_ar, sort_order, kind, module_key) VALUES
    ('gov.decisions.refer', 'decisions', 'إحالة القرار المعتمد لجهة', 131, 'committee', 'governance')
ON CONFLICT (code) DO NOTHING;

INSERT INTO role_permissions (role_id, permission_id, scope)
SELECT r.role_id, p.permission_id, 'all'
FROM roles r
CROSS JOIN permissions p
WHERE r.committee_role_slug = 'secretary'
  AND p.code = 'gov.decisions.refer'
ON CONFLICT (role_id, permission_id) DO NOTHING;

ALTER TABLE gov_decision_referrals   ENABLE ROW LEVEL SECURITY;
ALTER TABLE gov_referral_attachments ENABLE ROW LEVEL SECURITY;

COMMIT;
