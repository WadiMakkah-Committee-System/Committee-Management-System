"""
الهدف:
تحويل ملفات Word وPowerPoint (وما يشبهها) إلى PDF على الخادم — طلب
2026-11-30: عرض ملف البند للحضور داخل غرفة الاجتماع. المتصفح يعرض PDF
والصور مباشرة لكنه ما يقرأ ملفات Office، والعرض الموحّد (الرئيس يقلّب
والكل يشوف نفس الصفحة) يحتاج صفحات معروفة العدد.

المسؤولية:
- is_available(): هل LibreOffice موجود على الخادم (backend/Dockerfile يثبّته).
- convert_to_pdf(content, extension): يرجع محتوى PDF.

قرارات:
- LibreOffice (soffice --headless --convert-to pdf) بدل خدمة خارجية (مثل
  عارض Microsoft أونلاين): ملفات اللجان سرية وما تطلع من الخادم.
- كل تحويل بمجلد مؤقت مستقل + ملف تعريف (profile) مستقل لـLibreOffice —
  تحويلان بنفس الوقت بنفس الملف التعريفي يفشلان.
- اسم الملف على القرص ثابت (input.<الامتداد>) — اسم الملف اللي أرسله
  المستخدم ما يُستخدم بأي مسار أو أمر.
- الماكرو معطّل والروابط الخارجية داخل المستند محجوبة (registrymodifications.xcu
  بالملف التعريفي) — المستند المرفوع ما يقدر يشغّل كود أو يطلب عناوين من الخادم.
- حد أقصى لعدد التحويلات المتزامنة (_MAX_PARALLEL) ومهلة لكل تحويل
  (_TIMEOUT_SECONDS) — LibreOffice ثقيل على الذاكرة، وملف معطوب ما يعلّق الخادم.

الاعتماديات: LibreOffice (soffice) مثبّت بنظام التشغيل — بدون حزم Python جديدة.
"""

import asyncio
import logging
import os
import shutil
import signal
import tempfile
from pathlib import Path

logger = logging.getLogger(__name__)

_TIMEOUT_SECONDS = 120
_MAX_PARALLEL = 2
_semaphore = asyncio.Semaphore(_MAX_PARALLEL)

# الماكرو معطّل تمامًا، وأعلى مستوى أمان، وحجب تحميل الروابط/الصور الخارجية.
_PROFILE_SETTINGS = """<?xml version="1.0" encoding="UTF-8"?>
<oor:items xmlns:oor="http://openoffice.org/2001/registry" xmlns:xs="http://www.w3.org/2001/XMLSchema" xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance">
<item oor:path="/org.openoffice.Office.Common/Security/Scripting"><prop oor:name="MacroSecurityLevel" oor:op="fuse"><value>3</value></prop></item>
<item oor:path="/org.openoffice.Office.Common/Security/Scripting"><prop oor:name="DisableMacrosExecution" oor:op="fuse"><value>true</value></prop></item>
<item oor:path="/org.openoffice.Office.Common/Security/Scripting"><prop oor:name="BlockUntrustedRefererLinks" oor:op="fuse"><value>true</value></prop></item>
</oor:items>
"""


class OfficeConverterError(Exception):
    """خطأ عام بتحويل ملف Office إلى PDF."""


class OfficeConverterUnavailableError(OfficeConverterError):
    """LibreOffice غير مثبّت على الخادم — التحويل غير متاح."""


class OfficeConversionFailedError(OfficeConverterError):
    """الملف ما تحوّل (معطوب، محمي بكلمة مرور، أو تجاوز المهلة)."""


def _soffice_path() -> str | None:
    """مسار برنامج LibreOffice إن وُجد (الاسم يختلف حسب التوزيعة)."""
    return shutil.which("soffice") or shutil.which("libreoffice")


def is_available() -> bool:
    """
    الهدف: هل التحويل متاح على هذا الخادم.
    المخرجات: True لو LibreOffice مثبّت.
    """
    return _soffice_path() is not None


async def convert_to_pdf(content: bytes, extension: str) -> bytes:
    """
    الهدف:
    تحويل محتوى ملف Office إلى PDF.

    المدخلات:
    - content: محتوى الملف الأصلي.
    - extension: امتداد الملف بدون نقطة (docx, pptx, ...) — يحدد لـLibreOffice
      نوع الملف. يُنظَّف لحروف/أرقام فقط قبل استخدامه باسم الملف المؤقت.

    المخرجات: محتوى ملف PDF.

    التأثيرات الجانبية: يشغّل عملية LibreOffice منفصلة ويكتب ملفات بمجلد مؤقت
    يُحذف بعد الانتهاء (نجاحًا أو فشلًا).

    الأخطاء المحتملة:
    - OfficeConverterUnavailableError: LibreOffice غير مثبّت.
    - OfficeConversionFailedError: فشل التحويل أو تجاوز المهلة.
    """
    soffice = _soffice_path()
    if soffice is None:
        raise OfficeConverterUnavailableError("LibreOffice غير مثبّت على الخادم")
    safe_ext = "".join(ch for ch in extension.lower() if ch.isalnum())[:8] or "bin"

    async with _semaphore:
        with tempfile.TemporaryDirectory(prefix="office-convert-") as tmp:
            work = Path(tmp)
            source = work / f"input.{safe_ext}"
            source.write_bytes(content)
            out_dir = work / "out"
            out_dir.mkdir()
            profile_user = work / "profile" / "user"
            profile_user.mkdir(parents=True)
            (profile_user / "registrymodifications.xcu").write_text(_PROFILE_SETTINGS, encoding="utf-8")

            process = await asyncio.create_subprocess_exec(
                soffice,
                f"-env:UserInstallation={(work / 'profile').as_uri()}",
                "--headless",
                "--invisible",
                "--norestore",
                "--nolockcheck",
                "--nodefault",
                "--convert-to",
                "pdf",
                "--outdir",
                str(out_dir),
                str(source),
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
                # مجموعة عمليات مستقلة: soffice غلاف يشغّل soffice.bin كعملية فرعية —
                # عند تجاوز المهلة نقتل المجموعة كاملة، وإلا يبقى soffice.bin شغّال بالخادم.
                start_new_session=True,
            )
            try:
                _stdout, stderr = await asyncio.wait_for(process.communicate(), timeout=_TIMEOUT_SECONDS)
            except TimeoutError as exc:
                try:
                    os.killpg(process.pid, signal.SIGKILL)
                except ProcessLookupError:
                    pass
                await process.wait()
                raise OfficeConversionFailedError("تجاوز تحويل الملف المهلة المسموحة") from exc

            result = out_dir / "input.pdf"
            if process.returncode != 0 or not result.is_file() or result.stat().st_size == 0:
                logger.warning(
                    "office_converter: فشل التحويل (code=%s): %s",
                    process.returncode,
                    (stderr or b"").decode("utf-8", errors="replace")[:500],
                )
                raise OfficeConversionFailedError("تعذّر تحويل الملف")
            return result.read_bytes()
