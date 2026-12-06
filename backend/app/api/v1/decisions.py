"""
الهدف:
راوتات REST لوحدة "إدارة القرارات" — القرارات المستقلة فقط. راجعي رأس
app/services/decision_service.py للتفويض والاجتهادات الموثّقة.
"""

import uuid

from fastapi import APIRouter, Depends, File, HTTPException, Query, Response, UploadFile, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.v1.documents import _content_disposition
from app.core.background import run_detached
from app.core.committee_period import CommitteePeriodError
from app.core.dependencies import CurrentUser
from app.core.socketio_server import sio
from app.db.session import get_db, writes_on_read
from app.schemas.committee import CommitteeMemberUserOut
from app.schemas.decision import (
    DecisionAttachmentOut,
    DecisionCreate,
    DecisionOpenVoting,
    DecisionOut,
    DecisionUpdate,
    DecisionVoteCast,
)
from app.services import decision_service, notification_service
from app.services.decision_service import (
    DecisionForbiddenError,
    DecisionInvalidStateError,
    DecisionNotFoundError,
    DecisionValidationError,
)

router = APIRouter(prefix="/decisions", tags=["decisions"])

_SERVICE_ERRORS = (
    DecisionNotFoundError,
    DecisionForbiddenError,
    DecisionInvalidStateError,
    DecisionValidationError,
    # إصلاح 2026-09-14 — راجعي نفس التعليق الكامل بـmeetings.py: كانت
    # مفقودة هنا كمان، فأي تاريخ قرار خارج فترة عمل اللجنة يسبّب 500.
    CommitteePeriodError,
)


async def _broadcast_decision_event(event: str, decision) -> None:
    """بث حدث قرار لغرفة اجتماعه (لو مربوط باجتماع) — الواجهة تعيد جلب القرارات."""
    if decision.meeting_id is None:
        return
    await sio.emit(
        event,
        {"meeting_id": str(decision.meeting_id), "decision_id": str(decision.decision_id)},
        room=f"meeting:{decision.meeting_id}",
    )


def _handle_errors(exc: Exception) -> Exception:
    if isinstance(exc, DecisionNotFoundError):
        return HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc))
    if isinstance(exc, DecisionForbiddenError):
        return HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(exc))
    if isinstance(exc, DecisionInvalidStateError):
        return HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc))
    if isinstance(exc, (DecisionValidationError, ValueError)):
        return HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))
    raise exc


@router.post("", response_model=DecisionOut, status_code=status.HTTP_201_CREATED)
async def create_decision(
    payload: DecisionCreate,
    current_user: CurrentUser,
    db: AsyncSession = Depends(get_db),
) -> DecisionOut:
    try:
        decision = await decision_service.create_decision(
            db,
            actor=current_user,
            committee_id=payload.committee_id,
            title=payload.title,
            classification=payload.classification,
            start_date=payload.start_date,
            end_date=payload.end_date,
            meeting_id=payload.meeting_id,
        )
    except _SERVICE_ERRORS as exc:
        raise _handle_errors(exc) from exc
    run_detached(
        notification_service.notify_decision_created(decision, actor_user_id=current_user.user_id)
    )
    decision_out = DecisionOut.model_validate(decision)
    # إصلاح 2026-09-14 (بلاغ لاما — قرار ينشئه رئيس اللجنة داخل غرفة
    # الاجتماع لا يظهر للأعضاء الآخرين الحاضرين إلا بعد تحديث الصفحة):
    # لوحة القرارات داخل غرفة الاجتماع (DecisionsPanel) تعتمد كليًا على
    # React Query بلا أي بث لحظي — كل مستخدم بمتصفحه الخاص بذاكرة تخزين
    # منفصلة تمامًا، فنجاح الإنشاء بمتصفح الرئيس لا يصل لأحد غيره إطلاقًا
    # (خلاف الدردشة/الحضور اللي تمر أصلًا عبر Socket.IO). بث بسيط هنا —
    # بلا أي كتابة قاعدة بيانات إضافية، نفس نمط "minutes.updated" بـ
    # socketio_server.py — يكفي الفرونت-إند لإعادة جلب قائمة القرارات
    # فقط لمن بنفس غرفة الاجتماع، ولو كان القرار مستقلًا (بلا meeting_id)
    # فلا بث أصلًا (لا غرفة اجتماع يخصّه).
    if decision.meeting_id is not None:
        await sio.emit(
            "decision.created",
            {"meeting_id": str(decision.meeting_id), "decision_id": str(decision.decision_id)},
            room=f"meeting:{decision.meeting_id}",
        )
    return decision_out


@router.get("", response_model=list[DecisionOut])
# يكتب أثناء القراءة (راجعي writes_on_read بـapp/db/session.py)
@writes_on_read
async def list_decisions(
    current_user: CurrentUser,
    db: AsyncSession = Depends(get_db),
    meeting_id: uuid.UUID | None = Query(
        default=None,
        description="فلترة لقرارات اجتماع واحد فقط — تستخدمها لوحة \"القرارات\" داخل غرفة الاجتماع.",
    ),
) -> list[DecisionOut]:
    decisions = await decision_service.list_decisions(db, actor=current_user, meeting_id=meeting_id)
    return [DecisionOut.model_validate(d) for d in decisions]


@router.get("/{decision_id}", response_model=DecisionOut)
# يكتب أثناء القراءة (راجعي writes_on_read بـapp/db/session.py)
@writes_on_read
async def get_decision(
    decision_id: uuid.UUID,
    current_user: CurrentUser,
    db: AsyncSession = Depends(get_db),
) -> DecisionOut:
    try:
        decision, just_rejected = await decision_service.get_decision(
            db, decision_id, actor=current_user
        )
    except _SERVICE_ERRORS as exc:
        raise _handle_errors(exc) from exc
    if just_rejected:
        run_detached(notification_service.notify_decision_rejected(decision))
    # تحديث عدّاد الأصوات/النتيجة لحظيًا بالغرفة (بدون هوية المصوّت — الباك-إند
    # يحجب تفاصيل الأصوات حسب الصلاحية عند الجلب).
    await _broadcast_decision_event("decision.voted", decision)
    return DecisionOut.model_validate(decision)


@router.patch("/{decision_id}", response_model=DecisionOut)
async def update_decision(
    decision_id: uuid.UUID,
    payload: DecisionUpdate,
    current_user: CurrentUser,
    db: AsyncSession = Depends(get_db),
) -> DecisionOut:
    try:
        decision = await decision_service.update_decision(
            db,
            actor=current_user,
            decision_id=decision_id,
            title=payload.title,
            classification=payload.classification,
            start_date=payload.start_date,
            end_date=payload.end_date,
            # null مُرسل صراحةً = مسح التاريخ (يُقبل فقط إذا كان اختياريًا — 0054).
            clear_start_date="start_date" in payload.model_fields_set and payload.start_date is None,
            clear_end_date="end_date" in payload.model_fields_set and payload.end_date is None,
        )
    except _SERVICE_ERRORS as exc:
        raise _handle_errors(exc) from exc
    return DecisionOut.model_validate(decision)


@router.delete("/{decision_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_decision(
    decision_id: uuid.UUID, current_user: CurrentUser, db: AsyncSession = Depends(get_db)
) -> None:
    try:
        await decision_service.delete_decision(db, actor=current_user, decision_id=decision_id)
    except _SERVICE_ERRORS as exc:
        raise _handle_errors(exc) from exc


@router.post("/{decision_id}/open-voting", response_model=DecisionOut)
async def open_voting(
    decision_id: uuid.UUID,
    payload: DecisionOpenVoting,
    current_user: CurrentUser,
    db: AsyncSession = Depends(get_db),
) -> DecisionOut:
    """
    الخيارات ثابتة (موافق / غير موافق / ممتنع، تحديث 2026-11-03) — راجعي
    docstring decision_service.open_voting.
    """
    try:
        decision = await decision_service.open_voting(
            db,
            actor=current_user,
            decision_id=decision_id,
            voting_deadline=payload.voting_deadline,
        )
    except _SERVICE_ERRORS as exc:
        raise _handle_errors(exc) from exc
    run_detached(
        notification_service.notify_decision_voting_opened(
            decision, actor_user_id=current_user.user_id
        )
    )
    # تحديث لاما 2026-11-03: نافذة التصويت تطلع للحاضرين بغرفة الاجتماع فورًا.
    await _broadcast_decision_event("decision.voting_opened", decision)
    return DecisionOut.model_validate(decision)


@router.post("/{decision_id}/vote", response_model=DecisionOut)
async def cast_vote(
    decision_id: uuid.UUID,
    payload: DecisionVoteCast,
    current_user: CurrentUser,
    db: AsyncSession = Depends(get_db),
) -> DecisionOut:
    try:
        decision, just_rejected = await decision_service.cast_vote(
            db,
            actor=current_user,
            decision_id=decision_id,
            option_id=payload.option_id,
            reason=payload.reason,
        )
    except _SERVICE_ERRORS as exc:
        raise _handle_errors(exc) from exc
    if just_rejected:
        run_detached(notification_service.notify_decision_rejected(decision))
    # تحديث عدّاد الأصوات/النتيجة لحظيًا بالغرفة (بدون هوية المصوّت — الباك-إند
    # يحجب تفاصيل الأصوات حسب الصلاحية عند الجلب).
    await _broadcast_decision_event("decision.voted", decision)
    return DecisionOut.model_validate(decision)


@router.post("/{decision_id}/approve", response_model=DecisionOut)
async def approve_decision(
    decision_id: uuid.UUID,
    current_user: CurrentUser,
    db: AsyncSession = Depends(get_db),
) -> DecisionOut:
    try:
        decision = await decision_service.approve_decision(
            db, actor=current_user, decision_id=decision_id
        )
    except _SERVICE_ERRORS as exc:
        raise _handle_errors(exc) from exc
    run_detached(
        notification_service.notify_decision_approved(decision, actor_user_id=current_user.user_id)
    )
    return DecisionOut.model_validate(decision)


def _attachment_out(document, linked_at) -> DecisionAttachmentOut:
    return DecisionAttachmentOut(
        document_id=document.document_id,
        title=document.title,
        file_name=document.file_name,
        mime_type=document.mime_type,
        file_size_bytes=document.file_size_bytes,
        uploaded_by=CommitteeMemberUserOut.model_validate(document.uploader),
        linked_at=linked_at,
    )


@router.post(
    "/{decision_id}/attachments",
    response_model=DecisionAttachmentOut,
    status_code=status.HTTP_201_CREATED,
)
async def upload_decision_attachment(
    decision_id: uuid.UUID,
    current_user: CurrentUser,
    file: UploadFile = File(...),
    db: AsyncSession = Depends(get_db),
) -> DecisionAttachmentOut:
    """
    مرفق اختياري بالقرار (طلب صاحبة المشروع 2026-11-01) — رئيسة اللجنة
    عادةً، فور إنشاء القرار من الفرونت-إند (استدعاء منفصل، نفس نمط مرفقات
    الاجتماعات). multipart/form-data لأن الملف يمر عبر الـBackend إلى
    Supabase Storage.
    """
    content = await file.read()
    try:
        document, linked_at = await decision_service.add_attachment(
            db,
            actor=current_user,
            decision_id=decision_id,
            title=file.filename or "بدون عنوان",
            file_name=file.filename or "unnamed",
            mime_type=file.content_type or "application/octet-stream",
            content=content,
        )
    except _SERVICE_ERRORS as exc:
        raise _handle_errors(exc) from exc
    return _attachment_out(document, linked_at)


@router.get("/{decision_id}/attachments", response_model=list[DecisionAttachmentOut])
async def list_decision_attachments(
    decision_id: uuid.UUID,
    current_user: CurrentUser,
    db: AsyncSession = Depends(get_db),
) -> list[DecisionAttachmentOut]:
    try:
        rows = await decision_service.list_attachments(db, actor=current_user, decision_id=decision_id)
    except _SERVICE_ERRORS as exc:
        raise _handle_errors(exc) from exc
    return [_attachment_out(document, linked_at) for document, linked_at in rows]


@router.get("/{decision_id}/attachments/{document_id}/download")
async def download_decision_attachment(
    decision_id: uuid.UUID,
    document_id: uuid.UUID,
    current_user: CurrentUser,
    db: AsyncSession = Depends(get_db),
):
    try:
        document, content = await decision_service.get_attachment_download(
            db, actor=current_user, decision_id=decision_id, document_id=document_id
        )
    except _SERVICE_ERRORS as exc:
        raise _handle_errors(exc) from exc
    return Response(
        content=content,
        media_type=document.mime_type,
        # الاسم عربي غالبًا — _content_disposition (RFC 5987) من documents.py
        # (إصلاح 2026-11-02: نفس خلل الأحرف العربية بـContent-Disposition
        # المُصلَح سابقًا لمرفقات الاجتماعات، لكنه فات هذا المسار).
        headers={"Content-Disposition": _content_disposition(document.file_name)},
    )
