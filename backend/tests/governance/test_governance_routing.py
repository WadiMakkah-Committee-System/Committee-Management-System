"""
اختبارات وحدة الحوكمة — المرحلة 1: الجهات ومسارات الإسناد.

تنبيه أمان: تعمل فقط على قاعدة Docker المحلية (حماية conftest.py)، وتحتاج
تطبيق migrations/g0001 للوحدة على القاعدة المحلية.

ملاحظة تقنية: الوحدة غير مفعلة في إعدادات الاختبار الافتراضية، فنبني تطبيقًا
خاصًا يضم راوترات النواة + راوتر الوحدة، ونفعّل الوحدة بـ monkeypatch فقط
داخل الاختبار. بهذا نختبر الحالتين: مفعلة ومعطلة.
"""

import pytest
import pytest_asyncio
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient
from sqlalchemy import text

from app.api.v1.router import api_router
from app.core.modules import registry
from app.db.session import AsyncSessionLocal
from app.models.department import Department
from app.modules.governance import services
from app.modules.governance.api import router as gov_router
from tests.test_committee_membership import _permanent_committee
from tests.test_committees import _create_user_with_role

BASE = "/api/v1/governance"


def _build_app() -> FastAPI:
    app = FastAPI()
    app.include_router(api_router)
    app.include_router(gov_router, prefix="/api/v1")
    return app


@pytest_asyncio.fixture
async def gov_client(monkeypatch: pytest.MonkeyPatch):
    """عميل HTTP والوحدة مفعّلة (داخل هذا الاختبار فقط)."""
    monkeypatch.setattr(registry, "ENABLED_MODULES", frozenset({"governance"}))
    async with AsyncClient(transport=ASGITransport(app=_build_app()), base_url="http://test") as ac:
        yield ac


async def _make_department(name: str) -> str:
    async with AsyncSessionLocal() as db:
        dep = Department(name=name)
        db.add(dep)
        await db.commit()
        return str(dep.dep_id)


async def _setup(client, gov_client, auth_headers, roles_by_name) -> dict:
    """لجنة دائمة + رئيس تنفيذي + إدارة، كلها معرّفة كجهات."""
    _, committee_id, _ = await _permanent_committee(client, auth_headers, roles_by_name)
    _, ceo_id = await _create_user_with_role(
        client, auth_headers, roles_by_name, username="gov_ceo", role_name="admin"
    )
    dep_id = await _make_department("المراجعة الداخلية")

    committee = await gov_client.post(
        f"{BASE}/entities", json={"entity_type": "committee", "committee_id": committee_id}, headers=auth_headers
    )
    assert committee.status_code == 201, committee.text
    ceo = await gov_client.post(
        f"{BASE}/entities",
        json={"entity_type": "user", "user_id": ceo_id, "name_ar": "الرئيس التنفيذي"},
        headers=auth_headers,
    )
    assert ceo.status_code == 201, ceo.text
    dep = await gov_client.post(
        f"{BASE}/entities", json={"entity_type": "department", "department_id": dep_id}, headers=auth_headers
    )
    assert dep.status_code == 201, dep.text
    return {
        "committee_id": committee_id,
        "committee": committee.json()["entity_id"],
        "ceo": ceo.json()["entity_id"],
        "dep": dep.json()["entity_id"],
    }


async def test_module_disabled_returns_404(auth_headers) -> None:
    # الراوتر مسجّل في هذا التطبيق، لكن الوحدة معطلة ⇐ الحماية الثانية ترجع 404.
    async with AsyncClient(transport=ASGITransport(app=_build_app()), base_url="http://test") as ac:
        response = await ac.get(f"{BASE}/entities", headers=auth_headers)
    assert response.status_code == 404


async def test_routes_flow_and_one_direction(client, gov_client, auth_headers, roles_by_name) -> None:
    ids = await _setup(client, gov_client, auth_headers, roles_by_name)

    to_ceo = await gov_client.post(
        f"{BASE}/routes", json={"from_entity_id": ids["committee"], "to_entity_id": ids["ceo"]}, headers=auth_headers
    )
    assert to_ceo.status_code == 201, to_ceo.text
    assert to_ceo.json()["to_entity"]["name_ar"] == "الرئيس التنفيذي"
    to_dep = await gov_client.post(
        f"{BASE}/routes",
        json={"from_entity_id": ids["committee"], "to_entity_id": ids["dep"], "allow_decision": False},
        headers=auth_headers,
    )
    assert to_dep.status_code == 201, to_dep.text

    # تكرار ⇐ 409، وإلى نفس الجهة ⇐ 422، ومن شخص (للأعلى) ⇐ 400.
    dup = await gov_client.post(
        f"{BASE}/routes", json={"from_entity_id": ids["committee"], "to_entity_id": ids["ceo"]}, headers=auth_headers
    )
    assert dup.status_code == 409
    self_route = await gov_client.post(
        f"{BASE}/routes", json={"from_entity_id": ids["ceo"], "to_entity_id": ids["ceo"]}, headers=auth_headers
    )
    assert self_route.status_code == 422
    upward = await gov_client.post(
        f"{BASE}/routes", json={"from_entity_id": ids["ceo"], "to_entity_id": ids["committee"]}, headers=auth_headers
    )
    assert upward.status_code == 400

    async with AsyncSessionLocal() as db:
        task_targets = await services.allowed_targets(db, committee_id=ids["committee_id"], kind="task")
        decision_targets = await services.allowed_targets(db, committee_id=ids["committee_id"], kind="decision")
    assert {str(e.entity_id) for e in task_targets} == {ids["ceo"], ids["dep"]}
    assert {str(e.entity_id) for e in decision_targets} == {ids["ceo"]}

    # تعطيل المسار يخرجه من الأهداف المسموحة، والبيانات تبقى.
    rule_id = to_ceo.json()["rule_id"]
    off = await gov_client.patch(f"{BASE}/routes/{rule_id}", json={"is_active": False}, headers=auth_headers)
    assert off.status_code == 200 and off.json()["is_active"] is False
    async with AsyncSessionLocal() as db:
        task_targets = await services.allowed_targets(db, committee_id=ids["committee_id"], kind="task")
    assert {str(e.entity_id) for e in task_targets} == {ids["dep"]}

    # المسار يجب أن يسمح بشيء واحد على الأقل.
    nothing = await gov_client.patch(
        f"{BASE}/routes/{to_dep.json()['rule_id']}", json={"allow_task": False}, headers=auth_headers
    )
    assert nothing.status_code == 400

    listed = await gov_client.get(f"{BASE}/routes", headers=auth_headers)
    assert listed.status_code == 200 and len(listed.json()) == 2


async def test_delete_entity_removes_its_routes(client, gov_client, auth_headers, roles_by_name) -> None:
    ids = await _setup(client, gov_client, auth_headers, roles_by_name)
    await gov_client.post(
        f"{BASE}/routes", json={"from_entity_id": ids["committee"], "to_entity_id": ids["ceo"]}, headers=auth_headers
    )
    deleted = await gov_client.delete(f"{BASE}/entities/{ids['ceo']}", headers=auth_headers)
    assert deleted.status_code == 204
    listed = await gov_client.get(f"{BASE}/routes", headers=auth_headers)
    assert listed.json() == []


async def test_entity_rules(client, gov_client, auth_headers, roles_by_name) -> None:
    ids = await _setup(client, gov_client, auth_headers, roles_by_name)

    # نفس اللجنة مرة ثانية ⇐ 409.
    again = await gov_client.post(
        f"{BASE}/entities",
        json={"entity_type": "committee", "committee_id": ids["committee_id"], "name_ar": "اسم آخر"},
        headers=auth_headers,
    )
    assert again.status_code == 409

    # نوع لا يطابق الهدف ⇐ 422.
    mismatch = await gov_client.post(
        f"{BASE}/entities", json={"entity_type": "user", "committee_id": ids["committee_id"]}, headers=auth_headers
    )
    assert mismatch.status_code == 422

    # تغيير الشخص متاح لجهة الشخص فقط (مثل تغيّر الرئيس التنفيذي).
    _, new_ceo = await _create_user_with_role(
        client, auth_headers, roles_by_name, username="gov_ceo2", role_name="admin"
    )
    changed = await gov_client.patch(f"{BASE}/entities/{ids['ceo']}", json={"user_id": new_ceo}, headers=auth_headers)
    assert changed.status_code == 200 and changed.json()["user_id"] == new_ceo
    wrong = await gov_client.patch(
        f"{BASE}/entities/{ids['committee']}", json={"user_id": new_ceo}, headers=auth_headers
    )
    assert wrong.status_code == 400


async def test_temporary_committee_cannot_be_entity(client, gov_client, auth_headers, roles_by_name) -> None:
    _, committee_id, _ = await _permanent_committee(client, auth_headers, roles_by_name)
    async with AsyncSessionLocal() as db:  # قاعدة Docker المحلية فقط
        await db.execute(
            text("UPDATE committees SET duration_type = 'temporary' WHERE committee_id = :id"), {"id": committee_id}
        )
        await db.commit()
    response = await gov_client.post(
        f"{BASE}/entities", json={"entity_type": "committee", "committee_id": committee_id}, headers=auth_headers
    )
    assert response.status_code == 400


async def test_requires_permission(client, gov_client, auth_headers, roles_by_name) -> None:
    headers, _ = await _create_user_with_role(
        client, auth_headers, roles_by_name, username="gov_no_perm", role_name="admin"
    )
    response = await gov_client.get(f"{BASE}/entities", headers=headers)
    assert response.status_code == 403


async def test_permission_visible_only_when_enabled(client, auth_headers, monkeypatch) -> None:
    hidden = await client.get("/api/v1/permissions", headers=auth_headers)
    assert "gov.routes.manage" not in {p["code"] for p in hidden.json()}
    monkeypatch.setattr(registry, "ENABLED_MODULES", frozenset({"governance"}))
    shown = await client.get("/api/v1/permissions", headers=auth_headers)
    assert "gov.routes.manage" in {p["code"] for p in shown.json()}
