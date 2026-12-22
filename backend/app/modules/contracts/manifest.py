"""
الهدف:
تعريف وحدة العقود للسجل (app/core/modules/registry.py).

المسؤولية:
- register(api_router): تسجيل راوترَي الوحدة (العقود والقوالب) على /api/v1 عند تفعيلها فقط.

ملاحظة: الاستيراد داخل الدالة عمدًا، فلا يُحمَّل كود الوحدة إلا عند التفعيل.
"""

from fastapi import APIRouter

#: مفتاح الوحدة — يطابق ENABLED_MODULES وعمود permissions.module_key.
MODULE_KEY = "contracts"


def register(api_router: APIRouter) -> None:
    """إضافة مسارات /api/v1/contracts و/api/v1/contract-templates إلى الراوتر الرئيسي."""
    from app.modules.contracts.api import router
    from app.modules.contracts.templates_api import router as templates_router

    api_router.include_router(router)
    api_router.include_router(templates_router)
