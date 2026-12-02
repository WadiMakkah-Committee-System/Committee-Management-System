"""
الهدف:
إشعارات مهام الجهات (داخل المنصة + بريد مختصر) — المرحلة 2.

المسؤولية:
- notify_task_event: يكتب إشعارًا داخليًا لكل مستلم ويرسل بريدًا قصيرًا برابط المهمة.

التأثيرات الجانبية: كتابة في جدول notifications (جلسة مستقلة)، وإرسال بريد.
لا يرفع استثناء أبدًا (نفس فلسفة notification_service) — يُستدعى عبر run_detached
بعد نجاح العملية، فلا يؤخر الطلب ولا يُفشله.

الاعتماديات: notification_service (كتابة الإشعار وإبطال عداد غير المقروء)،
email_client.send_email، AsyncSessionLocal.
"""

import logging
import uuid
from html import escape

from sqlalchemy import select

from app.core.config import settings
from app.core.email_client import send_email
from app.db.session import AsyncSessionLocal
from app.models.user import User
from app.services import notification_service

logger = logging.getLogger(__name__)

#: نوع الكيان في جدول notifications — الواجهة توجّهه إلى /tasks/entity/<id>.
RELATED_TYPE = "gov_task"


def task_link(task_id: uuid.UUID) -> str | None:
    if not settings.FRONTEND_URL:
        return None
    return f"{settings.FRONTEND_URL.rstrip('/')}/tasks/entity/{task_id}"


async def notify_task_event(
    recipient_ids: set[uuid.UUID],
    *,
    task_id: uuid.UUID,
    event_type: str,
    title: str,
    body: str,
    actor_user_id: uuid.UUID,
) -> None:
    """
    المدخلات: المستلمون، المهمة، نوع الحدث (gov_task_assigned/replied/status)، العنوان والسطر.
    ملاحظة: المنفّذ نفسه يُستبعد دائمًا.
    """
    ids = {uid for uid in recipient_ids if uid and uid != actor_user_id}
    if not ids:
        return
    try:
        await notification_service._notify_many(  # noqa: SLF001 — نفس كاتب الإشعارات الموحّد للنواة
            ids,
            event_type=event_type,
            title=title,
            body=body,
            related_entity_type=RELATED_TYPE,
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
        link = task_link(task_id)
        link_html = f'<p><a href="{escape(link)}">فتح المهمة</a></p>' if link else ""
        html = (
            '<div dir="rtl" style="font-family: Tahoma, Arial, sans-serif; font-size: 14px; color: #1f2937;">'
            f"<h3>{escape(title)}</h3><p>{escape(body)}</p>{link_html}"
            '<p style="color:#6b7280;font-size:12px;">تنبيه آلي — الرد يتم داخل المنصة.</p></div>'
        )
        await send_email(to=[e for e in emails if e], subject=title, html_body=html, essential=False)
    except Exception:
        logger.exception("فشل إشعار مهمة جهة")
