"""
الهدف:
تنظيف صورة توقيع يرفعها المستخدم (طلب صاحب المشروع 2026-12-13: "خيار إني
أرفع صورة تكون توقيعي، وتشيل منها الخلفية"): صورة جوال أو سكانر لتوقيع على
ورقة ← توقيع PNG بخلفية شفافة، مقصوص حول التوقيع، بنفس صيغة التوقيع المرسوم
(data:image/png;base64) فيُحفظ ويُستخدم بالمحاضر بدون أي تغيير بقاعدة البيانات.

المسؤولية:
- التحقق من الملف (صورة PNG/JPG/WEBP حقيقية، الحجم والأبعاد معقولة).
- فصل الحبر عن الورق وإزالة الخلفية، ثم القص وتصغير المقاس.
- ما يحفظ شي: الحفظ يمر بالمسارات الحالية (توقيعي/التوقيع على المحضر) بعد ما
  يشوف المستخدم المعاينة ويعتمدها.

الطريقة (OpenCV — مكتبة جاهزة مفتوحة المصدر، رخصة Apache 2.0):
1. تقدير لون الورق في كل منطقة من الصورة (dilate + medianBlur): الحبر رفيع
   فيختفي، ويبقى الورق مع ظل الجوال والإضاءة غير المتساوية.
2. قسمة الصورة على الورق المقدَّر ← "غمقان" كل نقطة مقارنة بالورق حولها، فالظل
   ما يُحسب حبرًا.
3. عتبة Otsu التلقائية تحدد حد الحبر، مع حواف ناعمة (شفافية متدرجة) بدل قص حاد.
4. لو الورقة ما تعبّي الصورة (مصوّرة على مكتب مثلًا): نحدد الورقة (أكبر منطقة
   فاتحة) ونتجاهل كل شي برّاها، وإلا حافة الورقة تطلع إطارًا حول التوقيع.
5. حذف النقاط الصغيرة المتناثرة (connectedComponentsWithStats).
6. لون واحد للتوقيع = لون الحبر الغالب (يبقى الأزرق أزرق والأسود أسود).

ليش مو مكتبات إزالة الخلفية بالذكاء الاصطناعي؟ مصممة لصور الأشخاص والمنتجات،
وتمسح خطوط القلم الرفيعة، وثقيلة على الخادم.

حدود معروفة: الورق المسطّر أو الملوّن بقوة ممكن تظهر خطوطه جزءًا من التوقيع —
المستخدم يشوف المعاينة قبل الحفظ ويقدر يختار صورة ثانية.
"""

from __future__ import annotations

import base64
import io

import cv2
import numpy as np
from PIL import Image, ImageOps, UnidentifiedImageError

from app.services.user_signature_service import MAX_IMAGE_CHARS

MAX_UPLOAD_BYTES = 10 * 1024 * 1024
"""أقصى حجم لصورة التوقيع المرفوعة (صورة جوال عادية أقل من 5 ميجابايت)."""

MAX_SOURCE_PIXELS = 40_000_000
"""أقصى أبعاد للصورة الأصلية (حماية من الصور المضغوطة اللي تنفجر بالذاكرة)."""

_WORK_MAX_SIDE = 1600
_OUT_MAX_SIZE = (900, 360)
_ALLOWED_FORMATS = {"PNG", "JPEG", "WEBP"}
_MIN_INK_PIXELS = 60
_MAX_INK_FRACTION = 0.25
_PADDING = 12
_MIN_PAPER_LEVEL = 100
"""أقل سطوع للورق (0–255): أغمق من كذا يعني مو ورقة بيضاء أو الإضاءة ما تكفي."""


class SignatureImageError(ValueError):
    """الصورة ما تصلح توقيعًا — الرسالة بالعربي تُعرض للمستخدم (400)."""


def _load_rgb(content: bytes) -> np.ndarray:
    """يفتح الصورة بعد التحقق منها، ويرجعها RGB (الشفافية تصير بيضاء) بأبعاد عمل أصغر."""
    if not content:
        raise SignatureImageError("الملف فارغ.")
    if len(content) > MAX_UPLOAD_BYTES:
        raise SignatureImageError("حجم الصورة يتجاوز 10 ميجابايت.")
    try:
        with Image.open(io.BytesIO(content)) as probe:
            image_format = probe.format
            width, height = probe.size
    except (UnidentifiedImageError, OSError) as exc:
        raise SignatureImageError("الملف ليس صورة صالحة. الصيغ المسموحة: PNG وJPG وWEBP.") from exc
    if image_format not in _ALLOWED_FORMATS:
        raise SignatureImageError("صيغة الصورة غير مدعومة. الصيغ المسموحة: PNG وJPG وWEBP.")
    if width * height > MAX_SOURCE_PIXELS:
        raise SignatureImageError("أبعاد الصورة كبيرة جدًا.")

    try:
        image = Image.open(io.BytesIO(content))
        image.draft("RGB", (_WORK_MAX_SIDE, _WORK_MAX_SIDE))  # JPEG: فك ضغط بمقاس أصغر مباشرة (أخف على الذاكرة)
        image = ImageOps.exif_transpose(image)  # صور الجوال: الاتجاه الصحيح
        if image.mode in ("RGBA", "LA") or (image.mode == "P" and "transparency" in image.info):
            rgba = image.convert("RGBA")
            white = Image.new("RGBA", rgba.size, (255, 255, 255, 255))
            white.alpha_composite(rgba)
            image = white
        image = image.convert("RGB")
        image.thumbnail((_WORK_MAX_SIDE, _WORK_MAX_SIDE))
        return np.asarray(image)
    except (OSError, ValueError) as exc:
        raise SignatureImageError("تعذّر قراءة الصورة. يُرجى اختيار صورة أخرى.") from exc


def _odd(value: int) -> int:
    return value if value % 2 == 1 else value + 1


def _paper_mask(gray: np.ndarray, margin: int) -> np.ndarray | None:
    """
    الورقة لما تكون مصوّرة على خلفية أغمق (مكتب): أكبر منطقة فاتحة بعد سد
    فراغات الحبر داخلها، وتقليص حوافها بمقدار margin.
    المخرجات: قناع 0/1، أو None لو الورقة تعبّي الصورة تقريبًا (الحالة العادية).
    """
    _, bright = cv2.threshold(gray, 0, 1, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
    count, labels, stats, _ = cv2.connectedComponentsWithStats(bright.astype(np.uint8), connectivity=8)
    if count <= 1:
        return None
    largest = 1 + int(np.argmax(stats[1:, cv2.CC_STAT_AREA]))
    # سد الفراغات (الحبر داخل الورقة): كل منطقة غامقة ما توصل لحافة الصورة تعتبر من الورقة.
    height, width = gray.shape
    padded = np.zeros((height + 2, width + 2), np.uint8)
    padded[1:-1, 1:-1] = labels == largest
    cv2.floodFill(padded, np.zeros((height + 4, width + 4), np.uint8), (0, 0), 2)
    sheet = (padded[1:-1, 1:-1] != 2).astype(np.uint8)
    if sheet.mean() > 0.97:
        return None
    # اللي برّا "الورقة" لازم يكون أغمق منها بوضوح (مكتب). لو قريب منها فهو نفس
    # الورقة بظل الجوال، وما نقصه.
    inside = float(np.median(gray[sheet == 1]))
    outside = float(np.median(gray[sheet == 0]))
    if outside > inside * 0.6:
        return None
    return cv2.erode(sheet, np.ones((3, 3), np.uint8), iterations=margin)


def _ink_alpha(rgb: np.ndarray) -> tuple[np.ndarray, int]:
    """
    شفافية كل نقطة (0 ورق ← 1 حبر) بعد تعويض الظل، مع حذف النقاط المتناثرة.
    المخرجات: (مصفوفة float32 بنفس أبعاد الصورة، مساحة الورقة بالنقاط).
    الأخطاء: SignatureImageError لو الورقة غامقة جدًا (مو صورة توقيع على ورق، أو إضاءة سيئة).
    """
    gray = cv2.cvtColor(rgb, cv2.COLOR_RGB2GRAY)
    short_side = min(gray.shape)

    # 1) لون الورق المحلي: التمدد يمسح الخطوط الرفيعة الغامقة، والوسيط ينعّم الناتج.
    kernel = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (_odd(max(9, short_side // 40)),) * 2)
    paper = cv2.dilate(gray, kernel)
    paper = cv2.medianBlur(paper, _odd(max(5, short_side // 30)) if short_side >= 64 else 5)

    # 2) غمقان كل نقطة مقارنة بالورق حولها (0..255).
    darkness = 255.0 * (1.0 - gray.astype(np.float32) / np.maximum(paper.astype(np.float32), 1.0))
    darkness = np.clip(darkness, 0, 255).astype(np.uint8)

    # 3) حد الحبر تلقائيًا (Otsu)، مع حد أدنى عشان حبيبات الورق والضغط ما تُحسب حبرًا.
    otsu, _ = cv2.threshold(darkness, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
    threshold = max(float(otsu), 40.0)
    low, high = threshold * 0.6, min(threshold * 1.5, 255.0)
    alpha = np.clip((darkness.astype(np.float32) - low) / max(high - low, 1.0), 0.0, 1.0)

    # 4) الورقة المصوّرة على مكتب: تجاهل كل شي برّا الورقة (مع هامش بعرض نافذة تقدير الورق).
    sheet = _paper_mask(gray, margin=kernel.shape[0])
    if sheet is not None:
        darkness = darkness * sheet
        alpha = alpha * sheet
    region = sheet.astype(bool) if sheet is not None else np.ones(gray.shape, bool)
    region_pixels = int(region.sum())
    if region_pixels == 0 or float(np.median(gray[region])) < _MIN_PAPER_LEVEL:
        raise SignatureImageError("الصورة غامقة جدًا. يُرجى تصوير التوقيع على ورقة بيضاء وبإضاءة جيدة.")

    # 5) حذف النقاط الصغيرة: نحتفظ بالأجزاء اللي مساحتها معقولة مقارنة بالتوقيع كله.
    solid = (darkness >= threshold).astype(np.uint8)
    count, labels, stats, _ = cv2.connectedComponentsWithStats(solid, connectivity=8)
    if count <= 1:
        return np.zeros_like(alpha), region_pixels
    areas = stats[1:, cv2.CC_STAT_AREA]
    min_area = max(8, int(areas.sum() * 0.002))
    keep = np.zeros(count, dtype=bool)
    keep[1:] = areas >= min_area
    kept = keep[labels].astype(np.uint8)
    # الحواف الناعمة حول الأجزاء المحتفظ بها فقط.
    kept = cv2.dilate(kept, np.ones((3, 3), np.uint8), iterations=2)
    return alpha * kept, region_pixels


def _ink_color(rgb: np.ndarray, alpha: np.ndarray) -> tuple[int, int, int]:
    """لون الحبر الغالب (وسيط النقاط الواضحة)، مع تغميقه لو كان فاتحًا."""
    strong = alpha > 0.85
    if strong.sum() < 10:
        strong = alpha > 0.5
    color = np.median(rgb[strong], axis=0) if strong.any() else np.array([15, 23, 42])
    luminance = 0.299 * color[0] + 0.587 * color[1] + 0.114 * color[2]
    if luminance > 110:  # حبر باهت بالتصوير ← أغمق بنفس الدرجة اللونية
        color = color * (110.0 / luminance)
    r, g, b = (int(round(c)) for c in color)
    return r, g, b


def _encode_png_data_url(image: Image.Image) -> str:
    """PNG بصيغة data URL ضمن حد حجم التوقيع المحفوظ (يصغّر لو احتاج)."""
    while True:
        buffer = io.BytesIO()
        image.save(buffer, format="PNG")
        data_url = "data:image/png;base64," + base64.b64encode(buffer.getvalue()).decode("ascii")
        if len(data_url) <= MAX_IMAGE_CHARS or min(image.size) < 60:
            return data_url
        image = image.resize((int(image.width * 0.75), int(image.height * 0.75)), Image.Resampling.LANCZOS)


def clean_signature_image(content: bytes) -> str:
    """
    الهدف: صورة توقيع مرفوعة ← توقيع PNG بخلفية شفافة (data URL).

    المدخلات: content — محتوى الملف المرفوع.
    المخرجات: data:image/png;base64,... (≤ MAX_IMAGE_CHARS، صالح لـ validate_signature_image).
    التأثيرات الجانبية: لا شيء (معالجة بالذاكرة فقط).
    الأخطاء: SignatureImageError — ملف غير صالح، أو ما فيه توقيع واضح، أو الصورة
    مو لتوقيع (مثل صورة شخص أو صورة غامقة كاملة).
    """
    rgb = _load_rgb(content)
    alpha, region_pixels = _ink_alpha(rgb)

    ink = alpha > 0.5
    ink_pixels = int(ink.sum())
    if ink_pixels < _MIN_INK_PIXELS:
        raise SignatureImageError(
            "لم يتم العثور على توقيع واضح في الصورة. يُرجى تصوير التوقيع على ورقة بيضاء وبإضاءة جيدة."
        )
    if ink_pixels / region_pixels > _MAX_INK_FRACTION:
        raise SignatureImageError(
            "لا تبدو الصورة صورة توقيع. يُرجى تصوير التوقيع وحده على ورقة بيضاء."
        )

    rows = np.flatnonzero(ink.any(axis=1))
    cols = np.flatnonzero(ink.any(axis=0))
    top = max(int(rows[0]) - _PADDING, 0)
    bottom = min(int(rows[-1]) + _PADDING + 1, alpha.shape[0])
    left = max(int(cols[0]) - _PADDING, 0)
    right = min(int(cols[-1]) + _PADDING + 1, alpha.shape[1])

    r, g, b = _ink_color(rgb, alpha)
    crop_alpha = alpha[top:bottom, left:right]
    rgba = np.empty((*crop_alpha.shape, 4), dtype=np.uint8)
    rgba[..., 0], rgba[..., 1], rgba[..., 2] = r, g, b
    rgba[..., 3] = np.round(crop_alpha * 255).astype(np.uint8)

    image = Image.fromarray(rgba)  # (h, w, 4) uint8 ⇒ RGBA
    image.thumbnail(_OUT_MAX_SIZE, Image.Resampling.LANCZOS)
    return _encode_png_data_url(image)
