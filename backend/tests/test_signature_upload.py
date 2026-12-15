"""
اختبارات رفع صورة التوقيع وإزالة خلفيتها (2026-12-13):
- signature_image_service.clean_signature_image: صور مصنوعة هنا (توقيع على ورق
  نظيف، صورة جوال بظل، ورقة على مكتب، ورقة فاضية، صورة غامقة، ملف مو صورة).
- POST /users/me/signature/clean: الناتج صالح للحفظ كتوقيعي، والحفظ نفسه بالمسار الحالي.
"""

import base64
import io

import cv2
import numpy as np
import pytest
from httpx import AsyncClient
from PIL import Image

from app.services import signature_image_service as svc
from app.services.user_signature_service import validate_signature_image


def _strokes(img: np.ndarray, color: tuple[int, int, int], thickness: int) -> None:
    """توقيع تقريبي: ثلاث منحنيات + نقطة (BGR)."""
    h, w = img.shape[:2]
    t = np.linspace(0, 1, 300)
    for k in range(3):
        x = 0.15 * w + 0.7 * w * t
        y = 0.5 * h + 0.18 * h * np.sin(2 * np.pi * (2 + k) * t + k) * (1 - 0.5 * t)
        cv2.polylines(img, [np.stack([x, y], 1).astype(np.int32)], False, color, thickness, cv2.LINE_AA)
    cv2.circle(img, (int(0.85 * w), int(0.3 * h)), thickness, color, -1, cv2.LINE_AA)


def _paper(h: int, w: int, *, shadow: bool) -> np.ndarray:
    rng = np.random.default_rng(1)
    base = np.full((h, w, 3), 236.0, np.float32)
    if shadow:
        yy, xx = np.mgrid[0:h, 0:w]
        base *= (1.0 - 0.38 * (xx / w) * (yy / h))[..., None]
    base += rng.normal(0, 4, base.shape)
    return np.clip(base, 0, 255).astype(np.uint8)


def _encode(img: np.ndarray, ext: str = ".png") -> bytes:
    ok, buf = cv2.imencode(ext, img)
    assert ok
    return buf.tobytes()


def _decode(data_url: str) -> Image.Image:
    assert data_url.startswith("data:image/png;base64,")
    return Image.open(io.BytesIO(base64.b64decode(data_url.split(",", 1)[1])))


def test_clean_scan_gives_transparent_cropped_png() -> None:
    img = np.full((500, 1200, 3), 255, np.uint8)
    _strokes(img, (20, 20, 20), 4)
    result = svc.clean_signature_image(_encode(img))
    assert validate_signature_image(result) == result  # نفس شروط الحفظ الحالية
    out = _decode(result)
    assert out.mode == "RGBA"
    alpha = np.asarray(out.getchannel("A"))
    assert alpha[0, 0] == 0 and alpha.max() == 255  # الخلفية شفافة والتوقيع ظاهر
    assert out.width <= 900 and out.height <= 360


def test_phone_photo_with_shadow_keeps_ink_color_and_drops_shadow() -> None:
    img = _paper(1200, 1800, shadow=True)
    _strokes(img, (150, 60, 40), 7)  # أزرق (BGR)
    out = _decode(svc.clean_signature_image(_encode(img, ".jpg")))
    rgba = np.asarray(out)
    opaque = rgba[..., 3] > 200
    r, g, b = np.median(rgba[opaque][:, :3], axis=0)
    assert b > r + 40  # بقي أزرق
    # الظل ما صار حبرًا: نسبة الحبر من المساحة المقصوصة معقولة لتوقيع.
    assert opaque.mean() < 0.2


def test_paper_on_dark_desk_has_no_frame() -> None:
    img = np.full((1100, 1500, 3), (35, 45, 60), np.uint8)
    sheet = _paper(800, 1100, shadow=False)
    _strokes(sheet, (25, 25, 30), 6)
    img[150:950, 200:1300] = sheet
    out = _decode(svc.clean_signature_image(_encode(img, ".jpg")))
    alpha = np.asarray(out.getchannel("A"))
    # بدون إطار حافة الورقة: الحواف الخارجية للقص شفافة.
    assert alpha[0, :].max() == 0 and alpha[-1, :].max() == 0
    assert alpha[:, 0].max() == 0 and alpha[:, -1].max() == 0


@pytest.mark.parametrize(
    ("content", "message"),
    [
        (b"", "فارغ"),
        (b"not an image at all", "ليس صورة"),
        (_encode(_paper(900, 1200, shadow=True), ".jpg"), "لم يتم العثور على توقيع"),
        (_encode(np.full((800, 1000, 3), 40, np.uint8)), "غامقة"),
    ],
)
def test_rejects_unusable_images(content: bytes, message: str) -> None:
    with pytest.raises(svc.SignatureImageError, match=message):
        svc.clean_signature_image(content)


def test_rejects_oversized_upload() -> None:
    with pytest.raises(svc.SignatureImageError, match="10 ميجابايت"):
        svc.clean_signature_image(b"0" * (svc.MAX_UPLOAD_BYTES + 1))


def test_rejects_unsupported_format() -> None:
    buffer = io.BytesIO()
    Image.new("RGB", (200, 100), "white").save(buffer, format="GIF")
    with pytest.raises(svc.SignatureImageError, match="غير مدعومة"):
        svc.clean_signature_image(buffer.getvalue())


async def test_clean_endpoint_then_save_as_my_signature(client: AsyncClient, auth_headers) -> None:
    img = np.full((400, 1000, 3), 255, np.uint8)
    _strokes(img, (20, 20, 20), 4)
    response = await client.post(
        "/api/v1/users/me/signature/clean",
        files={"file": ("توقيعي.png", _encode(img), "image/png")},
        headers=auth_headers,
    )
    assert response.status_code == 200, response.text
    image = response.json()["signature_image"]

    # التنظيف ما يحفظ شي بحد ذاته.
    assert (await client.get("/api/v1/users/me/signature", headers=auth_headers)).status_code == 404

    saved = await client.put("/api/v1/users/me/signature", json={"signature_image": image}, headers=auth_headers)
    assert saved.status_code == 200, saved.text


async def test_clean_endpoint_rejects_bad_file_and_requires_login(client: AsyncClient, auth_headers) -> None:
    bad = await client.post(
        "/api/v1/users/me/signature/clean",
        files={"file": ("x.png", b"not an image", "image/png")},
        headers=auth_headers,
    )
    assert bad.status_code == 400
    assert "ليس صورة" in bad.json()["detail"]

    anonymous = await client.post(
        "/api/v1/users/me/signature/clean", files={"file": ("x.png", b"x", "image/png")}
    )
    assert anonymous.status_code == 401
