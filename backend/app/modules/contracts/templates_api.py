"""
الهدف:
واجهات القوالب التي يضيفها المراجع القانوني (كلها تحت /api/v1/contract-templates).

المسارات:
- GET    /contract-templates                     القوالب: المعتمدة والموقوفة لكل من يدخل العقود، والمسودات للمراجع
- POST   /contract-templates                     مسودة قالب جديد من ملف Word، أو إصدار جديد (baseKey)
- PUT    /contract-templates/{id}                حفظ المسودة
- DELETE /contract-templates/{id}?revision=      حذف المسودة
- POST   /contract-templates/{id}/publish        اعتماد المسودة
- POST   /contract-templates/{id}/retire         إيقاف القالب عن «عقد جديد»
- POST   /contract-templates/{id}/restore        إرجاعه

الكتابة كلها لمن يملك contracts.review. الأخطاء: 400 القالب غير صالح، 403 لا صلاحية،
404 غير موجود، 409 نسخة قديمة أو حالة لا تسمح، 422 شكل الطلب غير صحيح.
"""

import uuid
from collections.abc import Awaitable
from typing import Annotated, Any, TypeVar

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.dependencies import require_permission
from app.core.modules.registry import require_module
from app.db.session import get_db
from app.models.user import User
from app.modules.contracts import templates as svc
from app.modules.contracts.access import ACCESS, ContractAccess, access_for
from app.modules.contracts.manifest import MODULE_KEY
from app.modules.contracts.schemas import TemplateCreate, TemplateRevision, TemplateUpdate
from app.modules.contracts.services import ContractError

router = APIRouter(
    prefix="/contract-templates", tags=["Contract templates (module)"], dependencies=[require_module(MODULE_KEY)]
)


async def _access(user: Annotated[User, Depends(require_permission(ACCESS))]) -> ContractAccess:
    return access_for(user)


Access = Annotated[ContractAccess, Depends(_access)]
Db = Annotated[AsyncSession, Depends(get_db)]
Record = dict[str, Any]
T = TypeVar("T")


async def _run(operation: Awaitable[T]) -> T:
    try:
        return await operation
    except ContractError as exc:
        raise HTTPException(exc.status_code, str(exc)) from exc


@router.get("")
async def list_templates(access: Access, db: Db) -> list[Record]:
    return await svc.list_templates(db, access)


@router.post("", status_code=status.HTTP_201_CREATED)
async def create_template(payload: TemplateCreate, access: Access, db: Db) -> Record:
    return await _run(svc.create_template(db, access, payload))


@router.put("/{template_id}")
async def update_template(template_id: uuid.UUID, payload: TemplateUpdate, access: Access, db: Db) -> Record:
    return await _run(svc.update_template(db, access, template_id, payload))


@router.delete("/{template_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_template(
    template_id: uuid.UUID, revision: Annotated[int, Query(ge=1)], access: Access, db: Db
) -> None:
    await _run(svc.delete_template(db, access, template_id, revision))


@router.post("/{template_id}/publish")
async def publish_template(template_id: uuid.UUID, payload: TemplateRevision, access: Access, db: Db) -> Record:
    return await _run(svc.publish_template(db, access, template_id, payload.revision))


@router.post("/{template_id}/retire")
async def retire_template(template_id: uuid.UUID, access: Access, db: Db) -> Record:
    return await _run(svc.retire_template(db, access, template_id))


@router.post("/{template_id}/restore")
async def restore_template(template_id: uuid.UUID, access: Access, db: Db) -> Record:
    return await _run(svc.restore_template(db, access, template_id))
