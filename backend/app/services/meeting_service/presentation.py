"""
الهدف:
"عرض للحضور" داخل غرفة الاجتماع (طلب 2026-11-30): ملف مرفق بالاجتماع (عادةً
ملف بند) يُعرض بالمساحة الكبيرة عند كل الحاضرين، والعارض يقلّب الصفحات.

المسؤولية:
- presentable_kind: هل الملف قابل للعرض، وكيف (PDF / صورة / Office يُحوَّل).
- get_attachment_preview: نسخة العرض من المرفق — PDF أو صورة كما هي، وWord/
  PowerPoint تُحوَّل لـPDF مرة واحدة وتُحفظ (previews/<document_id>.pdf) فكل
  الحضور اللي يفتحون العرض بنفس اللحظة ما يعيدون التحويل.
- get_presentable_attachment: التحقق إن الملف تابع لهذا الاجتماع وقابل للعرض —
  تستدعيها قناة الاجتماع اللحظية قبل بث "بدأ العرض" (بدون فحص صلاحية هنا؛
  المستدعي يفحص صلاحية إدارة الأجندة).

قرارات:
- الصلاحية لفتح نسخة العرض = نفس تحميل المرفق (meetings.attachments.view) —
  لأنها نفس المحتوى بصيغة ثانية (get_attachment_download يفحصها).
  استثناء (مراجعة 2026-11-30): الملف **المعروض الآن** بهذا الاجتماع يفتحه أي حاضر
  يملك دخول الاجتماع (meetings.join) — مثل مشاركة الشاشة اللي توصل لكل الحاضرين
  بدون صلاحية مرفقات. بدونه، عضو ما مُنح "عرض المرفقات" بشاشة الأدوار يشوف خطأ
  بدل العرض. الاستثناء يخص الملف المعروض فقط، وينتهي بانتهاء العرض.
- نوع الصورة يُحدَّد من الامتداد المسموح (png/jpg/gif/webp)، مو من mime_type اللي
  أرسله المتصفح وقت الرفع (طبقة أمان إضافية: ملف SVG متنكّر ما يُرسل كـSVG).
- الملف الأصلي ما يتغير، والمستندات بالنظام ثابتة المحتوى (storage_path =
  document_id) ⇒ نسخة PDF المحفوظة تبقى صالحة دائمًا.
"""

import asyncio
import json
import logging
import uuid
from pathlib import PurePosixPath
from typing import Literal

from sqlalchemy.ext.asyncio import AsyncSession

from app.core import office_converter, storage_client
from app.core.redis_client import redis_client
from app.models.document import Document
from app.models.user import User
from app.services.meeting_service.access import _require_access
from app.services.meeting_service.attachments import get_attachment_download, query_meeting_attachments
from app.services.meeting_service.errors import (
    AttachmentNotFoundError,
    AttachmentNotPresentableError,
    MeetingForbiddenError,
    PresentationConversionError,
    PresentationUnavailableError,
)
from app.services.meeting_service.loading import load_meeting

logger = logging.getLogger(__name__)

PresentableKind = Literal["pdf", "image", "office"]

_IMAGE_MEDIA_TYPES = {
    "png": "image/png",
    "jpg": "image/jpeg",
    "jpeg": "image/jpeg",
    "gif": "image/gif",
    "webp": "image/webp",
}
# Word وPowerPoint (وصيغ LibreOffice المقابلة) — Excel مستبعد: الجداول ما تنقسم صفحات مفهومة.
_OFFICE_EXTENSIONS = {"doc", "docx", "odt", "rtf", "ppt", "pptx", "pps", "ppsx", "odp"}

# قفل لكل مستند أثناء التحويل: لو فتح الكل العرض بنفس اللحظة، واحد يحوّل والباقي ينتظرون النسخة المحفوظة.
# القفل يبقى بالقاموس (كائن صغير لكل ملف Office عُرض مرة) — عددها محدود بعدد المرفقات المعروضة.
_conversion_locks: dict[uuid.UUID, asyncio.Lock] = {}


def _extension(file_name: str) -> str:
    """امتداد الملف بأحرف صغيرة بدون النقطة ('' لو ما فيه امتداد)."""
    return PurePosixPath(file_name or "").suffix.lstrip(".").lower()


def presentable_kind(file_name: str, mime_type: str | None) -> PresentableKind | None:
    """
    الهدف: تحديد هل الملف قابل للعرض للحضور، وبأي طريقة.

    المدخلات: اسم الملف (للامتداد) ونوع MIME المحفوظ وقت الرفع.

    المخرجات: "pdf" | "image" | "office" (يحتاج تحويل) | None (غير مدعوم، مثل Excel).
    """
    ext = _extension(file_name)
    mime = (mime_type or "").lower()
    if ext == "pdf" or mime == "application/pdf":
        return "pdf"
    if ext in _IMAGE_MEDIA_TYPES:
        return "image"
    if ext in _OFFICE_EXTENSIONS:
        return "office"
    return None


def presentation_state_key(meeting_id: uuid.UUID | str) -> str:
    """
    مفتاح Redis لحالة الملف المعروض الآن بالاجتماع — مصدر واحد تستخدمه قناة
    الاجتماع اللحظية (socketio_server) للكتابة، وهذه الخدمة للقراءة.
    """
    return f"meeting:{meeting_id}:presentation"


async def _is_presented_now(meeting_id: uuid.UUID, document_id: uuid.UUID) -> bool:
    """هل هذا الملف هو المعروض الآن بهذا الاجتماع (حسب حالة القناة اللحظية بـRedis)."""
    try:
        raw = await redis_client.get(presentation_state_key(meeting_id))
    except Exception:  # noqa: BLE001 — Redis غير متاح ⇒ نرجع للصلاحية العادية فقط
        logger.warning("presentation: تعذّر قراءة حالة العرض من Redis", exc_info=True)
        return False
    if not raw:
        return False
    try:
        return json.loads(raw).get("document_id") == str(document_id)
    except (ValueError, AttributeError):
        return False


def _preview_storage_path(document_id: uuid.UUID) -> str:
    """مسار نسخة PDF المحفوظة لملف Office بالتخزين (نفس مكان الوثائق، مجلد previews/)."""
    return f"previews/{document_id}.pdf"


async def _office_preview(document: Document, content: bytes) -> bytes:
    """نسخة PDF من ملف Office: المحفوظة إن وُجدت، وإلا تحويل + حفظ (قفل لكل مستند)."""
    path = _preview_storage_path(document.document_id)
    lock = _conversion_locks.setdefault(document.document_id, asyncio.Lock())
    async with lock:
        try:
            return await storage_client.download_object(path)
        except storage_client.StorageError:
            pass  # أول مرة يُعرض الملف — نحوّله.
        if not office_converter.is_available():
            raise PresentationUnavailableError(
                "عرض ملفات Word وPowerPoint غير متاح على الخادم حاليًا — اعرض نسخة PDF من الملف"
            )
        try:
            pdf = await office_converter.convert_to_pdf(content, _extension(document.file_name))
        except office_converter.OfficeConverterUnavailableError as exc:
            raise PresentationUnavailableError(
                "عرض ملفات Word وPowerPoint غير متاح على الخادم حاليًا — اعرض نسخة PDF من الملف"
            ) from exc
        except office_converter.OfficeConversionFailedError as exc:
            raise PresentationConversionError(
                "تعذّر تجهيز الملف للعرض — يُرجى التأكد من أن الملف يُفتح بشكل سليم وغير محمي بكلمة مرور، أو عرض نسخة PDF منه"
            ) from exc
        try:
            await storage_client.upload_object(path, pdf, content_type="application/pdf")
        except storage_client.StorageError:
            # الحفظ تحسين أداء فقط — فشله (أو سبقنا خادم ثاني) ما يمنع العرض.
            logger.warning("presentation: تعذّر حفظ نسخة PDF (document=%s)", document.document_id, exc_info=True)
        return pdf


async def get_attachment_preview(
    db: AsyncSession, *, actor: User, meeting_id: uuid.UUID, document_id: uuid.UUID
) -> tuple[Document, bytes, str]:
    """
    الهدف:
    نسخة العرض من مرفق اجتماع (PDF أو صورة) لعرضها داخل غرفة الاجتماع.

    المدخلات:
    - actor: المستخدم — يتطلب meetings.attachments.view على لجنة الاجتماع، أو
      (للملف المعروض الآن فقط) meetings.join.
    - meeting_id / document_id: المرفق لازم يكون مربوطًا بهذا الاجتماع.

    المخرجات: (الوثيقة، المحتوى، نوع المحتوى: application/pdf أو نوع الصورة).

    التأثيرات الجانبية: أول عرض لملف Word/PowerPoint يحوّله لـPDF ويحفظ النسخة
    بالتخزين (previews/<document_id>.pdf).

    الأخطاء المحتملة:
    - MeetingForbiddenError / AttachmentNotFoundError (من get_attachment_download،
      أو من فحص meetings.join للملف المعروض الآن).
    - AttachmentNotPresentableError: نوع غير مدعوم (مثل Excel أو ملف مضغوط) — 415.
    - PresentationUnavailableError: LibreOffice غير مثبّت بالخادم — 503.
    - PresentationConversionError: الملف ما تحوّل (معطوب/محمي) — 422.
    """
    try:
        document, content = await get_attachment_download(
            db, actor=actor, meeting_id=meeting_id, document_id=document_id
        )
    except MeetingForbiddenError:
        # بلا "عرض المرفقات": يُسمح فقط بالملف المعروض الآن، ولمن يملك دخول الاجتماع.
        if not await _is_presented_now(meeting_id, document_id):
            raise
        meeting = await load_meeting(db, meeting_id)
        await _require_access(
            db, actor, meeting.committee, "meetings.join", "ليست لديك صلاحية الوصول لهذا الاجتماع"
        )
        document, _item_id = await get_presentable_attachment(db, meeting_id=meeting_id, document_id=document_id)
        content = await storage_client.download_object(document.storage_path)
    kind = presentable_kind(document.file_name, document.mime_type)
    if kind is None:
        raise AttachmentNotPresentableError("لا يمكن عرض هذا النوع من الملفات — الأنواع المدعومة: PDF وWord وPowerPoint والصور")
    if kind == "pdf":
        return document, content, "application/pdf"
    if kind == "image":
        return document, content, _IMAGE_MEDIA_TYPES[_extension(document.file_name)]
    return document, await _office_preview(document, content), "application/pdf"


async def get_presentable_attachment(
    db: AsyncSession, *, meeting_id: uuid.UUID, document_id: uuid.UUID
) -> tuple[Document, uuid.UUID | None]:
    """
    الهدف: التحقق إن الملف مرفق بهذا الاجتماع (غير محذوف) وقابل للعرض — قبل بث
    "بدأ العرض" بقناة الاجتماع، وقبل فتح الملف المعروض لحاضر بلا صلاحية مرفقات.

    ملاحظة: بدون فحص صلاحية — المستدعي يفحص (إدارة الأجندة لبدء العرض، أو
    meetings.join لفتح الملف المعروض).

    المخرجات: (الوثيقة، معرّف البند لو كان الملف مرفق بند — من القاعدة، مو من العميل).

    الأخطاء المحتملة: AttachmentNotFoundError، AttachmentNotPresentableError.
    """
    for document, _kind, _linked_at, item_id in await query_meeting_attachments(db, meeting_id=meeting_id):
        if document.document_id == document_id:
            if presentable_kind(document.file_name, document.mime_type) is None:
                raise AttachmentNotPresentableError("لا يمكن عرض هذا النوع من الملفات")
            return document, item_id
    raise AttachmentNotFoundError("المرفق غير موجود ضمن هذا الاجتماع")
