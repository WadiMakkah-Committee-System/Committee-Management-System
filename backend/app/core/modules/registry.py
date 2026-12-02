"""
الهدف:
سجل الوحدات القابلة للتفعيل والإيقاف (Module Registry) — المرحلة 0 من خطة
وحدة الإسناد والإحالة الحوكمية (2026-12-02).

المسؤولية:
- قراءة الوحدات المفعلة من الإعداد ENABLED_MODULES مرة واحدة عند تشغيل
  الخادم (لا استعلام ولا قراءة إعداد مع كل طلب — شرط الأداء).
- تحميل كل وحدة مفعلة من app/modules/<key> وتسجيل راوتراتها.
- توفير أدوات بسيطة تستخدمها النواة: is_module_enabled، is_permission_active،
  require_module.

قواعد العمل:
- الوحدة غير المفعلة لا تُستورد إطلاقًا، فلا تُسجَّل مساراتها (404) ولا
  يُحمَّل كودها في الذاكرة.
- صلاحية تملكها وحدة غير مفعلة تُعامل كأنها غير موجودة (لا تظهر ولا تمنح شيئًا)،
  لكن ربطها بالأدوار يبقى محفوظًا بقاعدة البيانات، فإعادة التفعيل ترجعها كما كانت.
- اسم وحدة غير موجود بالمجلد = خطأ واضح عند التشغيل بدل تجاهل صامت.

الاعتماديات: app.core.config.settings.ENABLED_MODULES.

ملاحظة: النواة لا تستورد app.modules بشكل ثابت أبدًا (يمنعه import-linter —
راجعي backend/.importlinter). التحميل هنا ديناميكي عبر importlib فقط.
"""

import importlib
import logging
import re

from fastapi import APIRouter, Depends, HTTPException, status

from app.core.config import settings

logger = logging.getLogger(__name__)

#: مفتاح الوحدة: حروف إنجليزية صغيرة وأرقام وشرطة سفلية فقط (اسم مجلد بايثون صالح).
_MODULE_KEY_PATTERN = re.compile(r"^[a-z][a-z0-9_]{0,49}$")


def _parse_enabled_modules(raw: str) -> frozenset[str]:
    """
    الهدف: تحويل نص الإعداد (مثل "governance,other") إلى مجموعة مفاتيح.

    المدخلات: raw — قيمة ENABLED_MODULES كما هي (قد تكون فارغة).
    المخرجات: frozenset بالمفاتيح بعد إزالة المسافات والتكرار.
    الأخطاء المحتملة: ValueError إذا كان أحد المفاتيح بصيغة غير صالحة.
    """
    keys = {part.strip().lower() for part in raw.split(",") if part.strip()}
    invalid = sorted(k for k in keys if not _MODULE_KEY_PATTERN.match(k))
    if invalid:
        raise ValueError(f"ENABLED_MODULES يحتوي مفاتيح غير صالحة: {', '.join(invalid)}")
    return frozenset(keys)


#: الوحدات المفعلة — تُحسب مرة واحدة عند استيراد الملف (تشغيل الخادم).
ENABLED_MODULES: frozenset[str] = _parse_enabled_modules(settings.ENABLED_MODULES)


def is_module_enabled(key: str) -> bool:
    """
    الهدف: هل الوحدة مفعلة في هذا الخادم؟
    المدخلات: key — مفتاح الوحدة (مثل "governance").
    المخرجات: True/False. بلا أي استعلام (قراءة من الذاكرة فقط).
    """
    return key in ENABLED_MODULES


def enabled_modules() -> list[str]:
    """
    الهدف: قائمة الوحدات المفعلة مرتبة (تُرسل مع /users/me للواجهة).
    المخرجات: list[str] — فارغة إذا لم تُفعَّل أي وحدة. بلا أي استعلام.
    """
    return sorted(ENABLED_MODULES)


def is_permission_active(module_key: str | None) -> bool:
    """
    الهدف: هل صلاحية ما فعّالة الآن؟
    المدخلات: module_key — عمود permissions.module_key (None = صلاحية نواة).
    المخرجات: True لصلاحيات النواة دائمًا، ولصلاحيات الوحدة فقط إذا كانت مفعلة.
    """
    return module_key is None or module_key in ENABLED_MODULES


def require_module(key: str):
    """
    الهدف: اعتمادية (Dependency) تُوضع على راوتر الوحدة كاملًا كحماية ثانية.

    المسؤولية: ترجع 404 إذا كانت الوحدة غير مفعلة — حتى لو سُجّل راوترها
    بالخطأ. الحماية الأولى هي أن الراوتر لا يُسجَّل أصلًا (load_modules).

    المدخلات: key — مفتاح الوحدة.
    المخرجات: كائن Depends يُمرَّر لـ APIRouter(dependencies=[...]).
    الأخطاء المحتملة: HTTPException 404.
    """

    async def _checker() -> None:
        if key not in ENABLED_MODULES:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="غير موجود")

    return Depends(_checker)


def load_modules(api_router: APIRouter) -> list[str]:
    """
    الهدف: تحميل الوحدات المفعلة وتسجيل راوتراتها على راوتر الـAPI الرئيسي.

    المسؤولية: لكل مفتاح في ENABLED_MODULES يستورد app.modules.<key>.manifest
    ويستدعي register(api_router) منه.

    المدخلات: api_router — راوتر /api/v1 الرئيسي.
    المخرجات: قائمة المفاتيح التي حُمّلت (مرتبة).
    التأثيرات الجانبية: إضافة مسارات للراوتر، وتسجيل نقاط توسعة إن وُجدت.
    الأخطاء المحتملة: RuntimeError إذا كانت الوحدة مفعلة لكن مجلدها أو
    manifest.register غير موجود — نفشل عند التشغيل بوضوح بدل سلوك ناقص.
    """
    loaded: list[str] = []
    for key in sorted(ENABLED_MODULES):
        try:
            manifest = importlib.import_module(f"app.modules.{key}.manifest")
        except ModuleNotFoundError as exc:
            raise RuntimeError(
                f"الوحدة '{key}' مفعلة في ENABLED_MODULES لكن app/modules/{key}/manifest.py غير موجود"
            ) from exc
        register = getattr(manifest, "register", None)
        if not callable(register):
            raise RuntimeError(f"الوحدة '{key}' لا تعرّف الدالة register(api_router) في manifest.py")
        register(api_router)
        loaded.append(key)
        logger.info("Module loaded: %s", key)
    return loaded
