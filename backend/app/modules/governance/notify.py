"""
الهدف:
إشعارات الوحدة (داخل المنصة + بريد مختصر): مهام الجهات، وإسناد القرارات وتعميمها.

المسؤولية:
- notify_task_event: إشعار مهمة جهة (المرحلة 2).
- notify_decision_assignment_event: إشعار إسناد قرار (g0004).
- notify_decision_share: إشعار تعميم قرار على أعضاء اللجنة (g0004).
كلها تكتب إشعارًا داخليًا لكل مستلم وترسل بريدًا قصيرًا برابط الصفحة.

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

#: أنواع الكيانات في جدول notifications — الواجهة توجّهها (راجعي manifest.ts).
RELATED_TYPE = "gov_task"
DECISION_ASSIGNMENT_TYPE = "gov_decision_assignment"
DECISION_SHARE_TYPE = "gov_decision_share"
# التعميم يفتح صفحة القرار نفسها (العضو يشوفها أصلًا)، والإسناد يفتح صفحة الإسناد.
_PATHS = {
    RELATED_TYPE: "/tasks/entity/",
    DECISION_ASSIGNMENT_TYPE: "/decisions/assigned/",
    DECISION_SHARE_TYPE: "/decisions/",
}


def page_link(related_type: str, entity_id: uuid.UUID) -> str | None:
    if not settings.FRONTEND_URL:
        return None
    return f"{settings.FRONTEND_URL.rstrip('/')}{_PATHS[related_type]}{entity_id}"


async def notify_task_event(
    recipient_ids: set[uuid.UUID], *, task_id: uuid.UUID, event_type: str, title: str, body: str, actor_user_id: uuid.UUID
) -> None:
    """إشعار مهمة جهة (gov_task_assigned/replied/status)."""
    await _notify(recipient_ids, RELATED_TYPE, task_id, event_type, title, body, actor_user_id)


async def notify_decision_assignment_event(
    recipient_ids: set[uuid.UUID],
    *,
    assignment_id: uuid.UUID,
    event_type: str,
    title: str,
    body: str,
    actor_user_id: uuid.UUID,
) -> None:
    """إشعار إسناد قرار (gov_decision_assigned / gov_decision_replied / gov_decision_status)."""
    await _notify(recipient_ids, DECISION_ASSIGNMENT_TYPE, assignment_id, event_type, title, body, actor_user_id)


async def notify_decision_share(
    recipient_ids: set[uuid.UUID], *, decision_id: uuid.UUID, title: str, body: str, actor_user_id: uuid.UUID
) -> None:
    """إشعار تعميم قرار (gov_decision_shared) — الرابط لصفحة القرار نفسها."""
    await _notify(recipient_ids, DECISION_SHARE_TYPE, decision_id, "gov_decision_shared", title, body, actor_user_id)


async def _notify(
    recipient_ids: set[uuid.UUID],
    related_type: str,
    entity_id: uuid.UUID,
    event_type: str,
    title: str,
    body: str,
    actor_user_id: uuid.UUID,
) -> None:
    """
    المدخلات: المستلمون، نوع الكيان ومعرّفه، نوع الحدث، العنوان والسطر.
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
            related_entity_type=related_type,
            related_entity_id=entity_id,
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
        link = page_link(related_type, entity_id)
        link_html = f'<p><a href="{escape(link)}">فتح في المنصة</a></p>' if link else ""
        html = (
            '<div dir="rtl" style="font-family: Tahoma, Arial, sans-serif; font-size: 14px; color: #1f2937;">'
            f"<h3>{escape(title)}</h3><p>{escape(body)}</p>{link_html}"
            '<p style="color:#6b7280;font-size:12px;">تنبيه آلي — التفاصيل داخل المنصة.</p></div>'
        )
        await send_email(to=[e for e in emails if e], subject=title, html_body=html, essential=False)
    except Exception:
        logger.exception("فشل إشعار وحدة الحوكمة")
