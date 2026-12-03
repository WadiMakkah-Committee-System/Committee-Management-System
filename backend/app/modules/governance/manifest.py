"""
الهدف:
تعريف وحدة الحوكمة للسجل (app/core/modules/registry.py).

المسؤولية:
- register(api_router): تسجيل راوتر الوحدة على /api/v1 عند تفعيلها فقط.

ملاحظة: الاستيراد داخل الدالة عمدًا، فلا يُحمَّل كود الوحدة إلا عند التفعيل.
"""

from fastapi import APIRouter

#: مفتاح الوحدة — يطابق ENABLED_MODULES وعمود permissions.module_key.
MODULE_KEY = "governance"


def register(api_router: APIRouter) -> None:
    """
    الهدف: تسجيل مسارات الوحدة.
    المدخلات: api_router — راوتر /api/v1 الرئيسي.
    التأثيرات الجانبية: إضافة مسارات /api/v1/governance/*.
    """
    from app.modules.governance.api import router
    from app.modules.governance.referral_api import router as referral_router
    from app.modules.governance.task_api import router as task_router

    # راوتر المهام أولًا: مساراته محمية بالعضوية والصلاحيات لكل مهمة، وليس بـ gov.routes.manage.
    api_router.include_router(task_router)
    api_router.include_router(referral_router)
    api_router.include_router(router)
