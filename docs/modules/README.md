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

## تبويبات الصفحات (pageTabs)
الوحدة تقدر تضيف تبويبات لصفحة في النواة عبر `pageTabs` في `manifest.ts` (`moduleTabsFor` في `registry.ts`):
- `decisions.page` — صفحة القرارات. "كل القرارات" تبويب النواة الأول دائمًا، والرابط `?tab=<key>`.
  التبويب `standalone: true` يظهر حتى لمن ما يملك محتوى الصفحة الأساسي (الخادم يفحص كل عنصر).

## نقاط التوسعة في الباك إند (`app/core/extensions.py`)
- `decisions.dates_optional` — إذا رجعت أي وحدة True، تواريخ تنفيذ القرار تصير اختيارية (بدونها تبقى إجبارية كما كانت).
- `users.profile.flags` — أعلام إضافية تظهر في `/users/me` ضمن `feature_flags` (أسماء عامة لا تذكر الوحدة).
  الحالية: `decision_dates_optional`، `decisions_secretary_can_issue`، `decisions_inbox`.

## التشغيل والإيقاف
- تفعيل: `ENABLED_MODULES=governance` في `backend/.env` ثم إعادة تشغيل الخادم.
- إيقاف: حذف المفتاح من السطر ثم إعادة التشغيل. البيانات تبقى كما هي.
- صلاحيات الوحدة الموقوفة تختفي من شاشة الأدوار ولا تعمل، وتعود كما كانت عند التفعيل.

## قواعد إلزامية
1. النواة لا تستورد من الوحدة أبدًا (`lint-imports` و`npm run lint` يفشلان).
2. جداول الوحدة ببادئة خاصة بها (مثل `gov_`)، ولا تضيف أعمدة لجداول النواة.
3. مهاجرات الوحدة "إضافة فقط"، ولها سكربت إزالة منفصل.
   استثناء موثّق وحيد: `g0004` تحذف جداول إحالة القرارات (`g0003`) بعد التأكد أنها فاضية — وتوقف إذا فيها بيانات.
4. الحماية في الباك إند دائمًا؛ الفتحة في الواجهة للعرض فقط.

## وحدة الحوكمة (governance)
| المكان | المحتوى |
|---|---|
| `backend/app/modules/governance/` | `manifest.py`، `models.py`، `schemas.py`، `services.py`، `api.py` (الجهات والمسارات) — `access.py` (من يرى ومن يتصرف)، `task_schemas.py`، `task_services.py`، `task_api.py`، `notify.py`، `files.py` (مهام الجهات) — `decision_models.py`، `decision_access.py`، `decision_schemas.py`، `decision_services.py`، `decision_api.py` (إسناد القرارات وتعميمها) |
| `backend/app/modules/governance/migrations/` | `g0001_entities_and_routing.sql` (الجهات والمسارات + `gov.routes.manage`)، `g0002_entity_tasks.sql` (مهام الجهات + `gov.tasks.assign` / `gov.tasks.respond` / `gov.tasks.department_respond`)، `g0003_decision_referrals.sql` (إحالة القرارات — أُلغيت)، `g0004_decision_assignments.sql` (تحذف الإحالة، وتضيف إسناد القرارات وتعميمها + `gov.decisions.assign` / `gov.decisions.share_members` / `gov.decisions.respond` / `gov.decisions.department_respond`) |
| `backend/app/modules/governance/uninstall.sql` | الإزالة الكاملة (بعد نسخة احتياطية فقط) |
| `backend/tests/governance/` | اختبارات الوحدة |
| `frontend/src/modules/governance/` | `manifest.ts`، `api.ts`، `hooks.ts`، `types.ts`، `pages/`، `components/` (قسم مهام الجهات بفتحة `tasks.list.top`)، `components/decisions/` و`pages/decisions/` (إسناد القرارات) |

**التطبيق على خادم:** بعد مهاجرات النواة (ومنها `0054_decision_dates_nullable.sql`)، شغّلي ملفات `migrations/` بالترتيب، ثم أضيفي `governance` إلى `ENABLED_MODULES`.
`g0004` لازم تنزل مع كود نفس النسخة: الكود القديم يقرأ جداول الإحالة اللي تحذفها.

**الإزالة الكاملة:** إيقاف الوحدة ← نسخة احتياطية ← `uninstall.sql` ← (اختياري) حذف المجلدات الثلاثة أعلاه وسطر الوحدة في `frontend/src/modules/registry.ts`.

**مهام الجهات (المرحلة 2) باختصار:**
- المرسل: من يملك `gov.tasks.assign` في دوره داخل اللجنة المُسنِدة (أمين السر افتراضيًا) وعبر مسار نشط فقط.
- الجهة المستلمة "لجنة": كل الأعضاء يرون؛ يتصرف من يملك `gov.tasks.respond` (أمين السر افتراضيًا). المسؤول المعروض = أمين السر الحالي.
- "شخص": الشخص نفسه. "إدارة": موظفوها يرون، ويتصرف من يملك `gov.tasks.department_respond`.
- العضو المغادر يرى ما أُسند قبل خروجه فقط. المهمة غير المرئية = 404.
- الإشعارات بنوع `gov_task` (يعرّفه `notificationTypes` في `manifest.ts`).

**إسناد القرارات وتعميمها (g0004 — يحل محل إحالة القرارات) باختصار:**
- يسند من يملك `gov.decisions.assign` في دوره داخل لجنة القرار (الرئيس والأمين افتراضيًا)، القرار المعتمد فقط، وعبر مسار نشط يسمح بالقرارات. الإسناد للأعلى (مثل لجنة المراجعة ← مجلس الإدارة) = مسار يُضاف.
- طريقتان: قرارات من اجتماع (checkbox، وغير المعتمد معطّل)، أو "قرار جديد" ينحفظ نهائيًا معتمدًا في قرارات اللجنة ثم يُسند. جهة أو أكثر، وكل قرار × جهة = إسناد مستقل بحالته ومحادثته. نفس القرار لا يُسند لنفس الجهة مرتين.
- القرار المسند نهائي (بدون تصويت). الحالة: لم يبدأ / جاري / معلّق / مكتمل — يغيّرها المسؤول في الجهة المستلمة.
- الرد: لجنة ← `gov.decisions.respond` (الرئيس والأمين)، شخص ← نفسه، إدارة ← `gov.decisions.department_respond` (لا تُمنح افتراضيًا — تُمنح من شاشة الأدوار). الطرف المُسنِد يرد بنفس الصلاحية.
- الردود تقبل مرفقات، وصاحب الرد يعدّله أو يحذفه خلال 10 دقائق (حذف ناعم — يبقى في قاعدة البيانات، والقاعدة تمنع غير ذلك).
- "تعميم قرار" (`gov.decisions.share_members`): لعضو أو أكثر من أعضاء اللجنة أو كلهم، للاطلاع فقط، ويظهر في "الوارد".
- الوحدة تمنح الرئيس والأمين `decisions.create` / `decisions.approve` / `decisions.attachments.add` في الأدوار اللي ما كانت عندها، وتسجّل ما منحته في `gov_core_grants` حتى يسحبه `uninstall.sql` بالضبط.
- الإشعارات: `gov_decision_assignment` (رابطه صفحة الإسناد) و`gov_decision_share` (رابطه صفحة القرار).
- الواجهة: تبويبا `meetings` و`assigned` في `decisions.page`، ولوحة الأزرار بفتحة `decisions.detail.actions`، وصفحة `/decisions/assigned/:assignmentId`.

## وحدة العقود (contracts)
| المكان | المحتوى |
|---|---|
| `backend/app/modules/contracts/` | الخادم: دورة العقد (مسودة ← قيد المراجعة ← معاد ← معتمد)، والصلاحيات بنطاقاتها في `access.py` |
| `backend/app/modules/contracts/migrations/` | `c0001_contracts.sql` (جداول `ctr_*` والصلاحيات الأربع)، و`c0002_templates.sql` (جدول `ctr_templates`: قوالب العقود التي يضيفها المراجع القانوني من «إدارة القوالب»)، و`uninstall.sql` في مجلد الوحدة للإزالة الكاملة (بعد نسخة احتياطية فقط؛ إعادة التركيب بعدها تحتاج منح الصلاحيات للأدوار من جديد) |
| `backend/tests/contracts/` | اختبارات الوحدة |
| `frontend/src/modules/contracts/manifest.ts` | زر "العقود" في القائمة الجانبية ومسار `/contracts` |
| `frontend/src/modules/contracts/ContractsFrame.tsx` | يعرض شاشات العقود داخل المنصة: القائمة الجانبية والشريط العلوي ثابتان، والمحتوى إطار من `/contracts-app/` |
| `contracts-web` في `docker-compose.prod.yml` و`/contracts-app/` في `frontend/nginx.conf` | شاشات العقود — تطبيق مستقل بمستودعه، يستخدم جلسة الدخول نفسها |

**الصلاحيات:** `contracts.access` لازمة مع واحدة على الأقل من: `contracts.create` (إنشاء وتعديل ورفع)، `contracts.review` (مراجعة المرفوع واعتماده)، `contracts.manage` (عرض فقط). للموظف العادي اختاري نطاق "own" مع `contracts.create`.

**التطبيق على خادم بالترتيب:**
1. شغّلي `c0001_contracts.sql` ثم `c0002_templates.sql` (سكربت النشر لا ينبّه لمهاجرات الوحدات). على خادم فيه `c0001` من قبل شغّلي `c0002` وحده؛ تشغيله مرتين آمن، وبدونه تعمل العقود بقوالبها المدمجة وتتعطل «إدارة القوالب» فقط.
2. أضيفي `contracts` إلى `ENABLED_MODULES` في `.env`، ثم `docker compose -f docker-compose.prod.yml up -d backend`.
3. شغّلي واجهة العقود حسب التعليمات أعلى `deploy/update-contracts.sh`.

**التحديث:** أي دمج في الفرع الرئيسي لمستودع العقود يبني صورة جديدة، ويسحبها السيرفر خلال 10 دقائق. لو احتاجت النسخة الجديدة تغييرًا في الخادم الخلفي، انشريه قبلها.

**الإيقاف:** احذفي المفتاح من `ENABLED_MODULES` وأعيدي تشغيل الخادم، ثم احذفي سطر cron وأوقفي الحاوية: `docker compose -f docker-compose.prod.yml stop contracts-web`. البيانات تبقى كما هي.
