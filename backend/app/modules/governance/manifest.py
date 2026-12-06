"""
الهدف:
تعريف وحدة الحوكمة للسجل (app/core/modules/registry.py).

المسؤولية:
- register(api_router): تسجيل راوترات الوحدة على /api/v1 ونقاط التوسعة، عند تفعيلها فقط.
- register_extensions(): نقاط التوسعة في النواة (تستدعيها register، والاختبارات).

ملاحظة: الاستيراد داخل الدوال عمدًا، فلا يُحمَّل كود الوحدة إلا عند التفعيل.
"""

from fastapi import APIRouter

#: مفتاح الوحدة — يطابق ENABLED_MODULES وعمود permissions.module_key.
MODULE_KEY = "governance"


def register(api_router: APIRouter) -> None:
    """
    الهدف: تسجيل مسارات الوحدة ونقاط توسعتها.
    المدخلات: api_router — راوتر /api/v1 الرئيسي.
    التأثيرات الجانبية: إضافة مسارات /api/v1/governance/*، وتسجيل نقاط التوسعة.
    """
    from app.modules.governance.api import router
    from app.modules.governance.decision_api import router as decision_router
    from app.modules.governance.task_api import router as task_router

    # راوترا المهام والقرارات أولًا: مساراتهما محمية بالعضوية والصلاحيات لكل عنصر،
    # وليس بـ gov.routes.manage (اللي على راوتر الجهات والمسارات كاملًا).
    api_router.include_router(task_router)
    api_router.include_router(decision_router)
    api_router.include_router(router)
    register_extensions()


def register_extensions() -> None:
    """
    الهدف: نقاط التوسعة في النواة (app/core/extensions.py) — إسناد القرارات (g0004):
    - decisions.dates_optional: تاريخا القرار اختياريان ما دامت الوحدة مفعلة.
    - users.profile.flags: أعلام /users/me (التاريخ الاختياري، ووجود قرارات واردة).
    آمنة للاستدعاء أكثر من مرة (التسجيل ما يتكرر).
    """
    from app.core.extensions import DECISION_DATES_OPTIONAL, USER_PROFILE_FLAGS, register_extension
    from app.modules.governance import decision_services

    register_extension(DECISION_DATES_OPTIONAL, decision_services.decision_dates_optional)
    register_extension(USER_PROFILE_FLAGS, decision_services.profile_flags)
