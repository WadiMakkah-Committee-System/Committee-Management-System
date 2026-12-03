"""
الهدف:
نقاط التوسعة (Extension Points) في النواة — أماكن مسمّاة تستطيع الوحدات
المفعلة أن تضيف فيها سلوكًا، بدل جمل "إذا كانت الوحدة مفعلة" المبعثرة.

المسؤولية:
- سجل بسيط: اسم نقطة ← قائمة دوال سجّلتها الوحدات.
- النواة تمرّ على القائمة (قد تكون فارغة) دون أن تعرف أي وحدة سجّلت ماذا.

قواعد العمل:
- التسجيل يتم فقط داخل manifest.register() للوحدة، أي عند التشغيل.
- لا توجد نقاط مستخدمة في المرحلة 0؛ تُضاف أسماؤها هنا عند الحاجة
  في المراحل التالية، مع توثيق شكل الدالة المتوقع لكل نقطة.

التشبيه: مسامير في الجدار — الوحدة تعلّق عليها، وإن لم تعلّق شيئًا بقيت فارغة.
"""

from collections import defaultdict
from collections.abc import Callable
from typing import Any

_registry: dict[str, list[Callable[..., Any]]] = defaultdict(list)


def register_extension(point: str, handler: Callable[..., Any]) -> None:
    """
    الهدف: تسجيل دالة على نقطة توسعة.
    المدخلات: point — اسم النقطة (مثل "tasks.my_tasks.extra")، handler — الدالة.
    التأثيرات الجانبية: تعديل السجل في الذاكرة (عند التشغيل فقط).
    """
    _registry[point].append(handler)


def get_extensions(point: str) -> list[Callable[..., Any]]:
    """
    الهدف: الدوال المسجلة على نقطة توسعة.
    المدخلات: point — اسم النقطة.
    المخرجات: نسخة من القائمة (فارغة إذا لم تسجل أي وحدة شيئًا).
    """
    return list(_registry.get(point, ()))
