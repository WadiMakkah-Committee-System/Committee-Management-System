"""
الهدف: قواعد رفع الملفات المشتركة لمرفقات الوحدة (مهام الجهات وإحالات القرارات).
الحد = MAX_DOCUMENT_UPLOAD_MB (نفس حد وثائق النظام). لا يكتب أي شيء.
"""

from app.core.config import settings


def check_upload(content: bytes) -> None:
    """يرفع ValueError برسالة عربية إذا كان الملف فارغًا أو أكبر من الحد."""
    if not content:
        raise ValueError("الملف فارغ")
    if len(content) > settings.MAX_DOCUMENT_UPLOAD_MB * 1024 * 1024:
        raise ValueError(f"حجم الملف يتجاوز الحد المسموح ({settings.MAX_DOCUMENT_UPLOAD_MB} ميجابايت)")
