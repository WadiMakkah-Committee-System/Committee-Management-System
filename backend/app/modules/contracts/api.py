"""
الهدف:
واجهات وحدة العقود (كلها تحت /api/v1/contracts).

المسارات:
- GET    /contracts                                   العقود المرئية لي كاملة
- GET    /contracts/{id}                              عقد واحد
- PUT    /contracts/{id}                              إنشاء مسودة (version=0) أو حفظ تعديل
- DELETE /contracts/{id}?version=                     حذف مسودة
- POST   /contracts/{id}/submit                       رفع للمراجعة
- POST   /contracts/{id}/return                       إعادة للتعديل
- POST   /contracts/{id}/approve                      اعتماد
- POST   /contracts/{id}/comments                     ملاحظة من المراجع
- PUT    /contracts/{id}/clauses/{key}/reviewer-edit  تعديل المراجع لنص بند أو التراجع عنه
- POST   /contracts/{id}/comments/{cid}/replies       رد معدّ العقد
- PATCH  /contracts/{id}/comments/{cid}               تعليم الملاحظة كمعالجة أو إعادة فتحها

كل عملية كتابة (غير الحذف) ترجع سجل العقد كاملًا بعد الحفظ.
الأخطاء: 400 طلب غير مقبول، 403 لا صلاحية، 404 غير موجود أو غير مرئي،
409 نسخة قديمة أو حالة لا تسمح، 422 شكل الطلب غير صحيح.

الحماية (في الخادم):
1) require_module("contracts") — 404 إذا كانت الوحدة معطلة.
2) contracts.access على كل المسارات.
3) الصلاحية ونطاقها لكل عقد في access.py.
"""

import uuid
from collections.abc import Awaitable
from typing import Annotated, Any, TypeVar

from fastapi import APIRouter, Depends, HTTPException, Path, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.dependencies import require_permission
from app.core.modules.registry import require_module
from app.db.session import get_db
from app.models.user import User
from app.modules.contracts import services as svc
from app.modules.contracts.access import ACCESS, ContractAccess, access_for
from app.modules.contracts.manifest import MODULE_KEY
from app.modules.contracts.schemas import (
    ApproveDecision,
    CommentCreate,
    CommentStatusUpdate,
    ContractSave,
    ReplyCreate,
    ReturnDecision,
    ReviewerEditIn,
    VersionOnly,
)

router = APIRouter(prefix="/contracts", tags=["Contracts (module)"], dependencies=[require_module(MODULE_KEY)])


async def _access(user: Annotated[User, Depends(require_permission(ACCESS))]) -> ContractAccess:
    return access_for(user)


Access = Annotated[ContractAccess, Depends(_access)]
Db = Annotated[AsyncSession, Depends(get_db)]
Record = dict[str, Any]
T = TypeVar("T")


async def _run(operation: Awaitable[T]) -> T:
    """تحويل خطأ الخدمة إلى HTTP برسالته العربية."""
    try:
        return await operation
    except svc.ContractError as exc:
        raise HTTPException(exc.status_code, str(exc)) from exc


@router.get("")
async def list_contracts(access: Access, db: Db) -> list[Record]:
    return await svc.list_contracts(db, access)


@router.get("/{contract_id}")
async def get_contract(contract_id: uuid.UUID, access: Access, db: Db) -> Record:
    return await _run(svc.get_contract(db, access, contract_id))


@router.put("/{contract_id}")
async def save_contract(contract_id: uuid.UUID, payload: ContractSave, access: Access, db: Db) -> Record:
    return await _run(svc.save_contract(db, access, contract_id, payload.contract, payload.version))


@router.delete("/{contract_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_contract(
    contract_id: uuid.UUID, version: Annotated[int, Query(ge=1)], access: Access, db: Db
) -> None:
    await _run(svc.delete_contract(db, access, contract_id, version))


@router.post("/{contract_id}/submit")
async def submit_contract(contract_id: uuid.UUID, payload: VersionOnly, access: Access, db: Db) -> Record:
    return await _run(svc.submit_contract(db, access, contract_id, payload.version))


@router.post("/{contract_id}/return")
async def return_contract(contract_id: uuid.UUID, payload: ReturnDecision, access: Access, db: Db) -> Record:
    return await _run(svc.return_contract(db, access, contract_id, payload.version, payload.reason))


@router.post("/{contract_id}/approve")
async def approve_contract(contract_id: uuid.UUID, payload: ApproveDecision, access: Access, db: Db) -> Record:
    return await _run(svc.approve_contract(db, access, contract_id, payload.version, payload.acknowledged))


@router.post("/{contract_id}/comments")
async def add_comment(contract_id: uuid.UUID, payload: CommentCreate, access: Access, db: Db) -> Record:
    return await _run(svc.add_comment(db, access, contract_id, payload))


@router.put("/{contract_id}/clauses/{clause_key}/reviewer-edit")
async def set_reviewer_edit(
    contract_id: uuid.UUID,
    clause_key: Annotated[str, Path(max_length=100)],
    payload: ReviewerEditIn,
    access: Access,
    db: Db,
) -> Record:
    return await _run(svc.set_reviewer_edit(db, access, contract_id, clause_key, payload))


@router.post("/{contract_id}/comments/{comment_id}/replies")
async def add_reply(
    contract_id: uuid.UUID, comment_id: uuid.UUID, payload: ReplyCreate, access: Access, db: Db
) -> Record:
    return await _run(svc.add_reply(db, access, contract_id, comment_id, payload.version, payload.text))


@router.patch("/{contract_id}/comments/{comment_id}")
async def set_comment_status(
    contract_id: uuid.UUID, comment_id: uuid.UUID, payload: CommentStatusUpdate, access: Access, db: Db
) -> Record:
    return await _run(
        svc.set_comment_status(db, access, contract_id, comment_id, payload.version, payload.addressed)
    )
