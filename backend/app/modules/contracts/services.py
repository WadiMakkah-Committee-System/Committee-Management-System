"""
الهدف:
منطق دورة العقد: مسودة ← قيد المراجعة ← (معاد ← قيد المراجعة...) أو معتمد.

قواعد العمل:
1) العقد غير المرئي للمستخدم يُعامل كغير موجود (404)، فلا يُكشف وجوده.
2) كل كتابة تقفل صف العقد وتقارن رقم الإصدار: نسخة قديمة = 409، ولا تُحفظ.
3) الحفظ والرفع: لمن يملك contracts.create على العقد، وهو مسودة أو معاد.
4) التعليق وتعديل نص البند والإعادة والاعتماد: لمن يملك contracts.review على العقد،
   وهو قيد المراجعة. ويجوز أن يراجع المستخدم عقدًا أنشأه (قرار صاحب المشروع 2026-12-21).
5) الإعادة تحتاج سببًا أو ملاحظة مفتوحة من نفس الجولة. والاعتماد مع ملاحظات ذكية
   عالية الأولوية لم تُعالج يحتاج إقرارًا.
6) تعديل المراجع على البند لا يغيّره حفظ الموظف ولا يحذف بنده.
7) كل عملية تُسجَّل في سجل العقد، والمهمة منها في سجل التدقيق العام أيضًا.

الأخطاء: ContractError وفيه رمز HTTP ورسالة عربية آمنة.
"""

import re
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import Select, delete, exists, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.modules.contracts.access import ContractAccess
from app.modules.contracts.models import (
    CtrClause,
    CtrComment,
    CtrCommentReply,
    CtrContract,
    CtrDecision,
    CtrEvent,
    CtrTemplate,
    CtrVersion,
    reference_seq,
)
from app.modules.contracts.schemas import ClauseIn, CommentCreate, ContractIn, ReviewerEditIn
from app.modules.contracts.serializers import clause_out, record_out
from app.services import audit_service

#: الواجهة تحفظ تلقائيًا، فيُكتب "حفظ تعديلات" في السجل مرة كل هذه المدة لكل شخص.
_SAVE_LOG_INTERVAL = timedelta(minutes=5)

_EDITABLE = ("draft", "returned")


class ContractError(Exception):
    """خطأ عمل برمز HTTP ورسالة تُعرض للمستخدم."""

    def __init__(self, status_code: int, message: str) -> None:
        super().__init__(message)
        self.status_code = status_code


def _not_found() -> ContractError:
    return ContractError(404, "العقد غير موجود أو ليس ضمن صلاحياتك")


def _forbidden() -> ContractError:
    return ContractError(403, "ليست لديك صلاحية للقيام بهذا الإجراء على العقد")


def _conflict() -> ContractError:
    return ContractError(409, "حُدّث العقد من جلسة أخرى. أعد تحميل النسخة الحالية قبل التعديل.")


# ---------------------------------------------------------------------
# القراءة
# ---------------------------------------------------------------------


def _full() -> Select[tuple[CtrContract]]:
    """العقد مع كل ما يتبعه (استعلام واحد لكل جدول مهما كان عدد العقود)."""
    return (
        select(CtrContract)
        .options(
            selectinload(CtrContract.clauses),
            selectinload(CtrContract.comments).selectinload(CtrComment.replies),
            selectinload(CtrContract.decisions),
            selectinload(CtrContract.versions),
            selectinload(CtrContract.events),
        )
        .execution_options(populate_existing=True)
    )


async def list_contracts(db: AsyncSession, access: ContractAccess) -> list[dict[str, Any]]:
    rows = await db.scalars(_full().where(access.visible()).order_by(CtrContract.updated_at.desc()))
    return [record_out(c, access) for c in rows]


async def get_contract(db: AsyncSession, access: ContractAccess, contract_id: uuid.UUID) -> dict[str, Any]:
    contract = await db.scalar(_full().where(CtrContract.contract_id == contract_id))
    if contract is None or not access.can_view(contract):
        raise _not_found()
    return record_out(contract, access)


async def _lock(
    db: AsyncSession,
    access: ContractAccess,
    contract_id: uuid.UUID,
    version: int,
    *,
    as_reviewer: bool,
    statuses: tuple[str, ...],
) -> CtrContract:
    """يقفل صف العقد، ثم يفحص بالترتيب: الرؤية، الصلاحية، رقم الإصدار، الحالة."""
    contract = await db.scalar(
        _full().where(CtrContract.contract_id == contract_id).with_for_update(of=CtrContract)
    )
    if contract is None or not access.can_view(contract):
        raise _not_found()
    allowed = access.can_review(contract) if as_reviewer else access.can_edit(contract)
    if not allowed:
        raise _forbidden()
    if contract.version != version:
        raise _conflict()
    if contract.status not in statuses:
        raise ContractError(409, "لا يمكن تنفيذ هذا الإجراء على العقد في حالته الحالية")
    return contract


# ---------------------------------------------------------------------
# أدوات الكتابة
# ---------------------------------------------------------------------


async def _finish(
    db: AsyncSession,
    access: ContractAccess,
    contract: CtrContract,
    *,
    now: datetime,
    event: tuple[str, str] | None,
    audit: str | None = None,
) -> dict[str, Any]:
    """يرفع رقم الإصدار ويسجل العملية ويحفظ، ثم يرجع العقد كما هو في القاعدة."""
    contract_id = contract.contract_id
    contract.version += 1
    contract.updated_at = now
    if event is not None:
        _log(db, access, contract_id, now, *event)
    if audit is not None:
        await _audit(db, access, contract, audit)
    await _commit(db)
    return await get_contract(db, access, contract_id)


def _log(
    db: AsyncSession, access: ContractAccess, contract_id: uuid.UUID, now: datetime, kind: str, message: str
) -> None:
    db.add(
        CtrEvent(contract_id=contract_id, event_type=kind, message=message, actor_id=access.user_id, created_at=now)
    )


async def _audit(db: AsyncSession, access: ContractAccess, contract: CtrContract, action: str) -> None:
    await audit_service.log_action(
        db,
        actor_user_id=access.user_id,
        action_type=action,
        target_type="contract",
        target_id=contract.contract_id,
        metadata={"reference": contract.reference, "round": contract.submission_round},
    )


async def _commit(db: AsyncSession) -> None:
    """قيود القاعدة خط دفاع أخير: مخالفتها بعد الفحوص أعلاه تعني كتابة متزامنة."""
    try:
        await db.commit()
    except IntegrityError as exc:
        await db.rollback()
        raise _conflict() from exc


def _title(data: dict[str, Any]) -> str:
    """العنوان من بيانات النموذج، مقصوصًا على طول العمود (الأصل كاملًا في data)."""
    title = data.get("title")
    return title.strip()[:500] if isinstance(title, str) else ""


def _apply_clauses(contract: CtrContract, incoming: list[ClauseIn]) -> None:
    """يطابق بنود العقد مع المرسل، ولا يلمس أعمدة تعديل المراجع."""
    stored = {c.clause_key: c for c in contract.clauses}
    keep = {c.id for c in incoming}
    for key, clause in stored.items():
        if key in keep:
            continue
        if clause.reviewer_body is not None:
            raise ContractError(409, "لا يمكن حذف بند عدّله المراجع القانوني")
        contract.clauses.remove(clause)
    for item in incoming:
        clause = stored.get(item.id)
        if clause is None:
            clause = CtrClause(clause_key=item.id)
            contract.clauses.append(clause)
        clause.definition_key = item.definitionId
        clause.title = item.title
        clause.kind = item.kind
        clause.body = item.text
        clause.original_body = item.originalText
        clause.selected_alternative_id = item.selectedAlternativeId
        clause.position = item.order
        clause.after_clause_key = item.afterClauseId
        clause.updated_at = item.updatedAt


def _snapshot(contract: CtrContract, reason: str, now: datetime) -> CtrVersion:
    return CtrVersion(
        contract_id=contract.contract_id,
        round=contract.submission_round,
        reason=reason,
        data=contract.data,
        clauses=[clause_out(c) for c in contract.clauses],
        created_at=now,
    )


# ---------------------------------------------------------------------
# معدّ العقد (contracts.create)
# ---------------------------------------------------------------------


async def save_contract(
    db: AsyncSession, access: ContractAccess, contract_id: uuid.UUID, payload: ContractIn, version: int
) -> dict[str, Any]:
    """version = 0 ينشئ مسودة. غير ذلك يحفظ البيانات والبنود ونتائج المراجعة الذكية لعقد قائم."""
    if version == 0:
        return await _create(db, access, contract_id, payload)

    contract = await _lock(db, access, contract_id, version, as_reviewer=False, statuses=_EDITABLE)
    now = datetime.now(UTC)
    _apply_clauses(contract, payload.clauses)
    contract.data = payload.data
    contract.findings = payload.findings
    contract.review_runs = payload.reviews
    title = _title(payload.data)
    # العقد المعاد يبقى له عنوان في العمود أثناء تفريغ الخانة؛ الرفع يفحص الخانة نفسها.
    if title or contract.status == "draft":
        contract.title = title

    logged = await db.scalar(
        select(
            exists().where(
                CtrEvent.contract_id == contract_id,
                CtrEvent.actor_id == access.user_id,
                CtrEvent.event_type == "data_updated",
                CtrEvent.created_at > now - _SAVE_LOG_INTERVAL,
            )
        )
    )
    event = None if logged else ("data_updated", "حفظ تعديلات العقد")
    return await _finish(db, access, contract, now=now, event=event)


async def _require_offered_template(db: AsyncSession, payload: ContractIn) -> None:
    """قالب أضافه المراجع من المنصة (custom-): لا يُنشأ منه عقد إلا وإصداره معتمد وغير موقوف."""
    template = payload.template
    if not template.templateId.startswith("custom-"):
        return
    version = int(template.version[1:]) if re.fullmatch(r"v[1-9]\d{0,8}", template.version) else None
    offered = version is not None and template.categoryId == "company" and await db.scalar(
        select(
            exists().where(
                CtrTemplate.template_key == template.templateId,
                CtrTemplate.version == version,
                CtrTemplate.status == "published",
            )
        )
    )
    if not offered:
        raise ContractError(400, "هذا القالب غير متاح لإنشاء عقود جديدة")


async def _create(
    db: AsyncSession, access: ContractAccess, contract_id: uuid.UUID, payload: ContractIn
) -> dict[str, Any]:
    if not access.create.granted:
        raise _forbidden()
    if await db.scalar(select(exists().where(CtrContract.contract_id == contract_id))):
        raise _conflict()
    await _require_offered_template(db, payload)
    now = datetime.now(UTC)
    prefix = "LSE" if payload.template.categoryId == "lease" else "SUP"
    number = await db.scalar(select(reference_seq.next_value()))
    contract = CtrContract(
        contract_id=contract_id,
        reference=f"{prefix}-{now.year}-{number:05d}",
        template_id=payload.template.templateId,
        template_version=payload.template.version,
        category=payload.template.categoryId,
        title=_title(payload.data),
        status="draft",
        submission_round=0,
        version=1,
        owner_id=access.user_id,
        department_id=access.home_department_id,
        data=payload.data,
        findings=payload.findings,
        review_runs=payload.reviews,
        created_at=now,
        updated_at=now,
        clauses=[],
    )
    _apply_clauses(contract, payload.clauses)
    db.add(contract)
    try:
        await db.flush()
    except IntegrityError as exc:
        await db.rollback()
        raise _conflict() from exc
    _log(db, access, contract_id, now, "created", "إنشاء عقد جديد")
    await _audit(db, access, contract, "create")
    await _commit(db)
    return await get_contract(db, access, contract_id)


async def delete_contract(db: AsyncSession, access: ContractAccess, contract_id: uuid.UUID, version: int) -> None:
    """المسودة فقط؛ ما رُفع للمراجعة لا يُحذف."""
    contract = await _lock(db, access, contract_id, version, as_reviewer=False, statuses=("draft",))
    await _audit(db, access, contract, "delete")
    await db.execute(
        delete(CtrContract)
        .where(CtrContract.contract_id == contract_id)
        .execution_options(synchronize_session=False)
    )
    await _commit(db)


async def submit_contract(
    db: AsyncSession, access: ContractAccess, contract_id: uuid.UUID, version: int
) -> dict[str, Any]:
    contract = await _lock(db, access, contract_id, version, as_reviewer=False, statuses=_EDITABLE)
    if not _title(contract.data):
        raise ContractError(400, "عنوان العقد مطلوب قبل رفعه للمراجعة")
    now = datetime.now(UTC)
    contract.status = "under_review"
    contract.submission_round += 1
    contract.submitted_at = now
    db.add(_snapshot(contract, "submitted", now))
    kind = "resubmitted" if contract.submission_round > 1 else "submitted"
    message = f"رفع العقد للمراجعة القانونية — الجولة {contract.submission_round}"
    return await _finish(db, access, contract, now=now, event=(kind, message), audit="submit")


async def _lock_comment(
    db: AsyncSession, access: ContractAccess, contract_id: uuid.UUID, comment_id: uuid.UUID, version: int
) -> tuple[CtrContract, CtrComment]:
    contract = await _lock(
        db, access, contract_id, version, as_reviewer=False, statuses=("returned", "under_review")
    )
    comment = next((c for c in contract.comments if c.comment_id == comment_id), None)
    if comment is None:
        raise ContractError(404, "الملاحظة غير موجودة")
    return contract, comment


async def add_reply(
    db: AsyncSession, access: ContractAccess, contract_id: uuid.UUID, comment_id: uuid.UUID, version: int, text: str
) -> dict[str, Any]:
    contract, comment = await _lock_comment(db, access, contract_id, comment_id, version)
    now = datetime.now(UTC)
    db.add(CtrCommentReply(comment_id=comment.comment_id, body=text, author_id=access.user_id, created_at=now))
    return await _finish(db, access, contract, now=now, event=("employee_reply", "رد الموظف على ملاحظة المراجع"))


async def set_comment_status(
    db: AsyncSession,
    access: ContractAccess,
    contract_id: uuid.UUID,
    comment_id: uuid.UUID,
    version: int,
    addressed: bool,
) -> dict[str, Any]:
    contract, comment = await _lock_comment(db, access, contract_id, comment_id, version)
    now = datetime.now(UTC)
    comment.status = "addressed" if addressed else "open"
    comment.addressed_at = now if addressed else None
    return await _finish(db, access, contract, now=now, event=("comment_addressed", "تحديث معالجة ملاحظة المراجع"))


# ---------------------------------------------------------------------
# المراجع (contracts.review)
# ---------------------------------------------------------------------


async def _lock_for_review(
    db: AsyncSession, access: ContractAccess, contract_id: uuid.UUID, version: int
) -> CtrContract:
    return await _lock(db, access, contract_id, version, as_reviewer=True, statuses=("under_review",))


async def add_comment(
    db: AsyncSession, access: ContractAccess, contract_id: uuid.UUID, payload: CommentCreate
) -> dict[str, Any]:
    contract = await _lock_for_review(db, access, contract_id, payload.version)
    if payload.clauseId is not None and all(c.clause_key != payload.clauseId for c in contract.clauses):
        raise ContractError(400, "البند غير موجود في العقد")
    now = datetime.now(UTC)
    db.add(
        CtrComment(
            contract_id=contract_id,
            scope=payload.scope,
            clause_key=payload.clauseId,
            round=contract.submission_round,
            body=payload.text,
            author_id=access.user_id,
            created_at=now,
            status="open",
        )
    )
    return await _finish(
        db, access, contract, now=now, event=("reviewer_comment", "إضافة ملاحظة من المراجع القانوني")
    )


async def set_reviewer_edit(
    db: AsyncSession, access: ContractAccess, contract_id: uuid.UUID, clause_key: str, payload: ReviewerEditIn
) -> dict[str, Any]:
    """نص المراجع يحل محل نص البند؛ و text = null يتراجع عنه ويعيد نص البند كما كان."""
    contract = await _lock_for_review(db, access, contract_id, payload.version)
    clause = next((c for c in contract.clauses if c.clause_key == clause_key), None)
    if clause is None:
        raise ContractError(400, "البند غير موجود في العقد")
    now = datetime.now(UTC)
    title = clause.title.strip()[:200]
    if payload.text is None:
        if clause.reviewer_body is None:
            raise ContractError(400, "لا يوجد تعديل للمراجع على هذا البند")
        clause.reviewer_body = None
        clause.reviewer_previous_body = None
        clause.reviewer_edited_at = None
        clause.reviewer_round = None
        clause.reviewer_id = None
        message = f"تراجع المراجع القانوني عن تعديله على بند «{title}»"
    else:
        # السابق يبقى نص البند قبل أول تعديل، مهما تكررت التعديلات.
        if clause.reviewer_body is None:
            clause.reviewer_previous_body = payload.previous
        clause.reviewer_body = payload.text
        clause.reviewer_edited_at = now
        clause.reviewer_round = contract.submission_round
        clause.reviewer_id = access.user_id
        message = f"تعديل المراجع القانوني على بند «{title}»"
    return await _finish(db, access, contract, now=now, event=("reviewer_edit", message))


def _decide(
    db: AsyncSession,
    access: ContractAccess,
    contract: CtrContract,
    kind: str,
    now: datetime,
    *,
    reason: str = "",
    high: int = 0,
) -> None:
    contract.status = kind
    db.add(
        CtrDecision(
            contract_id=contract.contract_id,
            kind=kind,
            round=contract.submission_round,
            reason=reason,
            acknowledged_high_findings=high,
            author_id=access.user_id,
            created_at=now,
        )
    )


async def return_contract(
    db: AsyncSession, access: ContractAccess, contract_id: uuid.UUID, version: int, reason: str
) -> dict[str, Any]:
    contract = await _lock_for_review(db, access, contract_id, version)
    has_open_comment = any(c.status == "open" and c.round == contract.submission_round for c in contract.comments)
    if not reason and not has_open_comment:
        raise ContractError(400, "اكتب سبب الإعادة أو أضف ملاحظة على العقد")
    now = datetime.now(UTC)
    _decide(db, access, contract, "returned", now, reason=reason)
    message = f"إعادة العقد للتعديل: {reason}" if reason else "إعادة العقد للتعديل"
    return await _finish(db, access, contract, now=now, event=("decision_returned", message), audit="returned")


async def approve_contract(
    db: AsyncSession, access: ContractAccess, contract_id: uuid.UUID, version: int, acknowledged: bool
) -> dict[str, Any]:
    contract = await _lock_for_review(db, access, contract_id, version)
    high = sum(1 for f in contract.findings if f.get("priority") == "high" and f.get("status") in ("open", "stale"))
    if high and not acknowledged:
        raise ContractError(400, "يلزم الإقرار بالملاحظات عالية الأولوية قبل الاعتماد")
    now = datetime.now(UTC)
    _decide(db, access, contract, "approved", now, high=high)
    db.add(_snapshot(contract, "approved", now))
    return await _finish(
        db, access, contract, now=now, event=("decision_approved", "قرار المراجع: اعتماد العقد"), audit="approve"
    )
