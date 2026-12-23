-- =====================================================================
-- 0057_committee_request_department_review.sql
-- رفع طلب تشكيل لجنة عن طريق مدير الإدارة (قرار 2026-12-23) — الجزء 2 من 2.
-- يُطبَّق بعد 0056.
--
-- المتطلبات: مشروع "ادارة اللجان" — claude/committee_request_department_review_spec.md
--
-- الفكرة:
--   المستخدم يرسل الطلب لآدمن إدارته المباشرة ← الآدمن يرسله للمكتب التنفيذي
--   ← الرئيس التنفيذي. dep_id يميّز المسارين:
--     - dep_id = NULL : طلب أنشأه الآدمن بنفسه، بمساره الحالي بلا أي تغيير.
--     - dep_id معبّأ  : طلب رفعه مستخدم، ولازم يمر على آدمن هذه الإدارة.
--
-- التغييرات:
--   1) committee_formation_requests: dep_id وforwarded_by وforwarded_at + قيود.
--   2) حارس مسار الطلب: طلب الإدارة لا يصل للمكتب التنفيذي ولا يُعتمد بدون
--      المرور على الآدمن، حتى لو أخطأ كود الخادم.
--   3) committee_request_steps: التسلسل والملاحظات (للإضافة فقط).
--   4) صلاحيتان جديدتان:
--        committees.request.propose            — لا تُمنح لأحد، تُمنح من الشاشة.
--        committees.request.department_review  — لكل دور يملك
--          committees.request.create الآن. تُضاف لها ولا تستبدلها: الآدمن
--          يبقى ينشئ الطلب بنفسه كما هو.
--
-- الأثر على البيانات القائمة: لا شيء — كل الطلبات الحالية dep_id = NULL، ولا
-- تُسحب أي صلاحية من أي دور. آمن للتطبيق قبل نشر الكود الجديد.
-- التشغيل مرتين: يفشل من أول سطر بدون أي تغيير (معاملة واحدة).
-- =====================================================================

BEGIN;

-- ============================ 1) أعمدة الطلب ============================
ALTER TABLE committee_formation_requests
    ADD COLUMN dep_id       UUID NULL REFERENCES departments (dep_id) ON DELETE RESTRICT,
    ADD COLUMN forwarded_by UUID NULL REFERENCES users (user_id),
    ADD COLUMN forwarded_at TIMESTAMPTZ NULL;

COMMENT ON COLUMN committee_formation_requests.dep_id IS
    'الإدارة المباشرة لمقدّم الطلب (0057). NULL = طلب أنشأه الآدمن مباشرة ولا يمر بمراجعة الإدارة.';
COMMENT ON COLUMN committee_formation_requests.forwarded_by IS
    'آخر آدمن وافق على طلب الإدارة: أرسله للمكتب التنفيذي، أو أنشأ به اللجنة الدائمة (0057).';

ALTER TABLE committee_formation_requests
    ADD CONSTRAINT chk_committee_requests_forwarded CHECK (
        (forwarded_by IS NULL) = (forwarded_at IS NULL)
        AND (forwarded_by IS NULL OR dep_id IS NOT NULL)
    ),
    ADD CONSTRAINT chk_committee_requests_department_review CHECK (
        status <> 'department_review' OR dep_id IS NOT NULL
    ),
    -- أي حالة بعد الآدمن تحتاج موافقة آدمن مسجّلة.
    ADD CONSTRAINT chk_committee_requests_department_forwarded CHECK (
        dep_id IS NULL
        OR status IN ('draft', 'returned', 'department_review')
        OR forwarded_by IS NOT NULL
    );

-- قائمة طلبات الإدارة عند الآدمن.
CREATE INDEX ix_committee_requests_dep_status
    ON committee_formation_requests (dep_id, status)
    WHERE dep_id IS NOT NULL;

-- ============================ 2) حارس المسار ============================
/*
 * الهدف: فرض مسار طلبات الإدارات (dep_id معبّأ) داخل القاعدة نفسها.
 * المسؤولية:
 *   - الطلب يبدأ مسودة، ولا ينتقل إلا بالانتقالات المعتمدة (القسم 6 بالمواصفات).
 *   - إدارة الطلب لا تتغير بعد أول إرسال، ولا يتغير مقدّم الطلب.
 *   - اللجنة الدائمة تُنشأ بموافقة الآدمن مباشرة، والمؤقتة تذهب للمكتب.
 * المدخلات: NEW / OLD. المخرجات: NEW، أو check_violation برسالة عربية.
 * التأثيرات الجانبية: لا شيء (يتحقق فقط ولا يغيّر أي قيمة).
 * ملاحظة: طلبات الآدمن المباشرة (dep_id = NULL) لا يمسّها هذا الحارس.
 */
CREATE OR REPLACE FUNCTION committee_request_department_guard()
RETURNS trigger
LANGUAGE plpgsql
SET search_path = public, pg_temp
AS $$
BEGIN
    IF TG_OP = 'INSERT' THEN
        IF NEW.dep_id IS NOT NULL AND NEW.status <> 'draft' THEN
            RAISE EXCEPTION USING ERRCODE = 'check_violation', MESSAGE = 'طلب الإدارة يبدأ كمسودة';
        END IF;
        RETURN NEW;
    END IF;

    IF NEW.dep_id IS DISTINCT FROM OLD.dep_id
       AND NOT (OLD.status = 'draft' AND NEW.status = 'draft') THEN
        RAISE EXCEPTION USING ERRCODE = 'check_violation', MESSAGE = 'لا يمكن تغيير إدارة الطلب بعد إرساله';
    END IF;

    IF NEW.dep_id IS NULL THEN
        RETURN NEW;
    END IF;

    IF NEW.requested_by IS DISTINCT FROM OLD.requested_by THEN
        RAISE EXCEPTION USING ERRCODE = 'check_violation', MESSAGE = 'لا يمكن تغيير مقدّم الطلب';
    END IF;

    IF NEW.status IS DISTINCT FROM OLD.status AND NOT (
           (OLD.status IN ('draft', 'returned') AND NEW.status = 'department_review')
        OR (OLD.status = 'department_review' AND NEW.status = 'returned')
        OR (OLD.status = 'department_review' AND NEW.status = 'submitted' AND NEW.duration_type = 'temporary')
        OR (OLD.status = 'department_review' AND NEW.status = 'approved'  AND NEW.duration_type = 'permanent')
        OR (OLD.status IN ('submitted', 'under_review') AND NEW.status IN ('department_review', 'pending_approval'))
        OR (OLD.status = 'pending_approval' AND NEW.status IN ('under_review', 'approved', 'rejected'))
    ) THEN
        RAISE EXCEPTION USING ERRCODE = 'check_violation',
            MESSAGE = 'انتقال غير مسموح في مسار طلب الإدارة';
    END IF;

    RETURN NEW;
END;
$$;

CREATE TRIGGER trg_committee_request_department_guard
    BEFORE INSERT OR UPDATE ON committee_formation_requests
    FOR EACH ROW EXECUTE FUNCTION committee_request_department_guard();

-- ============================ 3) التسلسل والملاحظات ============================
CREATE TABLE committee_request_steps (
    step_id       UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    -- ترتيب ثابت حتى لو تساوى وقت خطوتين.
    seq           BIGINT GENERATED ALWAYS AS IDENTITY,
    request_id    UUID NOT NULL REFERENCES committee_formation_requests (request_id) ON DELETE CASCADE,
    action        VARCHAR(30) NOT NULL,
    actor_user_id UUID NOT NULL REFERENCES users (user_id) ON DELETE RESTRICT,
    -- صفة الفاعل وقت الخطوة، نص محفوظ: لا تتغير لو أُعيدت تسمية الدور أو حُذف.
    actor_role_name VARCHAR(150) NULL,
    -- الملاحظة الاختيارية عند الإرسال، أو السبب الإلزامي عند الإرجاع والرفض.
    note          TEXT NULL,
    created_at    TIMESTAMPTZ NOT NULL DEFAULT now(),

    CONSTRAINT chk_committee_request_steps_action CHECK (action IN (
        'sent_to_department',      -- المستخدم ← مدير الإدارة
        'sent_to_office',          -- الآدمن ← المكتب التنفيذي
        'returned_to_requester',   -- إرجاع لمقدّم الطلب
        'returned_to_department',  -- المكتب ← مدير الإدارة
        'escalated',               -- المكتب ← الرئيس التنفيذي
        'returned_to_office',      -- الرئيس التنفيذي ← المكتب
        'approved',
        'rejected'
    )),
    CONSTRAINT chk_committee_request_steps_note CHECK (
        note IS NULL OR (length(btrim(note)) >= 1 AND length(note) <= 1000)
    ),
    CONSTRAINT chk_committee_request_steps_reason CHECK (
        note IS NOT NULL
        OR action NOT IN ('returned_to_requester', 'returned_to_department', 'returned_to_office', 'rejected')
    )
);
CREATE INDEX ix_committee_request_steps_request ON committee_request_steps (request_id, seq);

COMMENT ON TABLE committee_request_steps IS
    'تسلسل طلب تشكيل اللجنة وملاحظات كل خطوة (0057) — للإضافة فقط. لا يُعرض لمقدّم الطلب.';

/*
 * الهدف: خطوات التسلسل ثابتة بعد تسجيلها (لا تعديل ولا حذف).
 * الاستثناء: الحذف المتسلسل عند حذف الطلب نفسه نهائيًا.
 */
CREATE OR REPLACE FUNCTION committee_request_step_guard()
RETURNS trigger
LANGUAGE plpgsql
SET search_path = public, pg_temp
AS $$
BEGIN
    IF TG_OP = 'DELETE' AND NOT EXISTS (
        SELECT 1 FROM committee_formation_requests WHERE request_id = OLD.request_id
    ) THEN
        RETURN OLD;
    END IF;
    RAISE EXCEPTION USING ERRCODE = 'check_violation', MESSAGE = 'خطوات الطلب لا تُعدَّل ولا تُحذف';
END;
$$;

CREATE TRIGGER trg_committee_request_step_guard
    BEFORE UPDATE OR DELETE ON committee_request_steps
    FOR EACH ROW EXECUTE FUNCTION committee_request_step_guard();

-- نفس نمط الجداول الجديدة: الوصول عبر الخادم فقط.
ALTER TABLE committee_request_steps ENABLE ROW LEVEL SECURITY;

-- ============================ 4) الصلاحيات ============================
INSERT INTO permissions (code, category, label_ar, sort_order, kind) VALUES
    ('committees.request.propose', 'committees',
     'رفع طلب تشكيل لجنة لمدير الإدارة', 116, 'system'),
    ('committees.request.department_review', 'committees',
     'مراجعة طلبات تشكيل اللجان الواردة من الإدارة', 117, 'system');

-- كل من ينشئ طلبات اللجان اليوم يراجع طلبات إدارته. إضافة فقط: صلاحية
-- الإنشاء وبقية صلاحيات الدور تبقى كما هي. بلا اعتماد على اسم الدور.
INSERT INTO role_permissions (role_id, permission_id, scope)
SELECT rp.role_id, new_p.permission_id, 'department'
FROM role_permissions rp
JOIN permissions src_p ON src_p.permission_id = rp.permission_id
                      AND src_p.code = 'committees.request.create'
JOIN permissions new_p ON new_p.code = 'committees.request.department_review';

COMMIT;
