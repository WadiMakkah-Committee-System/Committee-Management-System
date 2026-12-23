"""
الهدف:
إشعارات المستخدمين بحدوث الأحداث المهمة عبر قناتين مستقلتين:

1) بريد إلكتروني (SMTP) — كان مقصورًا على الاجتماعات فقط (طلب لاما
   2026-09-06)، لم يتغيّر بهذا التحديث.
2) إشعارات داخل النظام (In-app، جدول notifications — راجعي رأس
   db/migrations/0027_notifications_schema.sql) — جديدة بهذا التحديث
   (طلب صاحبة المشروع 2026-09-07)، تغطي المهام واللجان والقرارات
   والاجتماعات معًا.

القناتان مستقلتان تمامًا: حدث معيّن قد يُرسِل بريدًا فقط، أو يكتب إشعارًا
داخل النظام فقط، أو كلاهما — كل دالة notify_* أدناه تقرر ما تحتاجه فعليًا.
الاجتماعات حاليًا الوحيدة التي تستخدم القناتين معًا؛ باقي الوحدات
(مهام/لجان/قرارات) إشعارات داخل النظام فقط بهذه المرحلة (لا طلب صريح
بالبريد لها).

آلية الاستدعاء (كلا القناتين): تُستدعى دائمًا عبر core.background.run_detached
من راوتات الـAPI (بعد db.commit() الناجح) — وليس بشكل مباشر داخل معاملة
قاعدة البيانات — حتى لا يُبطئ الإشعار استجابة العملية الأصلية نفسها.

تصحيح 2026-09-15 (تحقيق أداء لاما — راجعي app/core/background.py
للتفصيل الكامل): كانت الاستدعاءات هنا تمر عبر background_tasks.add_task
(BackgroundTasks الخاصة بـFastAPI) — الفقرة السابقة بهذا الـdocstring كانت
تفترض خطأً أن جلسة الطلب الأصلية (get_db) تُغلَق فعليًا قبل تنفيذ
BackgroundTask؛ تحقُّق فعلي (pg_stat_activity + إعادة إنتاج معزولة، راجعي
core/email_client.py تعليق 2026-09-10 وcore/background.py) أثبت العكس:
تنظيف Dependency ذات yield ينتظر انتهاء كل BackgroundTasks أولًا. يعني هذا
كانت جلسة الطلب الأصلية تبقى محجوزة طوال مدة تنفيذ notify_* بالكامل —
بما فيها فتح جلسة AsyncSessionLocal منفصلة هنا لكتابة إشعار داخل النظام
(اتصالان محجوزان من نفس الـ Pool في آن واحد لنفس الطلب)، وأيضًا استجابة
HTTP نفسها لا تصل للمتصفح إلا بعد اكتمال الإشعار كاملًا (بريد + كتابة DB)
— لا فقط تأخير الـ Pool، بل تأخير مُدرَك فعليًا من المستخدمة بكل عملية
إنشاء/تعديل. run_detached (asyncio.create_task مستقل تمامًا عن دورة حياة
الطلب) يحل الثلاثة معًا دفعة واحدة. سبب فتح جلسة AsyncSessionLocal خاصة هنا
(بدل إعادة استخدام db الطلب) يبقى صحيحًا رغم تصحيح الفقرة أعلاه: أي جلسة
async غير آمنة للاستخدام من أكثر من مسار تنفيذ متزامن، وrun_detached يشغّل
notify_* بمعزل عن دورة حياة db الأصلية أصلًا.

فشل الكتابة (أو فشل البريد) لا يُرفَع أبدًا للمستدعي — يُسجَّل بالسجلات
فقط (logger.exception)؛ إشعار فاشل لا يجب أن يظهر كخطأ بعملية أصلية نجحت
فعليًا.
"""

from __future__ import annotations

import logging
import uuid
from datetime import UTC, datetime
from html import escape as _escape_html
from typing import Iterable

from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import raiseload

from dataclasses import dataclass as _dataclass

from app.core.config import settings
from app.core.email_client import EmailAttachment, send_email
from app.core.redis_client import redis_client
from app.db.session import AsyncSessionLocal
from app.models.committee import Committee
from app.models.committee_request import CommitteeFormationRequest, CommitteeRequestStatus
from app.models.decision import Decision
from app.models.meeting import Meeting
from app.models.meeting_minutes import MeetingMinutes
from app.models.notification import Notification
from app.models.role import BROAD_SCOPES, Permission, RolePermission
from app.models.task import Task, TaskStatus
from app.models.ticket import Ticket
from app.models.user import User
from app.models.user_role import UserRole
from app.services import committee_request_flow


class NotificationNotFoundError(Exception):
    """الإشعار غير موجود، أو موجود لكن ليس ملكًا للمستخدم الحالي (نفس المعاملة أمنيًا)."""


class NotificationForbiddenError(Exception):
    """الإشعار موجود لكنه ملك مستخدم آخر."""

logger = logging.getLogger(__name__)

_DATETIME_FMT = "%Y-%m-%d الساعة %H:%M"

_FIELD_LABELS: dict[str, str] = {
    "scheduled_at": "موعد البداية",
    "scheduled_end_at": "موعد النهاية",
    "mode": "نوع الاجتماع",
    "location": "المكان",
}


def _format_value(field: str, value: object) -> str:
    if value is None:
        return "-"
    if isinstance(value, datetime):
        return value.strftime(_DATETIME_FMT)
    if field == "mode":
        return "حضوري" if value == "in_person" else "عن بُعد"
    return str(value)


def _meeting_details_html(meeting: Meeting) -> str:
    rows = [
        f"<li><strong>اللجنة:</strong> {meeting.committee.name}</li>",
        f"<li><strong>موعد البداية:</strong> {_format_value('scheduled_at', meeting.scheduled_at)}</li>",
    ]
    if meeting.scheduled_end_at:
        rows.append(
            f"<li><strong>موعد النهاية:</strong> "
            f"{_format_value('scheduled_end_at', meeting.scheduled_end_at)}</li>"
        )
    if meeting.mode == "in_person":
        rows.append(f"<li><strong>المكان:</strong> {meeting.location or '-'}</li>")
    else:
        rows.append("<li><strong>نوع الاجتماع:</strong> عن بُعد</li>")
    return "".join(rows)


def _participant_emails(meeting: Meeting) -> list[str]:
    return [p.email for p in meeting.participants if p.email]


def _committee_member_emails(committee: Committee) -> list[str]:
    return [m.email for m in committee.members if m.email]


# تحديث 2026-09-16 (طلب لاما): تسميات عربية لأولوية المهمة داخل بريد
# "مهمة جديدة" أدناه — TaskPriority نفسها إنجليزية (low/medium/high).
_TASK_PRIORITY_LABELS_AR: dict[str, str] = {
    "low": "منخفضة",
    "medium": "متوسطة",
    "high": "عالية",
}


def _wrap_html(body_inner: str) -> str:
    return (
        '<div dir="rtl" style="font-family: Tahoma, Arial, sans-serif; '
        'font-size: 14px; color: #1f2937; line-height: 1.7;">'
        f"{body_inner}"
        "</div>"
    )


async def notify_password_reset_code(
    *, email: str, first_name: str | None, otp_code: str, expires_minutes: int
) -> None:
    """
    الهدف:
    FR-UM-018: إرسال رمز استعادة كلمة المرور (OTP) لبريد المستخدم.

    المدخلات:
    - email: str — بريد المستخدم المسجّل (من قاعدة البيانات، لا من الطلب).
    - first_name: str | None — للتحية فقط (يُهرَّب HTML).
    - otp_code: str — الرمز الصريح (6 أرقام) — لا يُسجَّل بالسجلات أبدًا.
    - expires_minutes: int — مدة صلاحية الرمز لعرضها بالرسالة.

    المخرجات: None.

    التأثيرات الجانبية: بريد واحد عبر send_email فقط — بدون إشعار داخل
    النظام (المستخدم غير مسجّل دخول أصلًا). لا يرفع أي استثناء (send_email
    تُمسك أخطاءها) — تُستدعى عبر run_detached من POST /auth/forgot-password.
    """
    greeting = f"مرحبًا {_escape_html(first_name)}،" if first_name else "مرحبًا،"
    body = _wrap_html(
        f"<p>{greeting}</p>"
        "<p>وصلنا طلب لاستعادة كلمة المرور لحسابك في نظام إدارة اللجان. رمز التحقق:</p>"
        '<p style="font-size: 28px; font-weight: bold; letter-spacing: 8px; '
        f'direction: ltr; text-align: center;">{otp_code}</p>'
        f"<p>الرمز صالح لمدة {expires_minutes} دقيقة ولاستخدام واحد فقط.</p>"
        "<p>إذا لم تطلب استعادة كلمة المرور، تجاهل هذه الرسالة — كلمة مرورك الحالية لن تتغير.</p>"
    )
    # essential: يُرسَل حتى مع إيقاف بريد الإشعارات (EMAIL_NOTIFICATIONS_ENABLED=false).
    await send_email(
        to=[email], subject="رمز استعادة كلمة المرور — نظام إدارة اللجان", html_body=body, essential=True
    )


async def notify_imported_users_credentials(
    accounts: list[tuple[str, str | None, str, str]], *, login_url: str | None
) -> None:
    """
    الهدف:
    إرسال بيانات الدخول لكل مستخدم جديد — رسالة منفصلة لكل واحد (لا يرى أحد
    بيانات غيره). تُستخدم من مسارين: رفع ملف المستخدمين (users.import)،
    وإنشاء مستخدم يدويًا (POST /users — طلب لاما 2026-11-02).

    المدخلات:
    - accounts: قائمة (email, first_name, username, temporary_password).
      كلمات المرور هنا صريحة للإرسال فقط — لا تُسجَّل بالسجلات أبدًا.
    - login_url: رابط صفحة الدخول (FRONTEND_URL) أو None لإخفاء الرابط.

    التأثيرات الجانبية: بريد لكل مستخدم عبر send_email (بالتسلسل). لا يرفع
    أي استثناء — send_email تُمسك أخطاءها. تُستدعى عبر run_detached بعد commit.
    ملاحظة أمنية: الحساب ينشأ بـmust_change_password=True — كلمة المرور المؤقتة
    تُستبدل إجباريًا عند أول دخول (FR-UM-016).
    """
    login_html = (
        f'<p><a href="{_escape_html(login_url)}">الدخول إلى النظام</a></p>' if login_url else ""
    )
    for email, first_name, username, temporary_password in accounts:
        greeting = f"مرحبًا {_escape_html(first_name)}،" if first_name else "مرحبًا،"
        body = _wrap_html(
            f"<p>{greeting}</p>"
            "<p>تم إنشاء حسابك في نظام إدارة اللجان والاجتماعات — شركة وادي مكة للتقنية.</p>"
            "<ul>"
            f'<li><strong>اسم المستخدم:</strong> <span dir="ltr">{_escape_html(username)}</span></li>'
            f'<li><strong>كلمة المرور المؤقتة:</strong> <span dir="ltr">{_escape_html(temporary_password)}</span></li>'
            "</ul>"
            "<p>سيُطلب منك تعيين كلمة مرور جديدة عند أول تسجيل دخول.</p>"
            f"{login_html}"
            "<p>إذا لم تكن تتوقع هذه الرسالة، تواصل مع مسؤول النظام.</p>"
        )
        await send_email(to=[email], subject="بيانات الدخول إلى نظام إدارة اللجان", html_body=body)


# --- مرفقات الاجتماع بالبريد (طلب لاما 2026-11-01) ---------------------------
# الحد الإجمالي لحجم الملفات المرفقة فعليًا بالرسالة؛ ما يتجاوزه يُذكر باسمه
# مع "حمّله من النظام" (قرار لاما) — مزوّدات/صناديق البريد ترفض الرسائل الكبيرة.
MAX_EMAIL_ATTACHMENTS_BYTES = 10 * 1024 * 1024


@_dataclass(frozen=True)
class MeetingEmailFile:
    """
    ملف اجتماع للإرسال بالبريد. agenda_item_id=None ← مرفق عام/عرض تقديمي
    للاجتماع؛ غير ذلك ← مرفق بند جدول أعمال.
    """

    filename: str
    content: bytes
    mime_type: str
    agenda_item_id: uuid.UUID | None = None


def _split_email_files(files: list[MeetingEmailFile]) -> tuple[list[EmailAttachment], list[MeetingEmailFile]]:
    """
    يقسم الملفات إلى (مرفقة فعليًا بالرسالة، أكبر من الحد المتبقي) — بالترتيب،
    حتى MAX_EMAIL_ATTACHMENTS_BYTES إجمالًا.
    """
    attached: list[EmailAttachment] = []
    too_big: list[MeetingEmailFile] = []
    total = 0
    for f in files:
        if total + len(f.content) <= MAX_EMAIL_ATTACHMENTS_BYTES:
            attached.append(EmailAttachment(filename=f.filename, content=f.content, mime_type=f.mime_type))
            total += len(f.content)
        else:
            too_big.append(f)
    return attached, too_big


def _meeting_link(meeting: Meeting) -> str | None:
    """رابط صفحة الاجتماع بالنظام (لو FRONTEND_URL مضبوط) — لتحميل الملفات الكبيرة."""
    if not settings.FRONTEND_URL:
        return None
    return f"{settings.FRONTEND_URL.rstrip('/')}/meetings/{meeting.meeting_id}"


def _files_html(meeting: Meeting, files: list[MeetingEmailFile], too_big: list[MeetingEmailFile]) -> str:
    """
    قسم الملفات بجسم البريد: جدول الأعمال مع أسماء مرفقات كل بند، ثم مرفقات
    الاجتماع العامة، مع تمييز الملفات الكبيرة غير المرفقة ("حمّله من النظام").
    """
    big_names = {id(f) for f in too_big}

    def name(f: MeetingEmailFile) -> str:
        label = _escape_html(f.filename)
        return f"{label} <em>(حجمه كبير — حمّله من النظام)</em>" if id(f) in big_names else label

    parts: list[str] = []
    agenda = sorted(meeting.agenda_items, key=lambda i: i.sort_order)
    if agenda:
        rows = []
        for item in agenda:
            item_files = [f for f in files if f.agenda_item_id == item.agenda_item_id]
            files_list = "".join(f"<li>📎 {name(f)}</li>" for f in item_files)
            rows.append(
                f"<li><strong>{_escape_html(item.title)}</strong>"
                + (f"<ul>{files_list}</ul>" if files_list else "")
                + "</li>"
            )
        parts.append(f"<p><strong>جدول الأعمال:</strong></p><ol>{''.join(rows)}</ol>")
    general = [f for f in files if f.agenda_item_id is None]
    if general:
        parts.append("<p><strong>مرفقات الاجتماع:</strong></p><ul>" + "".join(f"<li>📎 {name(f)}</li>" for f in general) + "</ul>")
    link = _meeting_link(meeting)
    if too_big and link:
        parts.append(f'<p>الملفات الكبيرة متاحة للتحميل من <a href="{_escape_html(link)}">صفحة الاجتماع</a>.</p>')
    return "".join(parts)


async def notify_meeting_created(
    meeting: Meeting,
    *,
    actor_user_id: uuid.UUID | None = None,
    files: list[MeetingEmailFile] | None = None,
) -> None:
    """
    FR-MEET-001: إشعار كل أعضاء اللجنة فور جدولة اجتماع جديد (بريد + داخل النظام).

    تحديث 2026-11-01 (طلب لاما — "إيميل واحد بكل شي"): files اختيارية —
    مرفقات بنود جدول الأعمال + مرفقات الاجتماع المرفوعة مع الإنشاء نفسه
    (POST /meetings/with-attachments). تُرفق فعليًا حتى 10 ميجا إجمالًا، والباقي
    يُذكر باسمه مع رابط صفحة الاجتماع. جدول الأعمال يظهر بالرسالة دائمًا.
    """
    files = files or []
    attached, too_big = _split_email_files(files)
    subject = f"اجتماع جديد: {meeting.title}"
    body = _wrap_html(
        f"<p>تم جدولة اجتماع جديد ضمن لجنة <strong>{meeting.committee.name}</strong>:</p>"
        f"<h3>{meeting.title}</h3>"
        f"<ul>{_meeting_details_html(meeting)}</ul>"
        f"{_files_html(meeting, files, too_big)}"
    )
    await send_email(to=_participant_emails(meeting), subject=subject, html_body=body, attachments=attached)
    await _notify_many(
        [p.user_id for p in meeting.participants],
        event_type="meeting_created",
        title=f"اجتماع جديد: {meeting.title}",
        body=f"ضمن لجنة {meeting.committee.name} — {_format_value('scheduled_at', meeting.scheduled_at)}.",
        related_entity_type="meeting",
        related_entity_id=meeting.meeting_id,
        exclude_user_id=actor_user_id,
    )


async def notify_agenda_item_attachments_added(
    meeting: Meeting,
    agenda_item_title: str,
    files: list[MeetingEmailFile],
    *,
    actor_user_id: uuid.UUID | None = None,
) -> None:
    """
    الهدف: إشعار مشاركي الاجتماع بمرفقات أُضيفت لبند جدول أعمال بعد إنشاء
    الاجتماع (طلب لاما 2026-11-01) — بريد واحد لكل دفعة رفع، بالملفات مرفقة
    (حتى 10 ميجا، والباقي باسمه + رابط) + إشعار داخل النظام.
    التأثيرات الجانبية: بريد + صفوف notifications. لا يرفع استثناء (send_email).
    """
    if not files:
        return
    attached, too_big = _split_email_files(files)
    big_ids = {id(f) for f in too_big}
    names = "".join(
        f"<li>📎 {_escape_html(f.filename)}"
        + (" <em>(حجمه كبير — حمّله من النظام)</em>" if id(f) in big_ids else "")
        + "</li>"
        for f in files
    )
    link = _meeting_link(meeting)
    subject = f"مرفقات جديدة لبند «{agenda_item_title}» — {meeting.title}"
    body = _wrap_html(
        f"<p>أُضيفت مرفقات جديدة لبند <strong>{_escape_html(agenda_item_title)}</strong> "
        f"في اجتماع <strong>{_escape_html(meeting.title)}</strong> (لجنة {_escape_html(meeting.committee.name)}):</p>"
        f"<ul>{names}</ul>"
        f"<ul>{_meeting_details_html(meeting)}</ul>"
        + (f'<p><a href="{_escape_html(link)}">فتح صفحة الاجتماع</a></p>' if link else "")
    )
    await send_email(to=_participant_emails(meeting), subject=subject, html_body=body, attachments=attached)
    await _notify_many(
        [p.user_id for p in meeting.participants],
        event_type="meeting_updated",
        title=f"مرفقات جديدة لبند «{agenda_item_title}»",
        body=f"اجتماع {meeting.title} — {len(files)} ملف.",
        related_entity_type="meeting",
        related_entity_id=meeting.meeting_id,
        exclude_user_id=actor_user_id,
    )


async def notify_meeting_cancelled(meeting: Meeting, *, actor_user_id: uuid.UUID | None = None) -> None:
    """FR-MEET-004: إشعار كل أعضاء اللجنة فور إلغاء (حذف) اجتماع قادم (بريد + داخل النظام)."""
    subject = f"إلغاء اجتماع: {meeting.title}"
    body = _wrap_html(
        f"<p>تم إلغاء الاجتماع التالي ضمن لجنة <strong>{meeting.committee.name}</strong>:</p>"
        f"<h3>{meeting.title}</h3>"
        f"<ul>{_meeting_details_html(meeting)}</ul>"
    )
    await send_email(to=_participant_emails(meeting), subject=subject, html_body=body)
    await _notify_many(
        [p.user_id for p in meeting.participants],
        event_type="meeting_cancelled",
        title=f"إلغاء اجتماع: {meeting.title}",
        body=f"ضمن لجنة {meeting.committee.name}.",
        related_entity_type="meeting",
        related_entity_id=meeting.meeting_id,
        exclude_user_id=actor_user_id,
    )


async def notify_meeting_updated(
    meeting: Meeting, changes: dict[str, tuple], *, actor_user_id: uuid.UUID | None = None
) -> None:
    """
    FR-MEET-003: إشعار كل أعضاء اللجنة عند تعديل أحد "الحقول المهمة" فقط
    (راجعي docstring الملف أعلاه) — changes: {اسم_الحقل: (قديم, جديد)}،
    من meeting_service.update_meeting. لا تُرسِل شيئًا لو changes فارغة
    (تعديل سطحي كالعنوان/الوصف فقط) — بريد وداخل النظام معًا.
    """
    if not changes:
        return

    change_rows = "".join(
        f"<li><strong>{_FIELD_LABELS.get(field, field)}:</strong> "
        f"من {_format_value(field, old)} إلى {_format_value(field, new)}</li>"
        for field, (old, new) in changes.items()
    )
    subject = f"تعديل اجتماع: {meeting.title}"
    body = _wrap_html(
        f"<p>تم تعديل بيانات الاجتماع التالي ضمن لجنة <strong>{meeting.committee.name}</strong>:</p>"
        f"<h3>{meeting.title}</h3>"
        f"<p>التغييرات:</p><ul>{change_rows}</ul>"
        f"<p>البيانات الحالية الكاملة:</p><ul>{_meeting_details_html(meeting)}</ul>"
    )
    await send_email(to=_participant_emails(meeting), subject=subject, html_body=body)

    changed_fields_ar = "، ".join(_FIELD_LABELS.get(f, f) for f in changes)
    await _notify_many(
        [p.user_id for p in meeting.participants],
        event_type="meeting_updated",
        title=f"تعديل اجتماع: {meeting.title}",
        body=f"تغيّر: {changed_fields_ar}.",
        related_entity_type="meeting",
        related_entity_id=meeting.meeting_id,
        exclude_user_id=actor_user_id,
    )


# =====================================================================
# إشعارات داخل النظام (In-app) — لبنات أساسية مشتركة لكل الوحدات
# =====================================================================


async def _write_notifications(rows: list[dict]) -> None:
    """
    يكتب صفًا أو أكثر بجدول notifications دفعة واحدة، بجلسة قاعدة بيانات
    مستقلة (AsyncSessionLocal) — راجعي docstring رأس الملف لسبب ذلك. لا
    يرفع أي استثناء للمستدعي عند الفشل (نفس فلسفة send_email تمامًا).
    """
    if not rows:
        return
    try:
        async with AsyncSessionLocal() as session:
            session.add_all([Notification(**row) for row in rows])
            await session.commit()
    except Exception:
        logger.exception("فشل كتابة إشعار (إشعارات) داخل النظام")


async def _users_with_permission(session, code: str) -> list[uuid.UUID]:
    """
    كل مستخدم نشِط (status=active، غير محذوف) يملك -عبر أي من أدواره النظامية-
    الصلاحية `code` بنطاق department أو all. نطاق own لا يكفي لبثّ جماعي
    — نفس القيد المطبَّق فعليًا بـcommittee_service._require_access لهذه
    الصلاحيات بالضبط (مثال: تعديل الطلب بعد إرساله "متاح فقط للمكتب
    التنفيذي"، أي department/all فقط). Snapshot وقت الاستدعاء فقط (راجعي
    ملاحظة التصميم 1 برأس migration 0027) — لا استعلام حي لاحقًا.
    """
    # تعدد الأدوار (migration 0046): عبر كل أدوار المستخدم المسندة (user_roles)
    # وليس دوره الحالي فقط — طلب تشكيل جديد للمكتب التنفيذي يوصل لنائب الرئيس
    # حتى لو كان دوره الحالي "ادمن" وقت الإرسال.
    stmt = (
        select(User.user_id)
        .join(UserRole, UserRole.user_id == User.user_id)
        .join(RolePermission, RolePermission.role_id == UserRole.role_id)
        .join(Permission, Permission.permission_id == RolePermission.permission_id)
        .where(
            Permission.code == code,
            RolePermission.scope.in_(BROAD_SCOPES),
            User.deleted_at.is_(None),
            User.status == "active",
        )
        .distinct()
    )
    result = await session.execute(stmt)
    return [row[0] for row in result.all()]


async def _notify_user(
    recipient_user_id: uuid.UUID,
    *,
    event_type: str,
    title: str,
    body: str | None = None,
    related_entity_type: str | None = None,
    related_entity_id: uuid.UUID | None = None,
) -> None:
    """إشعار لمستخدم واحد محدَّد بذاته (مثال: صاحب طلب لجنة عند اعتماده)."""
    await _write_notifications(
        [
            {
                "recipient_user_id": recipient_user_id,
                "event_type": event_type,
                "title": title,
                "body": body,
                "related_entity_type": related_entity_type,
                "related_entity_id": related_entity_id,
            }
        ]
    )
    await _invalidate_unread_count(recipient_user_id)


async def _notify_many(
    recipient_ids: Iterable[uuid.UUID],
    *,
    event_type: str,
    title: str,
    body: str | None = None,
    related_entity_type: str | None = None,
    related_entity_id: uuid.UUID | None = None,
    exclude_user_id: uuid.UUID | None = None,
) -> None:
    """
    إشعار لقائمة مستخدمين معروفة سلفًا (من كائن محمَّل بالذاكرة أصلًا —
    مثال: meeting.participants أو decision.assignees) — بخلاف
    _notify_permission_holders أدناه (تلك تحتاج استعلام قاعدة بيانات
    لاكتشاف القائمة، وليست معروفة سلفًا).
    """
    unique_ids = {uid for uid in recipient_ids if uid != exclude_user_id}
    await _write_notifications(
        [
            {
                "recipient_user_id": uid,
                "event_type": event_type,
                "title": title,
                "body": body,
                "related_entity_type": related_entity_type,
                "related_entity_id": related_entity_id,
            }
            for uid in unique_ids
        ]
    )
    for uid in unique_ids:
        await _invalidate_unread_count(uid)


async def _notify_permission_holders(
    permission_code: str,
    *,
    event_type: str,
    title: str,
    body: str | None = None,
    related_entity_type: str | None = None,
    related_entity_id: uuid.UUID | None = None,
    exclude_user_id: uuid.UUID | None = None,
) -> None:
    """
    إشعار جماعي لكل من يملك `permission_code` بنطاق department/all وقت
    الاستدعاء (مثال: تقديم طلب لجنة جديد → كل من يملك
    committees.request.update حاليًا، أيًّا كان الدور الذي يحملها —
    المكتب التنفيذي اليوم، أو أي دور يُمنح هذي الصلاحية مستقبلًا بدون أي
    تعديل كود هنا).
    """
    try:
        async with AsyncSessionLocal() as session:
            recipient_ids = await _users_with_permission(session, permission_code)
    except Exception:
        logger.exception("فشل جلب مستلمي إشعار جماعي (%s)", permission_code)
        return

    await _notify_many(
        recipient_ids,
        event_type=event_type,
        title=title,
        body=body,
        related_entity_type=related_entity_type,
        related_entity_id=related_entity_id,
        exclude_user_id=exclude_user_id,
    )


# =====================================================================
# المهام — راجعي app/services/task_service.py لنقاط الإطلاق الفعلية
# =====================================================================

_TASK_STATUS_LABELS: dict[TaskStatus, str] = {
    TaskStatus.todo: "للقيام",
    TaskStatus.in_progress: "جارية",
    TaskStatus.on_hold: "معلّقة",
    TaskStatus.completed: "مكتملة",
}


async def notify_task_created(task: Task, *, actor_user_id: uuid.UUID) -> None:
    """
    FR-TASK-001/002: إشعار المسؤول الأول عن المهمة عند إنشائها (ما لم يكن
    هو المنشئ نفسه) — داخل النظام. تحديث 2026-09-16 (طلب لاما): بريد
    إلكتروني لنفس المستلم أيضًا. لا يوجد حقل "وصف" بنموذج Task حاليًا،
    فمحتوى البريد يقتصر على العنوان/تاريخ الاستحقاق/الأولوية/اسم اللجنة.
    """
    if task.assignee_user_id == actor_user_id:
        return
    if task.assignee.email:
        subject = f"مهمة جديدة: {task.title}"
        body = _wrap_html(
            f"<p>تم إسناد مهمة جديدة إليك ضمن لجنة <strong>{task.committee.name}</strong>:</p>"
            f"<h3>{task.title}</h3>"
            "<ul>"
            f"<li><strong>تاريخ الاستحقاق:</strong> {task.end_date.strftime('%Y-%m-%d')}</li>"
            f"<li><strong>الأولوية:</strong> "
            f"{_TASK_PRIORITY_LABELS_AR.get(task.priority.value, task.priority.value)}</li>"
            "</ul>"
        )
        await send_email(to=[task.assignee.email], subject=subject, html_body=body)
    await _notify_user(
        task.assignee_user_id,
        event_type="task_created",
        title=f"مهمة جديدة: {task.title}",
        body=f"أُسندت إليك ضمن لجنة {task.committee.name}.",
        related_entity_type="task",
        related_entity_id=task.task_id,
    )


async def notify_task_reassigned(task: Task, *, actor_user_id: uuid.UUID) -> None:
    """إشعار المسؤول الجديد فقط (المسؤول السابق لا يحتاج إشعارًا — يظهر له بمسار المهمة إن كان لا يزال بلجنته)."""
    if task.assignee_user_id == actor_user_id:
        return
    await _notify_user(
        task.assignee_user_id,
        event_type="task_reassigned",
        title=f"أُسندت إليك مهمة: {task.title}",
        body=f"ضمن لجنة {task.committee.name}.",
        related_entity_type="task",
        related_entity_id=task.task_id,
    )


async def notify_task_status_changed(task: Task, *, actor_user_id: uuid.UUID) -> None:
    """
    إشعار "الطرف الآخر" بتغيير حالة المهمة: لو حدّثها المسؤول عنها، يُشعَر
    رئيس اللجنة؛ لو حدّثها رئيس اللجنة (أو غيره ممن يملك صلاحية)، يُشعَر
    المسؤول عنها — بدون إشعار الفاعل نفسه بفعله.
    """
    status_label = _TASK_STATUS_LABELS.get(task.status, task.status.value)
    recipients: set[uuid.UUID] = {task.assignee_user_id, task.committee.chair_user_id}
    recipients.discard(actor_user_id)
    recipients.discard(None)
    await _notify_many(
        recipients,
        event_type="task_status_changed",
        title=f"تحديث حالة مهمة: {task.title}",
        body=f"الحالة الجديدة: {status_label}.",
        related_entity_type="task",
        related_entity_id=task.task_id,
    )


async def notify_task_reminder(task: Task) -> None:
    """
    تذكير للمسؤول عن المهمة قبل الاستحقاق بـ reminder_offset_days —
    تُستدعى من المهمة المجدولة فقط (app/core/scheduler.py)، لا من راوتات
    الـAPI (لا "فاعل" بشري هنا، النظام نفسه يُطلقها).
    """
    await _notify_user(
        task.assignee_user_id,
        event_type="task_reminder",
        title=f"تذكير: اقترب موعد استحقاق مهمة {task.title}",
        body=f"موعد الاستحقاق: {task.end_date.strftime('%Y-%m-%d')}.",
        related_entity_type="task",
        related_entity_id=task.task_id,
    )


async def notify_task_overdue(task: Task) -> None:
    """
    تنبيه فوري لرئيس اللجنة لحظة أول تأخر فعلي للمهمة (نفس يوم فوات
    الموعد، بدون انتظار) — طلب صاحبة المشروع 2026-09-11 بعد بحث في
    الأنظمة العالمية (Escalation). تُستدعى من المهمة المجدولة فقط
    (app/core/scheduler.py)، مرة واحدة فقط لكل تأخر (يُمنع التكرار
    بـ overdue_notified_at بطبقة الـscheduler). لا رئيس للجنة
    (chair_user_id فارغ) = لا إشعار.
    """
    if task.committee.chair_user_id is None:
        return
    await _notify_user(
        task.committee.chair_user_id,
        event_type="task_overdue",
        title=f"مهمة متأخرة: {task.title}",
        body=(
            f"تجاوزت موعد الاستحقاق ({task.end_date.strftime('%Y-%m-%d')}) "
            "والمسؤول عنها لم يُنهها بعد. يمكنك تمديد الموعد، إعادة إسنادها، أو تعليقها."
        ),
        related_entity_type="task",
        related_entity_id=task.task_id,
    )


async def notify_task_reply(
    recipient_ids: set[uuid.UUID], *, task_id: uuid.UUID, task_title: str, actor_name: str
) -> None:
    """
    الهدف: رد جديد في محادثة المهمة (migration 0055 — 2026-12-13) ← باقي المشاركين
    (رئيس اللجنة وأمين سرها والمكلّف بالمهمة، بدون كاتب الرد).

    جرس + بريد تنبيه مختصر بدون نص الرد (نفس فلسفة التذاكر: المحادثة داخل المنصة).
    البريد غير أساسي (essential=False): يلتزم بمفتاح EMAIL_NOTIFICATIONS_ENABLED.
    لا يرفع استثناء (يُستدعى عبر run_detached بعد نجاح الحفظ).
    """
    ids = {uid for uid in recipient_ids if uid}
    if not ids:
        return
    title = f"رد جديد على المهمة: {task_title}"
    line = f"من {actor_name}" if actor_name else None
    try:
        await _notify_many(
            ids,
            event_type="task_reply",
            title=title,
            body=line,
            related_entity_type="task",
            related_entity_id=task_id,
        )
        async with AsyncSessionLocal() as session:
            emails = list(
                (
                    await session.scalars(
                        select(User.email).where(
                            User.user_id.in_(ids), User.deleted_at.is_(None), User.status == "active"
                        )
                    )
                ).all()
            )
        if not emails:
            return
        link = f"{settings.FRONTEND_URL.rstrip('/')}/tasks/{task_id}" if settings.FRONTEND_URL else None
        link_html = f'<p><a href="{_escape_html(link)}">فتح المهمة</a></p>' if link else ""
        html = _wrap_html(
            f"<p>{_escape_html(title)}" + (f" — {_escape_html(line)}" if line else "") + f"</p>{link_html}"
            '<p style="color:#6b7280;font-size:12px;">هذا تنبيه آلي — لا ترد على هذا البريد. المحادثة داخل المنصة.</p>'
        )
        await send_email(to=[e for e in emails if e], subject=title, html_body=html, essential=False)
    except Exception:
        logger.exception("فشل إشعار رد محادثة المهمة")


async def notify_committee_expired(committee: Committee) -> None:
    """
    إشعار كل أعضاء اللجنة (ورئيسها) فور اكتشاف انتهاء فترتها فعليًا —
    "قاعدة فترة اللجنة" (طلب صاحبة المشروع 2026-09-13). تُستدعى من المهمة
    المجدولة فقط (app/core/scheduler.py::_check_committee_expiry)، مرة
    واحدة فقط لكل لجنة (يُمنع التكرار بـ expiry_notified_at بطبقة الـ
    scheduler، بنفس نمط reminder_sent_at/overdue_notified_at بالمهام).
    """
    recipients = {m.user_id for m in committee.members}
    if committee.chair_user_id is not None:
        recipients.add(committee.chair_user_id)
    if not recipients:
        return
    await _notify_many(
        recipients,
        event_type="committee_expired",
        title=f"انتهت فترة اللجنة: {committee.name}",
        body=f"انتهت فترة عمل اللجنة بتاريخ {committee.end_date.strftime('%Y-%m-%d')}.",
        related_entity_type="committee",
        related_entity_id=committee.committee_id,
    )


# =====================================================================
# طلبات تكوين اللجان — راجعي app/services/committee_service.py
# =====================================================================


async def _notify_department_reviewers(
    request: CommitteeFormationRequest,
    *,
    event_type: str,
    title: str,
    body: str | None,
    actor_user_id: uuid.UUID,
) -> None:
    """إشعار لمراجعي إدارة الطلب المباشرة فقط (لا يصل لآدمن الإدارة الأم)."""
    try:
        async with AsyncSessionLocal() as session:
            recipient_ids = await committee_request_flow.department_reviewer_ids(session, request.dep_id)
    except Exception:
        logger.exception("فشل جلب مراجعي إدارة طلب التشكيل")
        return
    await _notify_many(
        recipient_ids,
        event_type=event_type,
        title=title,
        body=body,
        related_entity_type="committee_request",
        related_entity_id=request.request_id,
        exclude_user_id=actor_user_id,
    )


async def notify_committee_request_submitted(
    request: CommitteeFormationRequest, *, actor_user_id: uuid.UUID
) -> None:
    """
    الطلب وصل للمرحلة التالية: لدى مدير الإدارة → مراجعو الإدارة المباشرة،
    وإلا → كل من يملك committees.request.update (المكتب التنفيذي).
    """
    if request.status == CommitteeRequestStatus.department_review:
        await _notify_department_reviewers(
            request,
            event_type="committee_request_department_review",
            title=f"طلب تشكيل لجنة بانتظار مراجعتك: {request.committee_name}",
            body=f"مقدّم الطلب: {request.requester.first_name} {request.requester.last_name}",
            actor_user_id=actor_user_id,
        )
        return
    await _notify_permission_holders(
        "committees.request.update",
        event_type="committee_request_submitted",
        title=f"طلب لجنة بانتظار المراجعة: {request.committee_name}",
        related_entity_type="committee_request",
        related_entity_id=request.request_id,
        exclude_user_id=actor_user_id,
    )


async def notify_committee_request_returned_to_admin(
    request: CommitteeFormationRequest, *, actor_user_id: uuid.UUID
) -> None:
    """
    إرجاع الطلب خطوة للخلف مع السبب: طلب إدارة أرجعه المكتب → مراجعو الإدارة،
    وإلا → مقدّم الطلب.
    """
    if request.status == CommitteeRequestStatus.department_review:
        await _notify_department_reviewers(
            request,
            event_type="committee_request_returned_to_department",
            title=f"طلب لجنة أُعيد من المكتب التنفيذي: {request.committee_name}",
            body=request.return_reason,
            actor_user_id=actor_user_id,
        )
        return
    if request.requested_by == actor_user_id:
        return
    await _notify_user(
        request.requested_by,
        event_type="committee_request_returned_to_admin",
        title=f"طلب لجنتك أُعيد إليك للتعديل: {request.committee_name}",
        body=request.return_reason,
        related_entity_type="committee_request",
        related_entity_id=request.request_id,
    )


async def notify_committee_request_returned_to_office(
    request: CommitteeFormationRequest, *, actor_user_id: uuid.UUID
) -> None:
    """الرئيس التنفيذي يرجع الطلب للمكتب التنفيذي → بث لمن يملك committees.request.update."""
    await _notify_permission_holders(
        "committees.request.update",
        event_type="committee_request_returned_to_office",
        title=f"طلب لجنة أُعيد من الرئيس التنفيذي: {request.committee_name}",
        body=request.return_reason,
        related_entity_type="committee_request",
        related_entity_id=request.request_id,
        exclude_user_id=actor_user_id,
    )


async def notify_committee_request_escalated(
    request: CommitteeFormationRequest, *, actor_user_id: uuid.UUID
) -> None:
    """رفع الطلب للاعتماد → بث لمن يملك committees.request.approve (الرئيس التنفيذي)."""
    await _notify_permission_holders(
        "committees.request.approve",
        event_type="committee_request_escalated",
        title=f"طلب لجنة بانتظار اعتمادك: {request.committee_name}",
        related_entity_type="committee_request",
        related_entity_id=request.request_id,
        exclude_user_id=actor_user_id,
    )


async def notify_committee_request_approved(
    request: CommitteeFormationRequest, *, actor_user_id: uuid.UUID
) -> None:
    """إشعار صاحب الطلب باعتماده نهائيًا (داخل النظام فقط — راجعي
    notify_committee_created أدناه للبريد الموجَّه لأعضاء اللجنة أنفسهم)."""
    # مقدّم الطلب، والآدمن اللي أرسله لو كان طلب إدارة (قرار 2026-12-23).
    await _notify_many(
        [uid for uid in (request.requested_by, request.forwarded_by) if uid is not None],
        event_type="committee_request_approved",
        title=f"تم اعتماد طلب تشكيل اللجنة: {request.committee_name}",
        related_entity_type="committee_request",
        related_entity_id=request.request_id,
        exclude_user_id=actor_user_id,
    )


async def notify_committee_created(committee: Committee, *, member_emails: list[str] | None = None) -> None:
    """
    member_emails (إصلاح 2026-12-03): بريد الأعضاء يُمرَّر جاهزًا من المستدعي
    (من proposed_members المحمَّلين بالطلب) — committee.members غير محمَّلة
    على مسار الطلب (raiseload)، فكان هذا البريد يفشل بصمت داخل run_detached.
    None = الرجوع لـcommittee.members (للمستدعين اللي يحمّلونها فعليًا).

    تحديث 2026-09-16 (طلب لاما): بريد إلكتروني لكل أعضاء اللجنة فور
    اعتماد طلب تشكيلها فعليًا وإنشائها — بخلاف notify_committee_request_approved
    أعلاه (تلك تُخطر صاحب الطلب فقط، بالإشعار الداخلي فقط). بريد فقط
    حاليًا بلا إشعار داخل النظام — لم تُطلَب هذي القناة الثانية هنا.
    """
    subject = f"تم إنشاء لجنة: {committee.name}"
    body = _wrap_html(
        "<p>تم اعتماد وإنشاء اللجنة التالية:</p>"
        f"<h3>{committee.name}</h3>"
        + (
            # اللجنة الدائمة بلا تاريخ انتهاء (الهجرة 0037).
            "<p><strong>نوع اللجنة:</strong> دائمة</p>"
            if committee.end_date is None
            else f"<p><strong>تاريخ انتهاء عمل اللجنة:</strong> "
            f"{committee.end_date.strftime('%Y-%m-%d')}</p>"
        )
    )
    recipients = member_emails if member_emails is not None else _committee_member_emails(committee)
    await send_email(to=recipients, subject=subject, html_body=body)


async def notify_committee_request_rejected(
    request: CommitteeFormationRequest, *, actor_user_id: uuid.UUID
) -> None:
    """إشعار صاحب الطلب برفضه، مع سبب الرفض."""
    # مقدّم الطلب، والآدمن اللي أرسله لو كان طلب إدارة (قرار 2026-12-23).
    await _notify_many(
        [uid for uid in (request.requested_by, request.forwarded_by) if uid is not None],
        event_type="committee_request_rejected",
        title=f"تم رفض طلب تشكيل اللجنة: {request.committee_name}",
        body=request.rejection_reason,
        related_entity_type="committee_request",
        related_entity_id=request.request_id,
        exclude_user_id=actor_user_id,
    )


# =====================================================================
# القرارات — راجعي app/services/decision_service.py
# =====================================================================


async def notify_decision_created(decision: Decision, *, actor_user_id: uuid.UUID) -> None:
    """
    قرار جديد → إشعار كل أعضاء اللجنة (decision.assignees، مشتقّة تلقائيًا
    من العضوية) داخل النظام. تحديث 2026-09-16 (طلب لاما): بريد إلكتروني
    لنفس المستلمين أيضًا (باستثناء منشئ القرار نفسه، نفس منطق الإشعار
    الداخلي أدناه).
    """
    recipient_emails = [
        u.email for u in decision.assignees if u.email and u.user_id != actor_user_id
    ]
    if recipient_emails:
        subject = f"قرار جديد: {decision.title}"
        body = _wrap_html(
            f"<p>تم إنشاء قرار جديد ضمن لجنة <strong>{decision.committee.name}</strong>:</p>"
            f"<h3>{decision.title}</h3>"
        )
        await send_email(to=recipient_emails, subject=subject, html_body=body)
    await _notify_many(
        [u.user_id for u in decision.assignees],
        event_type="decision_created",
        title=f"قرار جديد: {decision.title}",
        body=f"ضمن لجنة {decision.committee.name}.",
        related_entity_type="decision",
        related_entity_id=decision.decision_id,
        exclude_user_id=actor_user_id,
    )


async def notify_decision_voting_opened(decision: Decision, *, actor_user_id: uuid.UUID) -> None:
    """
    فتح التصويت → إشعار كل أعضاء اللجنة (decision.assignees). تبسيط
    متعمَّد: المُصوِّتون الفعليون (_committee_voter_ids بـdecision_service)
    مجموعة فرعية منهم غالبًا، لكن دالة الإشعارات هنا لا تستورد دوالًا
    خاصة (_prefixed) من خدمة أخرى (فصل طبقات) — التنبيه لكل الأعضاء عن
    فتح التصويت غير ضار حتى لمن لا يصوّت فعليًا.
    """
    await _notify_many(
        [u.user_id for u in decision.assignees],
        event_type="decision_voting_opened",
        title=f"فُتح التصويت على قرار: {decision.title}",
        body=f"ضمن لجنة {decision.committee.name}.",
        related_entity_type="decision",
        related_entity_id=decision.decision_id,
        exclude_user_id=actor_user_id,
    )


async def notify_decision_approved(decision: Decision, *, actor_user_id: uuid.UUID) -> None:
    """اعتماد القرار نهائيًا → إشعار كل أعضاء اللجنة."""
    await _notify_many(
        [u.user_id for u in decision.assignees],
        event_type="decision_approved",
        title=f"تم اعتماد القرار: {decision.title}",
        body=f"ضمن لجنة {decision.committee.name}.",
        related_entity_type="decision",
        related_entity_id=decision.decision_id,
        exclude_user_id=actor_user_id,
    )


async def notify_decision_rejected(decision: Decision) -> None:
    """
    رفض تلقائي لعدم تحقق الأغلبية (decision_service._maybe_close_voting) →
    إشعار كل أعضاء اللجنة. بدون actor_user_id (بخلاف باقي دوال decision.*
    أعلاه) عمدًا: هذا حدث آلي بحت لا يُطلقه أي مستخدم بفعل مباشر (يحدث
    كسليًا عند أي تفاعل يصادف انتهاء موعد التصويت أو اكتمال تصويت الجميع
    — راجعي docstring decision_service.py)، فلا يوجد "فاعل" منطقي يُستثنى
    من الإشعار.
    """
    await _notify_many(
        [u.user_id for u in decision.assignees],
        event_type="decision_rejected",
        title=f"تم رفض القرار: {decision.title}",
        body=decision.rejection_reason or f"ضمن لجنة {decision.committee.name}.",
        related_entity_type="decision",
        related_entity_id=decision.decision_id,
    )


# =====================================================================
# التذاكر (الدعم الفني) — نقاط الإطلاق بـapp/api/v1/tickets.py والمجدول.
# القسم 8 بمواصفات التذاكر (tickets_spec.md):
# - الجرس لكل حدث، والإيميل تنبيه مختصر **بدون محتوى الرسالة** (رقم التذكرة
#   ورابطها فقط)، لأن المحادثة تبقى داخل المنصة.
# - إيميلات التذاكر غير أساسية (essential=False): تلتزم بمفتاح
#   EMAIL_NOTIFICATIONS_ENABLED — مقفل حاليًا، وتشتغل تلقائيًا لما ينفتح.
# - الفاعل ما يوصله إشعار عن فعله، والملاحظات الداخلية ما لها إشعار.
# - أعضاء الدعم = من يملك tickets.view_all بنطاق "all" عبر أي من أدواره.
# =====================================================================

_TICKET_ENTITY = "ticket"


def _ticket_link(ticket: Ticket) -> str | None:
    """رابط التذكرة بالمنصة (لو FRONTEND_URL مضبوط) — يُضاف لإيميل التنبيه."""
    if not settings.FRONTEND_URL:
        return None
    return f"{settings.FRONTEND_URL.rstrip('/')}/tickets/{ticket.ticket_id}"


async def _ticket_support_ids() -> list[uuid.UUID]:
    """
    الهدف: معرّفات أعضاء الدعم المؤهلين الآن (جلسة مستقلة — يُستدعى منفصلًا عن الطلب).
    المخرجات: قائمة (فاضية لو فشل الاستعلام — يُسجَّل الفشل ولا يُرفع).
    """
    from app.services.ticket_service.access import eligible_support_user_ids_query

    try:
        async with AsyncSessionLocal() as session:
            return list((await session.scalars(eligible_support_user_ids_query())).all())
    except Exception:
        logger.exception("فشل جلب أعضاء الدعم لإشعار تذكرة")
        return []


async def _ticket_email(recipient_ids: Iterable[uuid.UUID], *, ticket: Ticket, subject: str, line: str) -> None:
    """
    الهدف: إيميل تنبيه مختصر لتذكرة — سطر واحد + الرابط + "لا ترد على هذا البريد".

    المدخلات: المستلمون (معرّفات)، التذكرة، عنوان الرسالة، والسطر (بدون محتوى المحادثة).
    التأثيرات الجانبية: استعلام بريد المستلمين النشطين، ثم send_email (essential=False).
    لا يرفع استثناء (نفس فلسفة send_email).
    """
    ids = {uid for uid in recipient_ids}
    if not ids:
        return
    try:
        async with AsyncSessionLocal() as session:
            emails = list(
                (
                    await session.scalars(
                        select(User.email).where(
                            User.user_id.in_(ids), User.deleted_at.is_(None), User.status == "active"
                        )
                    )
                ).all()
            )
    except Exception:
        logger.exception("فشل جلب بريد مستلمي إشعار تذكرة")
        return
    link = _ticket_link(ticket)
    link_html = f'<p><a href="{_escape_html(link)}">فتح التذكرة</a></p>' if link else ""
    body = _wrap_html(
        f"<p>{_escape_html(line)}</p>{link_html}"
        '<p style="color:#6b7280;font-size:12px;">هذا تنبيه آلي — لا ترد على هذا البريد. المحادثة داخل المنصة.</p>'
    )
    await send_email(to=emails, subject=subject, html_body=body, essential=False)


async def notify_ticket_created(ticket: Ticket, *, actor_user_id: uuid.UUID) -> None:
    """
    الهدف: تذكرة جديدة ← كل أعضاء الدعم (جرس + إيميل).
    المدخلات: التذكرة بعد الحفظ، ومرسلها (يُستبعد لو كان عضو دعم).
    """
    recipients = [uid for uid in await _ticket_support_ids() if uid != actor_user_id]
    await _notify_many(
        recipients,
        event_type="ticket_created",
        title=f"تذكرة جديدة {ticket.ticket_number}: {ticket.title}",
        related_entity_type=_TICKET_ENTITY,
        related_entity_id=ticket.ticket_id,
    )
    await _ticket_email(
        recipients,
        ticket=ticket,
        subject=f"تذكرة دعم جديدة {ticket.ticket_number}",
        line=f"وصلت تذكرة دعم جديدة {ticket.ticket_number}، افتحها من المنصة.",
    )


async def notify_ticket_requester_replied(
    ticket: Ticket, *, actor_user_id: uuid.UUID, reopened: bool
) -> None:
    """
    الهدف: رد مقدّم الطلب ← المسند إليه، وإذا غير مسندة (أو المسند ما عاد
    عضو دعم): كل الدعم. إعادة الفتح لها عنوان خاص (جرس + إيميل).
    """
    support_ids = await _ticket_support_ids()
    if ticket.assignee_id is not None and ticket.assignee_id in support_ids:
        recipients = [ticket.assignee_id]
    else:
        recipients = support_ids
    recipients = [uid for uid in recipients if uid != actor_user_id]
    if reopened:
        title = f"أُعيد فتح التذكرة {ticket.ticket_number}"
        line = f"مقدّم الطلب أعاد فتح التذكرة {ticket.ticket_number}، افتحها من المنصة."
    else:
        title = f"رد جديد على التذكرة {ticket.ticket_number}"
        line = f"وصل رد جديد على التذكرة {ticket.ticket_number}، افتحها من المنصة."
    await _notify_many(
        recipients,
        event_type="ticket_reopened" if reopened else "ticket_replied",
        title=title,
        related_entity_type=_TICKET_ENTITY,
        related_entity_id=ticket.ticket_id,
    )
    await _ticket_email(recipients, ticket=ticket, subject=title, line=line)


async def notify_ticket_support_replied(ticket: Ticket, *, actor_user_id: uuid.UUID) -> None:
    """
    الهدف: رد الدعم (مع أي تغيير حالة بنفس الخطوة) ← مقدّم الطلب، إشعار واحد
    فقط (القسم 8). لو صارت "تم الحل" العنوان يقول كذا (جرس + إيميل).
    """
    if ticket.requester_id == actor_user_id:
        return
    if ticket.status == "resolved":
        title = f"تم حل تذكرتك {ticket.ticket_number}"
        line = f"تم حل تذكرتك {ticket.ticket_number}، افتحها من المنصة. لو ما انحلت، رد عليها خلال 4 أيام."
    else:
        title = f"وصلك رد على تذكرتك {ticket.ticket_number}"
        line = f"وصلك رد على تذكرتك {ticket.ticket_number}، افتحها من المنصة."
    await _notify_user(
        ticket.requester_id,
        event_type="ticket_resolved" if ticket.status == "resolved" else "ticket_replied",
        title=title,
        related_entity_type=_TICKET_ENTITY,
        related_entity_id=ticket.ticket_id,
    )
    await _ticket_email([ticket.requester_id], ticket=ticket, subject=title, line=line)


async def notify_ticket_resolved(ticket: Ticket, *, actor_user_id: uuid.UUID) -> None:
    """الهدف: تغيير الحالة إلى "تم الحل" بدون رد ← مقدّم الطلب (جرس + إيميل)."""
    if ticket.requester_id == actor_user_id:
        return
    title = f"تم حل تذكرتك {ticket.ticket_number}"
    await _notify_user(
        ticket.requester_id,
        event_type="ticket_resolved",
        title=title,
        related_entity_type=_TICKET_ENTITY,
        related_entity_id=ticket.ticket_id,
    )
    await _ticket_email(
        [ticket.requester_id],
        ticket=ticket,
        subject=title,
        line=f"تم حل تذكرتك {ticket.ticket_number}، افتحها من المنصة. لو ما انحلت، رد عليها خلال 4 أيام.",
    )


async def notify_ticket_assigned(ticket: Ticket, *, actor_user_id: uuid.UUID) -> None:
    """الهدف: إسناد تذكرة لعضو دعم من غيره ← العضو المسند إليه (جرس فقط)."""
    if ticket.assignee_id is None or ticket.assignee_id == actor_user_id:
        return
    await _notify_user(
        ticket.assignee_id,
        event_type="ticket_assigned",
        title=f"أُسندت لك التذكرة {ticket.ticket_number}: {ticket.title}",
        related_entity_type=_TICKET_ENTITY,
        related_entity_id=ticket.ticket_id,
    )


async def notify_ticket_auto_closed(ticket_id: uuid.UUID, *, ticket_number: str, requester_id: uuid.UUID) -> None:
    """الهدف: الإغلاق التلقائي بعد 4 أيام من الحل ← مقدّم الطلب (جرس فقط)."""
    await _notify_user(
        requester_id,
        event_type="ticket_closed",
        title=f"أُغلقت تذكرتك {ticket_number}",
        body="مرّت 4 أيام على حلّها. لو تحتاج متابعة، افتح تذكرة جديدة واذكر رقم هذه.",
        related_entity_type=_TICKET_ENTITY,
        related_entity_id=ticket_id,
    )


# =====================================================================
# استعلامات المستخدم على إشعاراته — يستخدمها راوت app/api/v1/notifications.py
# مباشرة بجلسة الطلب العادية (get_db)، بخلاف كل ما سبق أعلاه (يفتح جلسته
# الخاصة لأنه يُستدعى من BackgroundTasks). كل دالة هنا تتحقق من الملكية
# صراحة (recipient_user_id == actor.user_id) — مستخدم لا يقدر يقرأ أو
# يعلّم كمقروء إشعار مستخدم آخر، حتى لو خمّن معرّفه (IDOR).
# =====================================================================


async def list_notifications(
    db: AsyncSession,
    *,
    actor: User,
    unread_only: bool = False,
    limit: int = 20,
    offset: int = 0,
) -> tuple[list[Notification], int]:
    """إشعارات المستخدم الحالي فقط، الأحدث أولًا — مع العدد الكلي لدعم الصفحات (نفس نمط audit_log)."""
    conditions = [Notification.recipient_user_id == actor.user_id]
    if unread_only:
        conditions.append(Notification.is_read.is_(False))

    total = (
        await db.execute(select(func.count()).select_from(Notification).where(*conditions))
    ).scalar_one()

    result = await db.execute(
        select(Notification)
        .where(*conditions)
        # NotificationOut أعمدة فقط — recipient (lazy="selectin") كان يجرّ
        # المستلم ودوره وكل صلاحياته ومسماه مع كل صفحة (إعادة هيكلة 2026-10-24).
        .options(raiseload("*", sql_only=True))
        .order_by(Notification.created_at.desc())
        .limit(limit)
        .offset(offset)
    )
    items = list(result.scalars().all())
    return items, total


_UNREAD_COUNT_CACHE_TTL_SECONDS = 5
_UNREAD_COUNT_KEY_PREFIX = "unread_count:"


def _unread_count_key(user_id: uuid.UUID) -> str:
    return f"{_UNREAD_COUNT_KEY_PREFIX}{user_id}"


async def _invalidate_unread_count(user_id: uuid.UUID) -> None:
    """يُستدعى فور كتابة إشعار جديد أو تعليمه كمقروء، حتى لا ينتظر
    الجرس بالـTopbar انتهاء الـTTL ليعكس التغيير."""
    try:
        await redis_client.delete(_unread_count_key(user_id))
    except Exception:
        logger.exception("فشل إبطال عداد الإشعارات المخزَّن بـRedis")


async def get_unread_count(db: AsyncSession, *, actor: User) -> int:
    """
    عداد جرس الإشعارات بالـTopbar — يُستدعى بشكل متكرر (polling) من كل
    صفحة. تحديث 2026-09-12 (تشخيص بطء الأداء): الاستعلام نفسه تافه (COUNT
    مفهرس)، لكن كل استدعاء كان يفتح اتصال DB جديدًا كاملًا (المشكلة
    موثّقة بـdb/session.py)، فالتكلفة الفعلية بالكامل كانت "فتح الاتصال"
    لا "تنفيذ الاستعلام". نخزّن الناتج بـRedis لثوانٍ قليلة بدل ما نضرب
    قاعدة البيانات بكل استدعاء — يُبطَل فورًا عند تغيّر فعلي (راجعي
    _invalidate_unread_count)، فأسوأ سيناريو هو تأخر عرض بمقدار الـTTL
    فقط في حالة نادرة، لا أكثر.
    """
    cache_key = _unread_count_key(actor.user_id)
    try:
        cached = await redis_client.get(cache_key)
        if cached is not None:
            return int(cached)
    except Exception:
        logger.exception("فشل قراءة عداد الإشعارات من Redis — نكمل بالاستعلام المباشر")

    result = await db.execute(
        select(func.count()).select_from(Notification).where(
            Notification.recipient_user_id == actor.user_id,
            Notification.is_read.is_(False),
        )
    )
    count = result.scalar_one()

    try:
        await redis_client.set(cache_key, str(count), ex=_UNREAD_COUNT_CACHE_TTL_SECONDS)
    except Exception:
        logger.exception("فشل تخزين عداد الإشعارات بـRedis")

    return count


async def _load_own_notification(db: AsyncSession, *, actor: User, notification_id: uuid.UUID) -> Notification:
    notification = (
        await db.execute(
            select(Notification)
            .where(Notification.notification_id == notification_id)
            .options(raiseload("*", sql_only=True))
        )
    ).scalar_one_or_none()
    if notification is None:
        raise NotificationNotFoundError("الإشعار غير موجود")
    if notification.recipient_user_id != actor.user_id:
        raise NotificationForbiddenError("لا يمكنك الوصول لإشعار مستخدم آخر")
    return notification


async def mark_as_read(db: AsyncSession, *, actor: User, notification_id: uuid.UUID) -> Notification:
    notification = await _load_own_notification(db, actor=actor, notification_id=notification_id)
    if not notification.is_read:
        notification.is_read = True
        notification.read_at = datetime.now(UTC)
        await db.commit()
        await _invalidate_unread_count(actor.user_id)
    return notification


async def mark_all_as_read(db: AsyncSession, *, actor: User) -> int:
    """يعلّم كل إشعارات المستخدم الحالي غير المقروءة كمقروءة، ويُرجع عددها."""
    # UPDATE واحد بدل تحميل كل الإشعارات غير المقروءة (ومستلمها بشجرته)
    # ثم تعديلها واحدًا واحدًا (إعادة هيكلة 2026-10-24) — نفس النتيجة والعدد.
    result = await db.execute(
        update(Notification)
        .where(
            Notification.recipient_user_id == actor.user_id,
            Notification.is_read.is_(False),
        )
        .values(is_read=True, read_at=datetime.now(UTC))
        .execution_options(synchronize_session=False)
    )
    count = result.rowcount or 0
    if count:
        await db.commit()
        await _invalidate_unread_count(actor.user_id)
    return count


async def notify_minutes_sent_for_signature(
    minutes: MeetingMinutes, meeting: Meeting, *, actor_user_id: uuid.UUID
) -> None:
    """إرسال المحضر للتوقيع (SRS §7.2) → إشعار كل موقّع متوقَّع (صفوف
    meeting_minutes_signatures، مملوءة تلقائيًا بكل أعضاء اللجنة لحظة
    الإرسال — راجعي meeting_minutes_service.send_for_signature)."""
    await _notify_many(
        [s.user_id for s in minutes.signatures],
        event_type="minutes_sent_for_signature",
        title=f"محضر بانتظار توقيعك: {meeting.title}",
        body="يُرجى مراجعة محضر الاجتماع وتوقيعه إلكترونيًا.",
        related_entity_type="meeting",
        related_entity_id=meeting.meeting_id,
        exclude_user_id=actor_user_id,
    )


async def notify_minutes_completed(minutes: MeetingMinutes, meeting: Meeting) -> None:
    """اكتملت كل التوقيعات (اعتماد وأرشفة تلقائيان) → إشعار كل موقّع.
    بدون actor_user_id (بخلاف الدالة أعلاه) عمدًا: هذا حدث آلي عند
    اكتمال آخر توقيع، لا فاعل واحد منطقي يُستثنى منه (نفس منطق
    notify_decision_rejected أعلاه)."""
    await _notify_many(
        [s.user_id for s in minutes.signatures],
        event_type="minutes_completed",
        title=f"اكتملت توقيعات المحضر: {meeting.title}",
        body="أصبح المحضر وثيقة رسمية معتمدة ومؤرشفة.",
        related_entity_type="meeting",
        related_entity_id=meeting.meeting_id,
    )
