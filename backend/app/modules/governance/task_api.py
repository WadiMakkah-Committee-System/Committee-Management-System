"""
الهدف:
واجهات مهام الجهات — المرحلة 2 (كلها تحت /api/v1/governance/tasks).

المسارات:
- GET  /tasks/assign-options                  لجاني التي أُسند منها + الجهات المسموحة   (200)
- GET  /tasks?side=incoming|outgoing           مهام الجهات المرئية لي                    (200)
- POST /tasks                                  إسناد مهمة لجهة             (201 / 400 / 403)
- GET  /tasks/{id}                             التفاصيل + الردود + المرفقات + المسار     (200 / 404)
- PATCH /tasks/{id}/status                     تغيير الحالة (الجهة المستلمة)  (200 / 403 / 404)
- POST /tasks/{id}/replies                     رد (الطرفان)                 (201 / 403 / 404)
- PATCH /tasks/{id}/replies/{rid}               تعديل رد خلال المهلة (صاحبه)  (200 / 400 / 403 / 404)
- DELETE /tasks/{id}/replies/{rid}              حذف رد خلال المهلة (صاحبه)   (200 / 400 / 403 / 404)
- POST /tasks/{id}/attachments                 مرفق (الجهة المستلمة)   (201 / 400 / 403 / 404)
- GET  /tasks/{id}/attachments/{aid}/download  تنزيل (كل من يرى المهمة)          (200 / 404)

الحماية (في الخادم):
1) require_module("governance") — 404 إذا كانت الوحدة معطلة.
2) مستخدم مسجّل (CurrentUser). بقية الصلاحيات تُفحص لكل مهمة في access.py
   (عضوية اللجنة + صلاحيات الأدوار) — لا يُوثق بأي دور أو معرف يرسله المتصفح.
3) المهمة غير المرئية = 404 (لا نكشف وجودها).
"""

import uuid
from typing import Literal

from fastapi import APIRouter, Depends, File, HTTPException, Query, Response, UploadFile, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.v1.documents import _content_disposition
from app.core.dependencies import CurrentUser
from app.core.modules.registry import require_module
from app.db.session import get_db
from app.modules.governance import task_services as svc
from app.modules.governance.manifest import MODULE_KEY
from app.modules.governance.task_schemas import (
    GovAssignOption,
    GovEntityTaskBriefOut,
    GovTaskAttachmentOut,
    GovTaskCreate,
    GovTaskDetailOut,
    GovTaskOut,
    GovTaskReplyCreate,
    GovTaskReplyEdit,
    GovTaskReplyOut,
    GovTaskStatusUpdate,
)
from app.services.meeting_service.errors import MeetingForbiddenError, MeetingNotFoundError

router = APIRouter(prefix="/governance/tasks", tags=["Governance tasks (module)"], dependencies=[require_module(MODULE_KEY)])


def _http(exc: Exception) -> HTTPException:
    """تحويل أخطاء الخدمة إلى HTTP برسالة عربية آمنة (بلا تفاصيل داخلية)."""
    if isinstance(exc, svc.GovTaskNotFound):
        return HTTPException(status.HTTP_404_NOT_FOUND, "المهمة غير موجودة")
    if isinstance(exc, svc.GovTaskForbidden):
        return HTTPException(status.HTTP_403_FORBIDDEN, str(exc) or "غير مسموح")
    return HTTPException(status.HTTP_400_BAD_REQUEST, str(exc))


_ERRORS = (svc.GovTaskNotFound, svc.GovTaskForbidden, ValueError)


@router.get("/assign-options", response_model=list[GovAssignOption])
async def assign_options(current_user: CurrentUser, db: AsyncSession = Depends(get_db)) -> list[GovAssignOption]:
    """فارغة = المستخدم لا يُسند لأي جهة (فيختفي زر "إسناد لجهة")."""
    return await svc.assign_options(db, current_user)


@router.get("/by-committee/{committee_id}", response_model=list[GovEntityTaskBriefOut])
async def list_committee_entity_tasks(
    committee_id: uuid.UUID, current_user: CurrentUser, db: AsyncSession = Depends(get_db)
) -> list[GovEntityTaskBriefOut]:
    """
    لصفحة الوثائق > مرفقات اللجنة (طلب لجين 2026-12) — تدمجها الواجهة مع
    مهام النواة العادية لنفس اللجنة بقائمة واحدة. فارغة دائمًا للجنة غير
    مرتبطة بوحدة الحوكمة (لا GovEntity لها).
    """
    try:
        return await svc.list_committee_entity_tasks_brief(db, actor=current_user, committee_id=committee_id)
    except MeetingNotFoundError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc) or "اللجنة غير موجودة") from exc
    except MeetingForbiddenError as exc:
        raise HTTPException(status.HTTP_403_FORBIDDEN, str(exc) or "غير مسموح") from exc


@router.get("", response_model=list[GovTaskOut])
async def list_tasks(
    current_user: CurrentUser,
    side: Literal["incoming", "outgoing"] | None = Query(default=None),
    db: AsyncSession = Depends(get_db),
) -> list[GovTaskOut]:
    return await svc.list_tasks(db, actor=current_user, side=side)


@router.post("", response_model=GovTaskOut, status_code=status.HTTP_201_CREATED)
async def create_task(payload: GovTaskCreate, current_user: CurrentUser, db: AsyncSession = Depends(get_db)) -> GovTaskOut:
    try:
        return await svc.create_task(db, actor=current_user, payload=payload)
    except _ERRORS as exc:
        raise _http(exc) from exc


@router.get("/{task_id}", response_model=GovTaskDetailOut)
async def get_task(task_id: uuid.UUID, current_user: CurrentUser, db: AsyncSession = Depends(get_db)) -> GovTaskDetailOut:
    try:
        return await svc.get_task_detail(db, actor=current_user, task_id=task_id)
    except _ERRORS as exc:
        raise _http(exc) from exc


@router.patch("/{task_id}/status", response_model=GovTaskDetailOut)
async def update_status(
    task_id: uuid.UUID, payload: GovTaskStatusUpdate, current_user: CurrentUser, db: AsyncSession = Depends(get_db)
) -> GovTaskDetailOut:
    try:
        return await svc.update_status(db, actor=current_user, task_id=task_id, status=payload.status)
    except _ERRORS as exc:
        raise _http(exc) from exc


@router.post("/{task_id}/replies", response_model=GovTaskReplyOut, status_code=status.HTTP_201_CREATED)
async def add_reply(
    task_id: uuid.UUID, payload: GovTaskReplyCreate, current_user: CurrentUser, db: AsyncSession = Depends(get_db)
) -> GovTaskReplyOut:
    try:
        return await svc.add_reply(db, actor=current_user, task_id=task_id, body=payload.body)
    except _ERRORS as exc:
        raise _http(exc) from exc


@router.patch("/{task_id}/replies/{reply_id}", response_model=GovTaskDetailOut)
async def edit_reply(
    task_id: uuid.UUID,
    reply_id: uuid.UUID,
    payload: GovTaskReplyEdit,
    current_user: CurrentUser,
    db: AsyncSession = Depends(get_db),
) -> GovTaskDetailOut:
    try:
        return await svc.edit_reply(db, actor=current_user, task_id=task_id, reply_id=reply_id, body=payload.body)
    except _ERRORS as exc:
        raise _http(exc) from exc


@router.delete("/{task_id}/replies/{reply_id}", response_model=GovTaskDetailOut)
async def delete_reply(
    task_id: uuid.UUID, reply_id: uuid.UUID, current_user: CurrentUser, db: AsyncSession = Depends(get_db)
) -> GovTaskDetailOut:
    try:
        return await svc.delete_reply(db, actor=current_user, task_id=task_id, reply_id=reply_id)
    except _ERRORS as exc:
        raise _http(exc) from exc


@router.post("/{task_id}/attachments", response_model=GovTaskAttachmentOut, status_code=status.HTTP_201_CREATED)
async def add_attachment(
    task_id: uuid.UUID, current_user: CurrentUser, file: UploadFile = File(...), db: AsyncSession = Depends(get_db)
) -> GovTaskAttachmentOut:
    content = await file.read()
    try:
        return await svc.add_attachment(
            db,
            actor=current_user,
            task_id=task_id,
            file_name=file.filename or "unnamed",
            mime_type=file.content_type or "application/octet-stream",
            content=content,
        )
    except _ERRORS as exc:
        raise _http(exc) from exc


@router.get("/{task_id}/attachments/{attachment_id}/download")
async def download_attachment(
    task_id: uuid.UUID, attachment_id: uuid.UUID, current_user: CurrentUser, db: AsyncSession = Depends(get_db)
) -> Response:
    try:
        attachment, content = await svc.download_attachment(
            db, actor=current_user, task_id=task_id, attachment_id=attachment_id
        )
    except _ERRORS as exc:
        raise _http(exc) from exc
    return Response(
        content=content,
        media_type=attachment.mime_type,
        headers={"Content-Disposition": _content_disposition(attachment.file_name)},
    )
