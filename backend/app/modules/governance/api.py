"""
الهدف:
واجهات وحدة الحوكمة — المرحلة 1: إدارة الجهات ومسارات الإسناد.

المسارات (كلها تحت /api/v1/governance):
- GET    /entities              قائمة الجهات
- POST   /entities              إضافة جهة                 (201 / 400 / 409)
- PATCH  /entities/{id}         تعديل جهة                 (200 / 400 / 404 / 409)
- DELETE /entities/{id}         حذف جهة ومساراتها          (204 / 404 / 409)
- GET    /routes                قائمة المسارات
- POST   /routes                إضافة مسار                (201 / 400 / 409)
- PATCH  /routes/{id}           تعديل مسار                (200 / 400 / 404)
- DELETE /routes/{id}           حذف مسار                  (204 / 404)

الحماية (كلها في الخادم):
1) require_module("governance") على الراوتر كاملًا — 404 إذا كانت الوحدة معطلة.
2) require_permission("gov.routes.manage") على كل مسار — 403 لغير المخوّل.
"""

import uuid

from fastapi import APIRouter, Depends, HTTPException, Response, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.dependencies import CurrentUser, require_permission
from app.core.modules.registry import require_module
from app.db.session import get_db
from app.modules.governance import services
from app.modules.governance.manifest import MODULE_KEY
from app.modules.governance.schemas import (
    GovEntityCreate,
    GovEntityOut,
    GovEntityUpdate,
    GovRoutingRuleCreate,
    GovRoutingRuleOut,
    GovRoutingRuleUpdate,
)

MANAGE_ROUTES = "gov.routes.manage"

router = APIRouter(
    prefix="/governance",
    tags=["Governance (module)"],
    dependencies=[require_module(MODULE_KEY), Depends(require_permission(MANAGE_ROUTES))],
)


def _raise_for(exc: ValueError) -> None:
    """تحويل أخطاء الخدمة إلى HTTP: تعارض = 409، غير ذلك = 400."""
    code = status.HTTP_409_CONFLICT if isinstance(exc, services.GovConflictError) else status.HTTP_400_BAD_REQUEST
    raise HTTPException(status_code=code, detail=str(exc)) from exc


def _not_found(what: str) -> HTTPException:
    return HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"{what} غير موجود")


# ---------------------------------------------------------------- entities


@router.get("/entities", response_model=list[GovEntityOut])
async def list_entities(db: AsyncSession = Depends(get_db)) -> list[GovEntityOut]:
    """قائمة الجهات. الصلاحية: gov.routes.manage."""
    return [GovEntityOut.model_validate(e) for e in await services.list_entities(db)]


@router.post("/entities", response_model=GovEntityOut, status_code=status.HTTP_201_CREATED)
async def create_entity(
    payload: GovEntityCreate, current_user: CurrentUser, db: AsyncSession = Depends(get_db)
) -> GovEntityOut:
    """إضافة جهة (لجنة دائمة / شخص / إدارة). الصلاحية: gov.routes.manage."""
    try:
        entity = await services.create_entity(db, actor_user_id=current_user.user_id, payload=payload)
    except ValueError as exc:
        _raise_for(exc)
    return GovEntityOut.model_validate(entity)


@router.patch("/entities/{entity_id}", response_model=GovEntityOut)
async def update_entity(
    entity_id: uuid.UUID,
    payload: GovEntityUpdate,
    current_user: CurrentUser,
    db: AsyncSession = Depends(get_db),
) -> GovEntityOut:
    """تعديل جهة: الاسم، التفعيل، أو الشخص (لجهة من نوع شخص). الصلاحية: gov.routes.manage."""
    try:
        entity = await services.update_entity(
            db, actor_user_id=current_user.user_id, entity_id=entity_id, payload=payload
        )
    except ValueError as exc:
        _raise_for(exc)
    if entity is None:
        raise _not_found("الجهة")
    return GovEntityOut.model_validate(entity)


@router.delete("/entities/{entity_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_entity(
    entity_id: uuid.UUID, current_user: CurrentUser, db: AsyncSession = Depends(get_db)
) -> Response:
    """حذف جهة ومساراتها. الصلاحية: gov.routes.manage."""
    try:
        deleted = await services.delete_entity(db, actor_user_id=current_user.user_id, entity_id=entity_id)
    except ValueError as exc:
        _raise_for(exc)
    if not deleted:
        raise _not_found("الجهة")
    return Response(status_code=status.HTTP_204_NO_CONTENT)


# ------------------------------------------------------------------ routes


@router.get("/routes", response_model=list[GovRoutingRuleOut])
async def list_routes(db: AsyncSession = Depends(get_db)) -> list[GovRoutingRuleOut]:
    """قائمة مسارات الإسناد. الصلاحية: gov.routes.manage."""
    return [GovRoutingRuleOut.model_validate(r) for r in await services.list_rules(db)]


@router.post("/routes", response_model=GovRoutingRuleOut, status_code=status.HTTP_201_CREATED)
async def create_route(
    payload: GovRoutingRuleCreate, current_user: CurrentUser, db: AsyncSession = Depends(get_db)
) -> GovRoutingRuleOut:
    """إضافة مسار (من لجنة ← إلى جهة). الصلاحية: gov.routes.manage."""
    try:
        rule = await services.create_rule(db, actor_user_id=current_user.user_id, payload=payload)
    except ValueError as exc:
        _raise_for(exc)
    return GovRoutingRuleOut.model_validate(rule)


@router.patch("/routes/{rule_id}", response_model=GovRoutingRuleOut)
async def update_route(
    rule_id: uuid.UUID,
    payload: GovRoutingRuleUpdate,
    current_user: CurrentUser,
    db: AsyncSession = Depends(get_db),
) -> GovRoutingRuleOut:
    """تعديل ما يسمح به المسار أو تفعيله. الصلاحية: gov.routes.manage."""
    try:
        rule = await services.update_rule(db, actor_user_id=current_user.user_id, rule_id=rule_id, payload=payload)
    except ValueError as exc:
        _raise_for(exc)
    if rule is None:
        raise _not_found("المسار")
    return GovRoutingRuleOut.model_validate(rule)


@router.delete("/routes/{rule_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_route(
    rule_id: uuid.UUID, current_user: CurrentUser, db: AsyncSession = Depends(get_db)
) -> Response:
    """حذف مسار. الصلاحية: gov.routes.manage."""
    if not await services.delete_rule(db, actor_user_id=current_user.user_id, rule_id=rule_id):
        raise _not_found("المسار")
    return Response(status_code=status.HTTP_204_NO_CONTENT)
