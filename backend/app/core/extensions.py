"""
الهدف:
نقاط التوسعة (Extension Points) في النواة — أماكن مسمّاة تستطيع الوحدات
المفعلة أن تضيف فيها سلوكًا، بدل جمل "إذا كانت الوحدة مفعلة" المبعثرة.

المسؤولية:
- سجل بسيط: اسم نقطة ← قائمة دوال سجّلتها الوحدات.
- النواة تمرّ على القائمة (قد تكون فارغة) دون أن تعرف أي وحدة سجّلت ماذا.

قواعد العمل:
- التسجيل يتم فقط داخل manifest.register() للوحدة، أي عند التشغيل.
- كل نقطة موثّقة في POINTS أدناه مع شكل الدالة المتوقع.
- تسجيل نفس الدالة على نفس النقطة مرتين لا يكررها (آمن لو استُدعي التسجيل
  أكثر من مرة، مثل الاختبارات).

النقاط المعرّفة (2026-12-06 — إسناد القرارات في وحدة الحوكمة):
- DECISION_DATES_OPTIONAL = "decisions.dates_optional"
  الشكل: () -> bool. إذا رجعت أي دالة True، يصير تاريخا بداية القرار ونهايته
  اختياريين عند الإنشاء والتعديل (decision_service.crud). بدون أي دالة: مطلوبان
  كما في SRS (FR-DEC-005).
- USER_PROFILE_FLAGS = "users.profile.flags"
  الشكل: async (db: AsyncSession, user: User) -> dict[str, bool]. تُدمج النتائج في
  feature_flags داخل /users/me (api/v1/users.build_my_profile)، والواجهة تقرأها
  لإظهار عناصر تخص وحدة (مثل رابط "القرارات" لمن وصله قرار مسند). للعرض فقط —
  الحماية الفعلية في الباك إند.

التشبيه: مسامير في الجدار — الوحدة تعلّق عليها، وإن لم تعلّق شيئًا بقيت فارغة.
"""

from collections import defaultdict
from collections.abc import Callable
from typing import Any

DECISION_DATES_OPTIONAL = "decisions.dates_optional"
USER_PROFILE_FLAGS = "users.profile.flags"

_registry: dict[str, list[Callable[..., Any]]] = defaultdict(list)


def register_extension(point: str, handler: Callable[..., Any]) -> None:
    """
    الهدف: تسجيل دالة على نقطة توسعة.
    المدخلات: point — اسم النقطة (مثل DECISION_DATES_OPTIONAL)، handler — الدالة.
    التأثيرات الجانبية: تعديل السجل في الذاكرة (عند التشغيل فقط). لا تكرار لنفس الدالة.
    """
    if handler not in _registry[point]:
        _registry[point].append(handler)


def get_extensions(point: str) -> list[Callable[..., Any]]:
    """
    الهدف: الدوال المسجلة على نقطة توسعة.
    المدخلات: point — اسم النقطة.
    المخرجات: نسخة من القائمة (فارغة إذا لم تسجل أي وحدة شيئًا).
    """
    return list(_registry.get(point, ()))


def unregister_extension(point: str, handler: Callable[..., Any]) -> None:
    """
    الهدف: إزالة دالة من نقطة توسعة — للاختبارات فقط (تشغيل النواة "بدون وحدة"
    بعد اختبار سجّلها). لا تُستدعى في التشغيل العادي.
    """
    if handler in _registry.get(point, []):
        _registry[point].remove(handler)


def decision_dates_optional() -> bool:
    """
    الهدف: هل تاريخا القرار اختياريان الآن؟ (نقطة DECISION_DATES_OPTIONAL)
    المخرجات: True إذا سجّلت وحدة مفعلة ذلك، وإلا False (سلوك SRS الأصلي).
    بلا أي استعلام — قراءة من الذاكرة فقط.
    """
    return any(handler() for handler in get_extensions(DECISION_DATES_OPTIONAL))
