"""
الهدف:
التحقق من محتوى "المحرر الغني" (الحيثيات، القرار، المناقشة، الفقرتان
اليدويتان) قبل حفظه في meeting_minutes.sections — المحتوى مستند JSON بصيغة
ProseMirror/TipTap: {"type": "doc", "content": [...]}.

المسؤولية:
- قائمة بيضاء صارمة لأنواع العناصر والتنسيقات والخصائص المسموحة: فقرات،
  عناوين، قوائم مرقمة ونقطية، جداول، سطر جديد، نص بتنسيق عريض/مائل/تسطير.
- للمحاضر فقط (allow_styles=True — قرار صاحبة المشروع 2026-11-30): حجم الخط
  ولون الخط (textStyle) والتظليل (highlight). القيم تُطبَّع لصيغة واحدة:
  اللون ‎#rrggbb (أي لون)، والحجم بالنقاط "14pt" ضمن نطاق محدد. القيمة غير
  الصالحة تُسقط بهدوء (لا ترفض الحفظ) لأن اللصق من وورد/المتصفح يجلب صيغًا
  متنوعة — الإسقاط آمن لأنه لا يُبقي أي نص حر في الخصائص.
- إسقاط أي خاصية غير معروفة، ورفض أي عنصر/تنسيق غير مدعوم.
- حدود حجم (عمق، عدد عناصر، طول نص) تمنع إغراق القاعدة.

الأمان: المحتوى لا يُعرض أبدًا كـHTML خام — الواجهة ترسمه بالمحرر نفسه والـPDF
يرسمه عنصرًا عنصرًا — فلا مجال لحقن سكربت. القائمة البيضاء طبقة حماية إضافية.

الأخطاء: EditorContentError برسالة عربية واضحة (تُترجم لـ400 بطبقة الخدمة).
"""

import re
from typing import Any

MAX_DEPTH = 30
MAX_NODES = 20_000
MAX_TEXT_CHARS = 200_000

_ALIGNMENTS = {None, "left", "right", "center", "justify"}
_MARKS = {"bold", "italic", "underline"}
# تنسيقات الشكل (المحاضر فقط): textStyle يحمل اللون والحجم، وhighlight التظليل.
_STYLE_MARKS = {"textStyle", "highlight"}

# نطاق حجم الخط المقبول بالنقاط (القائمة بالواجهة 8–36؛ النطاق أوسع قليلًا
# لاستيعاب اللصق من وورد) — يُقرّب لأقرب نصف نقطة.
FONT_SIZE_MIN_PT = 6.0
FONT_SIZE_MAX_PT = 72.0
_FONT_SIZE_RE = re.compile(r"^\s*(\d{1,3}(?:\.\d{1,3})?)\s*(pt|px)\s*$", re.IGNORECASE)
_HEX_RE = re.compile(r"^#([0-9a-fA-F]{3}|[0-9a-fA-F]{6})$")
_RGB_RE = re.compile(r"^rgba?\(\s*(\d{1,3})\s*,\s*(\d{1,3})\s*,\s*(\d{1,3})\s*(?:,\s*(1|1\.0+)\s*)?\)$", re.IGNORECASE)
_NODE_TYPES = {
    "doc",
    "paragraph",
    "heading",
    "bulletList",
    "orderedList",
    "listItem",
    "table",
    "tableRow",
    "tableHeader",
    "tableCell",
    "hardBreak",
    "text",
}


class EditorContentError(ValueError):
    """محتوى المحرر غير صالح — رسالة عربية جاهزة للعرض."""


def _clean_int(value: Any, *, low: int, high: int, field: str) -> int:
    """
    الهدف: التحقق من عدد صحيح ضمن نطاق.
    المخرجات: العدد. الأخطاء: EditorContentError لو ليس عددًا أو خارج النطاق.
    """
    if isinstance(value, bool) or not isinstance(value, int) or not (low <= value <= high):
        raise EditorContentError(f"قيمة غير صالحة في محتوى المحرر ({field})")
    return value


def clean_color(value: Any) -> str | None:
    """
    الهدف: تطبيع لون إلى ‎#rrggbb (أحرف صغيرة).

    المدخلات: ‎#rgb أو ‎#rrggbb أو rgb(r, g, b) أو rgba(r, g, b, 1) — صيغ المحرر
    واللصق من وورد/المتصفح.
    المخرجات: اللون المطبَّع، أو None لو الصيغة غير مدعومة (أسماء ألوان، شفافية،
    var(...)، أي نص آخر) — فتُسقط الخاصية.
    """
    if not isinstance(value, str):
        return None
    text = value.strip()
    match = _HEX_RE.match(text)
    if match:
        digits = match.group(1)
        if len(digits) == 3:
            digits = "".join(ch * 2 for ch in digits)
        return f"#{digits.lower()}"
    match = _RGB_RE.match(text)
    if match:
        parts = [int(match.group(i)) for i in (1, 2, 3)]
        if all(0 <= part <= 255 for part in parts):
            return "#" + "".join(f"{part:02x}" for part in parts)
    return None


def clean_font_size(value: Any) -> str | None:
    """
    الهدف: تطبيع حجم خط إلى نقاط ("14pt" أو "10.5pt").

    المدخلات: "14pt" أو "18.67px" (البكسل يُحوَّل ×0.75).
    المخرجات: الحجم المطبَّع ضمن [FONT_SIZE_MIN_PT, FONT_SIZE_MAX_PT] مقرّبًا لنصف
    نقطة، أو None لو الصيغة/القيمة غير مقبولة — فتُسقط الخاصية.
    """
    if not isinstance(value, str):
        return None
    match = _FONT_SIZE_RE.match(value)
    if not match:
        return None
    number = float(match.group(1))
    if match.group(2).lower() == "px":
        number *= 0.75
    number = round(number * 2) / 2
    if not (FONT_SIZE_MIN_PT <= number <= FONT_SIZE_MAX_PT):
        return None
    return f"{number:g}pt"


def _clean_style_mark(mark_type: str, attrs: Any) -> dict | None:
    """
    الهدف: تنظيف تنسيق شكل (textStyle/highlight) وإبقاء الخصائص المسموحة فقط.

    المخرجات:
    - textStyle: {"type": "textStyle", "attrs": {"color"?, "fontSize"?}}، أو None لو
      لم يبقَ لون ولا حجم صالح (تنسيق فارغ لا معنى له).
    - highlight: بلونه إن كان صالحًا، وإلا بدون لون (= التظليل الأصفر الافتراضي).
    """
    attrs = attrs if isinstance(attrs, dict) else {}
    if mark_type == "textStyle":
        clean: dict[str, str] = {}
        color = clean_color(attrs.get("color"))
        if color:
            clean["color"] = color
        size = clean_font_size(attrs.get("fontSize"))
        if size:
            clean["fontSize"] = size
        return {"type": "textStyle", "attrs": clean} if clean else None
    color = clean_color(attrs.get("color"))
    return {"type": "highlight", "attrs": {"color": color}} if color else {"type": "highlight"}


def _clean_attrs(node_type: str, attrs: Any) -> dict | None:
    """
    الهدف: إبقاء الخصائص المسموحة فقط لكل نوع عنصر وإسقاط الباقي.
    المدخلات: نوع العنصر، وقاموس الخصائص القادم من الواجهة.
    المخرجات: قاموس الخصائص النظيف، أو None لو لا خصائص.
    الأخطاء: EditorContentError لو قيمة خاصية مسموحة غير صالحة.
    """
    if not isinstance(attrs, dict):
        return None
    clean: dict[str, Any] = {}
    if node_type in ("paragraph", "heading") and "textAlign" in attrs:
        if attrs["textAlign"] not in _ALIGNMENTS:
            raise EditorContentError("محاذاة غير مدعومة في محتوى المحرر")
        if attrs["textAlign"] is not None:
            clean["textAlign"] = attrs["textAlign"]
    if node_type == "heading":
        clean["level"] = _clean_int(attrs.get("level", 2), low=1, high=3, field="level")
    if node_type == "orderedList" and attrs.get("start") is not None:
        clean["start"] = _clean_int(attrs["start"], low=0, high=100_000, field="start")
    if node_type in ("tableCell", "tableHeader"):
        if attrs.get("colspan") is not None:
            clean["colspan"] = _clean_int(attrs["colspan"], low=1, high=50, field="colspan")
        if attrs.get("rowspan") is not None:
            clean["rowspan"] = _clean_int(attrs["rowspan"], low=1, high=500, field="rowspan")
        widths = attrs.get("colwidth")
        if widths is not None:
            if not isinstance(widths, list) or len(widths) > 50:
                raise EditorContentError("عرض أعمدة غير صالح في جدول المحرر")
            clean["colwidth"] = [_clean_int(w, low=1, high=5000, field="colwidth") for w in widths]
    return clean or None


def validate_editor_doc(value: Any, *, allow_styles: bool = False) -> dict | None:
    """
    الهدف: التحقق من مستند محرر كامل وتنظيفه قبل الحفظ.

    المدخلات:
    - value — None (محتوى فارغ) أو {"type": "doc", "content": [...]}.
    - allow_styles — السماح بحجم الخط واللون والتظليل (محرر المحاضر فقط؛ رسائل
      التذاكر تبقى بالتنسيقات الأساسية فترفض هذه التنسيقات كما كانت).
    المخرجات: نسخة نظيفة من المستند، أو None لو فارغ.
    الأخطاء: EditorContentError لو البنية/الأنواع/الحجم غير مقبولة.
    بلا تأثيرات جانبية (لا يعدّل المدخل).
    """
    if value is None:
        return None
    if not isinstance(value, dict) or value.get("type") != "doc":
        raise EditorContentError("صيغة محتوى المحرر غير صالحة")

    counters = {"nodes": 0, "chars": 0}

    def clean_node(node: Any, depth: int) -> dict:
        if depth > MAX_DEPTH:
            raise EditorContentError("محتوى المحرر متداخل أكثر من اللازم")
        if not isinstance(node, dict):
            raise EditorContentError("صيغة محتوى المحرر غير صالحة")
        node_type = node.get("type")
        if node_type not in _NODE_TYPES:
            raise EditorContentError("محتوى المحرر يحتوي عناصر غير مدعومة")
        counters["nodes"] += 1
        if counters["nodes"] > MAX_NODES:
            raise EditorContentError("محتوى المحرر أكبر من الحد المسموح")

        out: dict[str, Any] = {"type": node_type}
        if node_type == "text":
            text = node.get("text")
            if not isinstance(text, str) or not text:
                raise EditorContentError("نص فارغ أو غير صالح في محتوى المحرر")
            counters["chars"] += len(text)
            if counters["chars"] > MAX_TEXT_CHARS:
                raise EditorContentError("نص المحرر أطول من الحد المسموح")
            out["text"] = text
            marks = node.get("marks")
            if marks:
                if not isinstance(marks, list):
                    raise EditorContentError("تنسيق غير صالح في محتوى المحرر")
                clean_marks: list[dict] = []
                seen: set[str] = set()
                for mark in marks:
                    mark_type = mark.get("type") if isinstance(mark, dict) else None
                    if mark_type in _MARKS:
                        clean_mark: dict | None = {"type": mark_type}
                    elif allow_styles and mark_type in _STYLE_MARKS:
                        clean_mark = _clean_style_mark(mark_type, mark.get("attrs"))
                    else:
                        raise EditorContentError("تنسيق نص غير مدعوم في محتوى المحرر")
                    # تنسيق واحد من كل نوع (أول ظهور) — والفارغ بعد التنظيف يُسقط.
                    if clean_mark and mark_type not in seen:
                        seen.add(mark_type)
                        clean_marks.append(clean_mark)
                if clean_marks:
                    out["marks"] = clean_marks
            return out

        attrs = _clean_attrs(node_type, node.get("attrs"))
        if attrs:
            out["attrs"] = attrs
        children = node.get("content")
        if children is not None:
            if not isinstance(children, list):
                raise EditorContentError("صيغة محتوى المحرر غير صالحة")
            out["content"] = [clean_node(child, depth + 1) for child in children]
        return out

    cleaned = clean_node(value, 0)
    return None if is_empty_doc(cleaned) else cleaned


def iter_text(node: dict | None):
    """
    الهدف: كل النصوص داخل مستند/عنصر محرر (بالترتيب).
    المدخلات: عنصر محرر أو None. المخرجات: مولّد نصوص.
    """
    if not node:
        return
    if node.get("type") == "text":
        yield node.get("text", "")
        return
    for child in node.get("content") or []:
        yield from iter_text(child)


def is_empty_doc(doc: dict | None) -> bool:
    """
    الهدف: هل المستند فارغ فعليًا (بلا أي نص ولا جدول)؟ — يُستخدم لقرار حذف
    موضوع لم يُكتب فيه شيء، ولعرض النص الإرشادي.
    """
    if not doc:
        return True
    if any(text.strip() for text in iter_text(doc)):
        return False

    def has_table(node: dict) -> bool:
        return node.get("type") == "table" or any(has_table(c) for c in node.get("content") or [])

    return not has_table(doc)
