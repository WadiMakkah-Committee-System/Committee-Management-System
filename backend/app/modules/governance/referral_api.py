"""
الهدف:
واجهات إحالة القرارات المعتمدة — المرحلة 3 (تحت /api/v1/governance/referrals).

المسارات:
- GET  /referrals/decision/{decision_id}       لوحة الإحالة داخل صفحة القرار      (200)
- GET  /referrals?side=incoming|outgoing         الإحالات المرئية لي               (200)
- POST /referrals                                إحالة قرار معتمد لجهة   (201 / 400 / 403 / 404 / 409)
- GET  /referrals/{id}                           تفاصيل الإحالة (للاطلاع فقط)       (200 / 404)
- POST /referrals/{id}/attachments               مرفق اختياري (الجهة المُحيلة) (201 / 400 / 403 / 404)
- GET  /referrals/{id}/attachments/{aid}/download  تنزيل (كل من يرى الإحالة)     (200 / 404)

الحماية (في الخادم): require_module("governance")، ثم مستخدم مسجّل، وكل
الصلاحيات تُفحص لكل إحالة (عضوية اللجنة + gov.decisions.refer + المسارات).
لا يوجد أي مسار لتعديل الإحالة أو الرد عليها أو التصويت — بقرار المتطلبات.
"""

import uuid
from typing import Literal

from fastapi import APIRouter, Depends, File, HTTPException, Query, Response, UploadFile, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.v1.documents import _content_disposition
from app.core.dependencies import CurrentUser
from app.core.modules.registry import require_module
from app.db.session import get_db
from app.modules.governance import referral_services as svc
from app.modules.governance.manifest import MODULE_KEY
from app.modules.governance.referral_schemas import (
    GovDecisionReferralPanel,
    GovReferralAttachmentOut,
    GovReferralCreate,
    GovReferralDetailOut,
    GovReferralOut,
)
from app.modules.governance.services import GovConflictError

router = APIRouter(
    prefix="/governance/referrals", tags=["Governance referrals (module)"], dependencies=[require_module(MODULE_KEY)]
)

_ERRORS = (svc.GovReferralNotFound, svc.GovReferralForbidden, ValueError)


def _http(exc: Exception) -> HTTPException:
    """تحويل أخطاء الخدمة إلى HTTP برسالة عربية آمنة."""
    if isinstance(exc, svc.GovReferralNotFound):
        return HTTPException(status.HTTP_404_NOT_FOUND, "غير موجود")
    if isinstance(exc, svc.GovReferralForbidden):
        return HTTPException(status.HTTP_403_FORBIDDEN, str(exc) or "غير مسموح")
    if isinstance(exc, GovConflictError):
        return HTTPException(status.HTTP_409_CONFLICT, str(exc))
    return HTTPException(status.HTTP_400_BAD_REQUEST, str(exc))


@router.get("/decision/{decision_id}", response_model=GovDecisionReferralPanel)
async def decision_panel(
    decision_id: uuid.UUID, current_user: CurrentUser, db: AsyncSession = Depends(get_db)
) -> GovDecisionReferralPanel:
    """فارغة (can_refer=false وبلا إحالات) لمن لا يملك الإحالة — فلا يظهر شيء في صفحة القرار."""
    return await svc.decision_panel(db, actor=current_user, decision_id=decision_id)


@router.get("", response_model=list[GovReferralOut])
async def list_referrals(
    current_user: CurrentUser,
    side: Literal["incoming", "outgoing"] | None = Query(default=None),
    db: AsyncSession = Depends(get_db),
) -> list[GovReferralOut]:
    return await svc.list_referrals(db, actor=current_user, side=side)


@router.post("", response_model=GovReferralOut, status_code=status.HTTP_201_CREATED)
async def create_referral(
    payload: GovReferralCreate, current_user: CurrentUser, db: AsyncSession = Depends(get_db)
) -> GovReferralOut:
    try:
        return await svc.create_referral(db, actor=current_user, payload=payload)
    except _ERRORS as exc:
        raise _http(exc) from exc


@router.get("/{referral_id}", response_model=GovReferralDetailOut)
async def get_referral(
    referral_id: uuid.UUID, current_user: CurrentUser, db: AsyncSession = Depends(get_db)
) -> GovReferralDetailOut:
    try:
        return await svc.get_referral(db, actor=current_user, referral_id=referral_id)
    except _ERRORS as exc:
        raise _http(exc) from exc


@router.post("/{referral_id}/attachments", response_model=GovReferralAttachmentOut, status_code=status.HTTP_201_CREATED)
async def add_attachment(
    referral_id: uuid.UUID, current_user: CurrentUser, file: UploadFile = File(...), db: AsyncSession = Depends(get_db)
) -> GovReferralAttachmentOut:
    content = await file.read()
    try:
        return await svc.add_attachment(
            db,
            actor=current_user,
            referral_id=referral_id,
            file_name=file.filename or "unnamed",
            mime_type=file.content_type or "application/octet-stream",
            content=content,
        )
    except _ERRORS as exc:
        raise _http(exc) from exc


@router.get("/{referral_id}/attachments/{attachment_id}/download")
async def download_attachment(
    referral_id: uuid.UUID, attachment_id: uuid.UUID, current_user: CurrentUser, db: AsyncSession = Depends(get_db)
) -> Response:
    try:
        attachment, content = await svc.download_attachment(
            db, actor=current_user, referral_id=referral_id, attachment_id=attachment_id
        )
    except _ERRORS as exc:
        raise _http(exc) from exc
    return Response(
        content=content,
        media_type=attachment.mime_type,
        headers={"Content-Disposition": _content_disposition(attachment.file_name)},
    )
