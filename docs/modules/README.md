# الوحدات القابلة للتفعيل والإيقاف (Modules)

هذا الدليل لأي مبرمج يعمل على المنصة. أُضيف في المرحلة 0 (2026-12-02).

## الفكرة
المنصة الحالية = **النواة**. الميزة الإضافية = **وحدة** في مجلد خاص بها.
الوحدة تُفعَّل أو تُوقف لكل خادم بسطر واحد في `.env`، والنواة لا تتغير.

## أين كل شيء
| المكان | الوظيفة |
|---|---|
| `backend/app/core/modules/registry.py` | يقرأ `ENABLED_MODULES` مرة عند التشغيل ويحمّل الوحدات |
| `backend/app/core/extensions.py` | نقاط التوسعة في الباك إند |
| `backend/app/modules/<key>/` | كود الوحدة كاملًا (manifest.py، api، models، migrations، tests) |
| `backend/.importlinter` | يمنع النواة من استيراد `app.modules` |
| `db/migrations/0053_permissions_module_key.sql` | عمود `module_key` في الصلاحيات |
| `frontend/src/modules/registry.ts` | الوحدات المعرّفة في الواجهة وفتحاتها |
| `frontend/src/components/Slot.tsx` | الفتحة: مكان في الصفحة تملؤه الوحدة المفعلة |
| `frontend/.oxlintrc.json` | يمنع النواة من الاستيراد من داخل وحدة |

## الفتحات الحالية في الواجهة
- `tasks.form.assignee` — نافذة مهمة جديدة، بعد حقل المسؤول
- `tasks.list.top` — صفحة المهام، فوق القائمة
- `tasks.detail.extra` — تفاصيل المهمة، قبل مسار المهمة
- `decisions.detail.actions` — تفاصيل القرار، قبل مسار القرار
- `decisions.list.top` — صفحة القرارات، فوق القائمة (أُضيفت بالمرحلة 3)

## التشغيل والإيقاف
- تفعيل: `ENABLED_MODULES=governance` في `backend/.env` ثم إعادة تشغيل الخادم.
- إيقاف: حذف المفتاح من السطر ثم إعادة التشغيل. البيانات تبقى كما هي.
- صلاحيات الوحدة الموقوفة تختفي من شاشة الأدوار ولا تعمل، وتعود كما كانت عند التفعيل.

## قواعد إلزامية
1. النواة لا تستورد من الوحدة أبدًا (`lint-imports` و`npm run lint` يفشلان).
2. جداول الوحدة ببادئة خاصة بها (مثل `gov_`)، ولا تضيف أعمدة لجداول النواة.
3. مهاجرات الوحدة "إضافة فقط"، ولها سكربت إزالة منفصل.
4. الحماية في الباك إند دائمًا؛ الفتحة في الواجهة للعرض فقط.

## وحدة الحوكمة (governance)
| المكان | المحتوى |
|---|---|
| `backend/app/modules/governance/` | `manifest.py`، `models.py`، `schemas.py`، `services.py`، `api.py` (الجهات والمسارات) — `access.py` (من يرى ومن يتصرف)، `task_schemas.py`، `task_services.py`، `task_api.py`، `notify.py`، `files.py` (مهام الجهات) — `referral_schemas.py`، `referral_services.py`، `referral_api.py` (إحالة القرارات) |
| `backend/app/modules/governance/migrations/` | `g0001_entities_and_routing.sql` (الجهات والمسارات + `gov.routes.manage`)، `g0002_entity_tasks.sql` (مهام الجهات + `gov.tasks.assign` / `gov.tasks.respond` / `gov.tasks.department_respond`)، `g0003_decision_referrals.sql` (إحالة القرارات + `gov.decisions.refer`) |
| `backend/app/modules/governance/uninstall.sql` | الإزالة الكاملة (بعد نسخة احتياطية فقط) |
| `backend/tests/governance/` | اختبارات الوحدة |
| `frontend/src/modules/governance/` | `manifest.ts`، `api.ts`، `hooks.ts`، `types.ts`، `pages/`، `components/` (قسم مهام الجهات بفتحة `tasks.list.top`) |

**التطبيق على خادم:** بعد مهاجرات النواة، شغّلي ملفات `migrations/` بالترتيب، ثم أضيفي `governance` إلى `ENABLED_MODULES`.

**الإزالة الكاملة:** إيقاف الوحدة ← نسخة احتياطية ← `uninstall.sql` ← (اختياري) حذف المجلدات الثلاثة أعلاه وسطر الوحدة في `frontend/src/modules/registry.ts`.

**مهام الجهات (المرحلة 2) باختصار:**
- المرسل: من يملك `gov.tasks.assign` في دوره داخل اللجنة المُسنِدة (أمين السر افتراضيًا) وعبر مسار نشط فقط.
- الجهة المستلمة "لجنة": كل الأعضاء يرون؛ يتصرف من يملك `gov.tasks.respond` (أمين السر افتراضيًا). المسؤول المعروض = أمين السر الحالي.
- "شخص": الشخص نفسه. "إدارة": موظفوها يرون، ويتصرف من يملك `gov.tasks.department_respond`.
- العضو المغادر يرى ما أُسند قبل خروجه فقط. المهمة غير المرئية = 404.
- الإشعارات بنوع `gov_task` (يعرّفه `notificationTypes` في `manifest.ts`).

**إحالة القرارات (المرحلة 3) باختصار:**
- يُحيل من يملك `gov.decisions.refer` في دوره داخل لجنة القرار (أمين السر افتراضيًا)، القرار المعتمد فقط، وعبر مسار نشط يسمح بالقرارات.
- نفس القرار لا يُحال لنفس الجهة مرتين. المرفق اختياري (من الجهة المُحيلة فقط).
- الجهة المستلمة: نفس قواعد الرؤية في مهام الجهات، وللاطلاع فقط (لا تعديل ولا تصويت ولا رد — ولا توجد مسارات API لذلك أصلًا).
- الإشعارات بنوع `gov_referral`. الفتحتان: `decisions.detail.actions` و`decisions.list.top`.
