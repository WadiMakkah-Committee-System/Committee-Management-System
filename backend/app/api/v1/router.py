"""
الهدف:
تجميع كل راوترات النسخة v1 من الـ API في راوتر واحد يُستورَد في main.py.
"""

from fastapi import APIRouter

from app.api.v1 import (
    audit_logs,
    auth,
    committee_attachments,
    committees,
    dashboard,
    decisions,
    departments,
    documents,
    job_titles,
    meetings,
    notifications,
    roles,
    tasks,
    tickets,
    user_signature,
    users,
)

from app.api.v1.meetings.guests import public_router as meeting_guests_public_router

api_router = APIRouter(prefix="/api/v1")
api_router.include_router(auth.router)
# قبل users.router: مسار ثابت /users/me/signature (لا يتعارض مع /users/{user_id}، للوضوح فقط).
api_router.include_router(user_signature.router)
api_router.include_router(users.router)
api_router.include_router(departments.router)
api_router.include_router(job_titles.router)
api_router.include_router(roles.router)
api_router.include_router(roles.permissions_router)
api_router.include_router(audit_logs.router)
api_router.include_router(committees.router)
api_router.include_router(committees.committees_router)
# قبل documents.router: مسارات /documents/committee-attachments/* أدق من /documents/{document_id}.
api_router.include_router(committee_attachments.router)
api_router.include_router(documents.router)
api_router.include_router(documents.categories_router)
api_router.include_router(meetings.router)
# دخول الضيوف بدون تسجيل دخول (0047) — /api/v1/public/...
api_router.include_router(meeting_guests_public_router)
api_router.include_router(decisions.router)
api_router.include_router(tasks.router)
# التذاكر (الدعم الفني — migration 0051).
api_router.include_router(tickets.router)
api_router.include_router(notifications.router)
api_router.include_router(dashboard.router)

# الوحدات القابلة للتفعيل والإيقاف (المرحلة 0 — 2026-12-02): آخر خطوة دائمًا،
# بعد كل راوترات النواة. الوحدات غير المفعلة لا تُستورد ولا تُسجَّل مساراتها.
# راجعي app/core/modules/registry.py.
from app.core.modules.registry import load_modules  # noqa: E402

load_modules(api_router)
