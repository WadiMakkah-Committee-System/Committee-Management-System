"""
الهدف:
واجهات إسناد القرارات وتعميمها في وحدة الحوكمة (g0004 — بدل إحالة القرارات).
مرجع المتطلبات: claude/decision_assignments_spec.md (مشروع "ادارة اللجان").

المسارات (كلها تحت /api/v1/governance):
- GET    /decision-assignments/options                       لجاني اللي أسند منها والجهات المتاحة        (200)
- GET    /decision-assignments/meeting-decisions?committee_id= قرارات الاجتماعات مجمّعة بالاجتماع        (200)
- GET    /decision-assignments?side=incoming|outgoing          الإسنادات المرئية لي                       (200)
- POST   /decision-assignments                                 إسناد قرار (multipart: payload + files)  (201 / 400 / 403 / 404 / 409)
- GET    /decision-assignments/{id}                            التفاصيل والمحادثة والمسار                  (200 / 404)
- PATCH  /decision-assignments/{id}/status                     تغيير الحالة (الجهة المستلمة)         (200 / 403 / 404)
- POST   /decision-assignments/{id}/replies                    رد (multipart: body + files)        (201 / 400 / 403 / 404)
- POST   /decision-assignments/{id}/attachments                مرفق مباشر بلا رد (multipart: file) (201 / 400 / 403 / 404)
- PATCH  /decision-assignments/{id}/replies/{rid}              تعديل الرد خلال 10 دقائق          (200 / 400 / 403 / 404)
- DELETE /decision-assignments/{id}/replies/{rid}              حذف الرد خلال 10 دقائق            (200 / 400 / 403 / 404)
- GET    /decision-assignments/{id}/attachments/{aid}/download         تنزيل مرفق                         (200 / 404)
- GET    /decision-assignments/{id}/decision-documents/{did}/download  تنزيل مرفق القرار نفسه             (200 / 404)
- GET    /decision-panel/{decision_id}                         لوحة صفحة القرار (إسناد وتعميم)            (200)
- POST   /decision-shares                                      تعميم قرار                     (201 / 400 / 403 / 404 / 409)
- GET    /decision-shares/mine                                 القرارات المعمّمة لي                       (200)

الحماية (في الخادم): require_module("governance")، ثم مستخدم مسجّل، وكل صلاحية تُفحص
لكل إسناد أو قرار في decision_access.py ومع خدمة القرارات في النواة. لا يُوثق بأي دور أو
معرّف يرسله المتصفح. الإسناد غير المرئي = 404.
"""

import uuid
from typing import Literal

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, Response, UploadFile, status
from pydantic import ValidationError
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.v1.documents import _content_disposition
from app.core.committee_period import CommitteePeriodError
from app.core.dependencies import CurrentUser
from app.core.modules.registry import require_module
from app.db.session import get_db, writes_on_read
from app.modules.governance import decision_services as svc
from app.modules.governance.decision_schemas import (
    GovAssignOption,
    GovAssignResult,
    GovDecisionAssignCreate,
    GovDecisionAssignmentDetailOut,
    GovDecisionAssignmentOut,
    GovDecisionPanel,
    GovDecisionShareCreate,
    GovMeetingDecisionsGroup,
    GovReplyEdit,
    GovShareOut,
    GovShareResult,
    GovStatusUpdate,
)
from app.modules.governance.manifest import MODULE_KEY
from app.modules.governance.services import GovConflictError
from app.services.decision_service import (
    DecisionForbiddenError,
    DecisionInvalidStateError,
    DecisionNotFoundError,
    DecisionValidationError,
)

router = APIRouter(prefix="/governance", tags=["Governance decisions (module)"], dependencies=[require_module(MODULE_KEY)])

_ERRORS = (
    svc.GovDecisionNotFound,
    svc.GovDecisionForbidden,
    ValueError,
    DecisionNotFoundError,
    DecisionForbiddenError,
    DecisionInvalidStateError,
    DecisionValidationError,
    CommitteePeriodError,
)


def _http(exc: Exception) -> HTTPException:
    """تحويل أخطاء الخدمة (والنواة لقرار جديد) إلى HTTP برسالة عربية آمنة."""
    if isinstance(exc, (svc.GovDecisionNotFound, DecisionNotFoundError)):
        return HTTPException(status.HTTP_404_NOT_FOUND, "غير موجود")
    if isinstance(exc, (svc.GovDecisionForbidden, DecisionForbiddenError)):
        return HTTPException(status.HTTP_403_FORBIDDEN, str(exc) or "غير مسموح")
    if isinstance(exc, (GovConflictError, DecisionInvalidStateError)):
        return HTTPException(status.HTTP_409_CONFLICT, str(exc))
    return HTTPException(status.HTTP_400_BAD_REQUEST, str(exc))


async def _read_files(files: list[UploadFile]) -> list[svc.UploadedFile]:
    """قراءة الملفات المرفوعة (الحجم يُفحص في الخدمة)."""
    out: list[svc.UploadedFile] = []
    for f in files or []:
        out.append((f.filename or "ملف", f.content_type or "application/octet-stream", await f.read()))
    return out


def _download(file_name: str, mime_type: str, content: bytes) -> Response:
    return Response(content=content, media_type=mime_type, headers={"Content-Disposition": _content_disposition(file_name)})


# ------------------------------------------------------------ assignments


@router.get("/decision-assignments/options", response_model=list[GovAssignOption])
async def assign_options(current_user: CurrentUser, db: AsyncSession = Depends(get_db)) -> list[GovAssignOption]:
    """اللجان اللي أقدر أسند منها، وجهاتها، وهل أقدر أكتب قرار جديد أو أعمّم. فارغة = ما يظهر الزر."""
    return await svc.assign_options(db, current_user)


@router.get("/decision-assignments/meeting-decisions", response_model=list[GovMeetingDecisionsGroup])
# قائمة القرارات في النواة ممكن تغلق تصويتًا انتهى موعده أثناء القراءة.
@writes_on_read
async def meeting_decisions(
    current_user: CurrentUser,
    committee_id: uuid.UUID | None = Query(default=None),
    db: AsyncSession = Depends(get_db),
) -> list[GovMeetingDecisionsGroup]:
    """خانة "قرارات الاجتماعات" ومنتقي نافذة الإسناد. نفس رؤية قائمة القرارات في النواة."""
    return await svc.meeting_decisions(db, current_user, committee_id=committee_id)


@router.get("/decision-assignments", response_model=list[GovDecisionAssignmentOut])
async def list_assignments(
    current_user: CurrentUser,
    side: Literal["incoming", "outgoing"] | None = Query(default=None),
    db: AsyncSession = Depends(get_db),
) -> list[GovDecisionAssignmentOut]:
    return await svc.list_assignments(db, actor=current_user, side=side)


@router.post("/decision-assignments", response_model=GovAssignResult, status_code=status.HTTP_201_CREATED)
async def create_assignments(
    current_user: CurrentUser,
    payload: str = Form(..., description="GovDecisionAssignCreate بصيغة JSON"),
    files: list[UploadFile] = File(default=[]),
    db: AsyncSession = Depends(get_db),
) -> GovAssignResult:
    """إسناد قرار (موجود أو جديد) لجهة أو أكثر، مع مرفقات اختيارية تظهر في كل الإسنادات."""
    try:
        data = GovDecisionAssignCreate.model_validate_json(payload)
    except ValidationError as exc:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, exc.errors(include_url=False, include_context=False)) from exc
    try:
        return await svc.create_assignments(db, actor=current_user, payload=data, files=await _read_files(files))
    except _ERRORS as exc:
        raise _http(exc) from exc


@router.get("/decision-assignments/{assignment_id}", response_model=GovDecisionAssignmentDetailOut)
async def get_assignment(
    assignment_id: uuid.UUID, current_user: CurrentUser, db: AsyncSession = Depends(get_db)
) -> GovDecisionAssignmentDetailOut:
    try:
        return await svc.get_detail(db, actor=current_user, assignment_id=assignment_id)
    except _ERRORS as exc:
        raise _http(exc) from exc


@router.patch("/decision-assignments/{assignment_id}/status", response_model=GovDecisionAssignmentDetailOut)
async def update_status(
    assignment_id: uuid.UUID, payload: GovStatusUpdate, current_user: CurrentUser, db: AsyncSession = Depends(get_db)
) -> GovDecisionAssignmentDetailOut:
    try:
        return await svc.update_status(db, actor=current_user, assignment_id=assignment_id, status=payload.status)
    except _ERRORS as exc:
        raise _http(exc) from exc


@router.post(
    "/decision-assignments/{assignment_id}/replies",
    response_model=GovDecisionAssignmentDetailOut,
    status_code=status.HTTP_201_CREATED,
)
async def add_reply(
    assignment_id: uuid.UUID,
    current_user: CurrentUser,
    body: str | None = Form(default=None),
    files: list[UploadFile] = File(default=[]),
    db: AsyncSession = Depends(get_db),
) -> GovDecisionAssignmentDetailOut:
    try:
        return await svc.add_reply(
            db, actor=current_user, assignment_id=assignment_id, body=body, files=await _read_files(files)
        )
    except _ERRORS as exc:
        raise _http(exc) from exc


@router.post(
    "/decision-assignments/{assignment_id}/attachments",
    response_model=GovDecisionAssignmentDetailOut,
    status_code=status.HTTP_201_CREATED,
)
async def add_attachment(
    assignment_id: uuid.UUID,
    current_user: CurrentUser,
    file: UploadFile = File(...),
    db: AsyncSession = Depends(get_db),
) -> GovDecisionAssignmentDetailOut:
    content = await file.read()
    try:
        return await svc.add_attachment(
            db,
            actor=current_user,
            assignment_id=assignment_id,
            file_name=file.filename or "ملف",
            mime_type=file.content_type or "application/octet-stream",
            content=content,
        )
    except _ERRORS as exc:
        raise _http(exc) from exc


@router.patch("/decision-assignments/{assignment_id}/replies/{reply_id}", response_model=GovDecisionAssignmentDetailOut)
async def edit_reply(
    assignment_id: uuid.UUID,
    reply_id: uuid.UUID,
    payload: GovReplyEdit,
    current_user: CurrentUser,
    db: AsyncSession = Depends(get_db),
) -> GovDecisionAssignmentDetailOut:
    try:
        return await svc.edit_reply(db, actor=current_user, assignment_id=assignment_id, reply_id=reply_id, body=payload.body)
    except _ERRORS as exc:
        raise _http(exc) from exc


@router.delete("/decision-assignments/{assignment_id}/replies/{reply_id}", response_model=GovDecisionAssignmentDetailOut)
async def delete_reply(
    assignment_id: uuid.UUID, reply_id: uuid.UUID, current_user: CurrentUser, db: AsyncSession = Depends(get_db)
) -> GovDecisionAssignmentDetailOut:
    try:
        return await svc.delete_reply(db, actor=current_user, assignment_id=assignment_id, reply_id=reply_id)
    except _ERRORS as exc:
        raise _http(exc) from exc


@router.get("/decision-assignments/{assignment_id}/attachments/{attachment_id}/download")
async def download_attachment(
    assignment_id: uuid.UUID, attachment_id: uuid.UUID, current_user: CurrentUser, db: AsyncSession = Depends(get_db)
) -> Response:
    try:
        attachment, content = await svc.download_attachment(
            db, actor=current_user, assignment_id=assignment_id, attachment_id=attachment_id
        )
    except _ERRORS as exc:
        raise _http(exc) from exc
    return _download(attachment.file_name, attachment.mime_type, content)


@router.get("/decision-assignments/{assignment_id}/decision-documents/{document_id}/download")
async def download_decision_document(
    assignment_id: uuid.UUID, document_id: uuid.UUID, current_user: CurrentUser, db: AsyncSession = Depends(get_db)
) -> Response:
    try:
        document, content = await svc.download_decision_document(
            db, actor=current_user, assignment_id=assignment_id, document_id=document_id
        )
    except _ERRORS as exc:
        raise _http(exc) from exc
    return _download(document.file_name, document.mime_type, content)


# ------------------------------------------------------------ decision page + shares


@router.get("/decision-panel/{decision_id}", response_model=GovDecisionPanel)
async def decision_panel(decision_id: uuid.UUID, current_user: CurrentUser, db: AsyncSession = Depends(get_db)) -> GovDecisionPanel:
    """فارغة لمن ما يملك الإسناد ولا التعميم — فما يظهر شيء في صفحة القرار."""
    return await svc.decision_panel(db, actor=current_user, decision_id=decision_id)


@router.post("/decision-shares", response_model=GovShareResult, status_code=status.HTTP_201_CREATED)
async def share_decision(
    payload: GovDecisionShareCreate, current_user: CurrentUser, db: AsyncSession = Depends(get_db)
) -> GovShareResult:
    try:
        return await svc.share_decision(db, actor=current_user, payload=payload)
    except (*_ERRORS, GovConflictError) as exc:
        raise _http(exc) from exc


@router.get("/decision-shares/mine", response_model=list[GovShareOut])
async def my_shares(current_user: CurrentUser, db: AsyncSession = Depends(get_db)) -> list[GovShareOut]:
    return await svc.list_my_shares(db, actor=current_user)
