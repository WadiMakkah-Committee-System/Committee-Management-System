"""
اختبارات وحدة الحوكمة — المرحلة 2: مهام الجهات.

تنبيه أمان: تعمل فقط على قاعدة Docker المحلية (حماية conftest.py)، وتحتاج
تطبيق migrations g0001 و g0002 للوحدة على القاعدة المحلية. التخزين وهمي
(conftest يستبدل storage_client) فلا يُرفع أي ملف لأي خادم.

السيناريو: مجلس (A) أمين سره pm_m2، ولجنة الاستثمار (B) أمين سرها inv_sec،
ورئيس تنفيذي (شخص). المسارات: A→B، A→CEO، B→CEO فقط (لا شيء للأعلى).
"""

import pytest
import pytest_asyncio
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient

from app.api.v1.router import api_router
from app.core.modules import registry
from app.modules.governance.api import router as gov_router
from app.modules.governance.referral_api import router as referral_router
from app.modules.governance.task_api import router as task_router
from tests.test_committee_duration_type import _approve, _permanent_payload
from tests.test_committee_membership import _permanent_committee
from tests.test_committees import _create_user_with_role

GOV = "/api/v1/governance"
TASKS = f"{GOV}/tasks"


def _build_app() -> FastAPI:
    app = FastAPI()
    app.include_router(api_router)
    app.include_router(task_router, prefix="/api/v1")
    app.include_router(referral_router, prefix="/api/v1")
    app.include_router(gov_router, prefix="/api/v1")
    return app


@pytest_asyncio.fixture
async def gov_client(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr(registry, "ENABLED_MODULES", frozenset({"governance"}))
    async with AsyncClient(transport=ASGITransport(app=_build_app()), base_url="http://test") as ac:
        yield ac


async def _login(client: AsyncClient, username: str) -> dict[str, str]:
    login = await client.post("/api/v1/auth/login", json={"username": username, "password": "StrongPass1"})
    assert login.status_code == 200, login.text
    return {"Authorization": f"Bearer {login.json()['access_token']}"}


async def _world(client, gov_client, auth_headers, roles_by_name) -> dict:
    actors, board_id, (m2, m3) = await _permanent_committee(client, auth_headers, roles_by_name)
    office = actors["office_headers"]
    assert (await client.put(f"/api/v1/committees/{board_id}/secretary", json={"user_id": m2}, headers=office)).status_code == 200

    users = {}
    for name in ("inv_chair", "inv_sec", "inv_mem", "t_ceo", "outsider"):
        headers, uid = await _create_user_with_role(client, auth_headers, roles_by_name, username=name, role_name="admin")
        users[name] = (headers, uid)
    payload = _permanent_payload(users["inv_chair"][1], name="لجنة الاستثمار")
    payload["proposed_member_ids"] = [users["inv_chair"][1], users["inv_sec"][1], users["inv_mem"][1]]
    created = await client.post("/api/v1/committee-requests", json=payload, headers=actors["admin_headers"])
    assert created.status_code == 201, created.text
    invest_id = await _approve(client, actors, created.json()["request_id"])
    sec = await client.put(
        f"/api/v1/committees/{invest_id}/secretary", json={"user_id": users["inv_sec"][1]}, headers=office
    )
    assert sec.status_code == 200, sec.text

    async def entity(body):
        r = await gov_client.post(f"{GOV}/entities", json=body, headers=auth_headers)
        assert r.status_code == 201, r.text
        return r.json()["entity_id"]

    board = await entity({"entity_type": "committee", "committee_id": board_id})
    invest = await entity({"entity_type": "committee", "committee_id": invest_id})
    ceo = await entity({"entity_type": "user", "user_id": users["t_ceo"][1], "name_ar": "الرئيس التنفيذي"})
    for frm, to in ((board, invest), (board, ceo), (invest, ceo)):
        r = await gov_client.post(f"{GOV}/routes", json={"from_entity_id": frm, "to_entity_id": to}, headers=auth_headers)
        assert r.status_code == 201, r.text

    return {
        "office": office,
        "board_id": board_id,
        "invest_id": invest_id,
        "board": board,
        "invest": invest,
        "ceo": ceo,
        "board_sec": await _login(client, "pm_m2"),
        "board_mem": await _login(client, "pm_m3"),
        "inv_sec": users["inv_sec"][0],
        "inv_sec_id": users["inv_sec"][1],
        "inv_mem": users["inv_mem"][0],
        "inv_mem_id": users["inv_mem"][1],
        "ceo_user": users["t_ceo"][0],
        "outsider": users["outsider"][0],
    }


async def _assign(gov_client, w, *, to: str, title: str = "دراسة فرص الاستثمار", headers=None):
    return await gov_client.post(
        TASKS,
        json={"from_committee_id": w["board_id"], "to_entity_id": to, "title": title, "priority": "high"},
        headers=headers or w["board_sec"],
    )


async def test_module_disabled_returns_404(auth_headers) -> None:
    async with AsyncClient(transport=ASGITransport(app=_build_app()), base_url="http://test") as ac:
        assert (await ac.get(TASKS, headers=auth_headers)).status_code == 404


async def test_assign_options_and_permissions(client, gov_client, auth_headers, roles_by_name) -> None:
    w = await _world(client, gov_client, auth_headers, roles_by_name)

    options = (await gov_client.get(f"{TASKS}/assign-options", headers=w["board_sec"])).json()
    assert [o["committee_id"] for o in options] == [w["board_id"]]
    assert {t["entity_id"] for t in options[0]["targets"]} == {w["invest"], w["ceo"]}
    # عضو المجلس العادي لا يملك الإسناد.
    assert (await gov_client.get(f"{TASKS}/assign-options", headers=w["board_mem"])).json() == []
    denied = await _assign(gov_client, w, to=w["invest"], headers=w["board_mem"])
    assert denied.status_code == 403
    # أمين سر الاستثمار يُسند للرئيس التنفيذي فقط — لا للأعلى (المجلس).
    inv_options = (await gov_client.get(f"{TASKS}/assign-options", headers=w["inv_sec"])).json()
    assert [t["entity_id"] for t in inv_options[0]["targets"]] == [w["ceo"]]
    upward = await gov_client.post(
        TASKS,
        json={"from_committee_id": w["invest_id"], "to_entity_id": w["board"], "title": "للأعلى"},
        headers=w["inv_sec"],
    )
    assert upward.status_code == 400
    # تواريخ مقلوبة ⇐ 422.
    bad_dates = await gov_client.post(
        TASKS,
        json={
            "from_committee_id": w["board_id"], "to_entity_id": w["invest"], "title": "مهمة",
            "start_date": "2026-12-10", "end_date": "2026-12-01",
        },
        headers=w["board_sec"],
    )
    assert bad_dates.status_code == 422


async def test_committee_task_flow(client, gov_client, auth_headers, roles_by_name) -> None:
    w = await _world(client, gov_client, auth_headers, roles_by_name)
    created = await _assign(gov_client, w, to=w["invest"])
    assert created.status_code == 201, created.text
    task = created.json()
    task_id = task["task_id"]
    assert task["from_entity"]["entity_id"] == w["board"] and task["sender"]["full_name"]
    assert task["responsible"]["user_id"] == w["inv_sec_id"]
    assert task["my_side"] == "outgoing" and task["can_respond"] is False

    # عضو اللجنة المستلمة: يرى فقط.
    member_list = (await gov_client.get(f"{TASKS}?side=incoming", headers=w["inv_mem"])).json()
    assert [t["task_id"] for t in member_list] == [task_id]
    assert member_list[0]["can_respond"] is False and member_list[0]["can_reply"] is False
    assert (await gov_client.patch(f"{TASKS}/{task_id}/status", json={"status": "completed"}, headers=w["inv_mem"])).status_code == 403
    assert (await gov_client.post(f"{TASKS}/{task_id}/replies", json={"body": "رد"}, headers=w["inv_mem"])).status_code == 403
    upload_denied = await gov_client.post(
        f"{TASKS}/{task_id}/attachments", files={"file": ("a.pdf", b"%PDF", "application/pdf")}, headers=w["inv_mem"]
    )
    assert upload_denied.status_code == 403

    # أمين سر الاستثمار: يحدّث الحالة، يرفع مرفقًا، ويرد.
    status = await gov_client.patch(f"{TASKS}/{task_id}/status", json={"status": "in_progress"}, headers=w["inv_sec"])
    assert status.status_code == 200, status.text
    upload = await gov_client.post(
        f"{TASKS}/{task_id}/attachments", files={"file": ("تقرير.pdf", b"%PDF-1.4", "application/pdf")}, headers=w["inv_sec"]
    )
    assert upload.status_code == 201, upload.text
    empty = await gov_client.post(
        f"{TASKS}/{task_id}/attachments", files={"file": ("x.pdf", b"", "application/pdf")}, headers=w["inv_sec"]
    )
    assert empty.status_code == 400
    reply = await gov_client.post(f"{TASKS}/{task_id}/replies", json={"body": "تم إرفاق التقرير"}, headers=w["inv_sec"])
    assert reply.status_code == 201 and reply.json()["author_side"] == "incoming"
    back = await gov_client.post(f"{TASKS}/{task_id}/replies", json={"body": "شكرًا"}, headers=w["board_sec"])
    assert back.status_code == 201 and back.json()["author_side"] == "outgoing"
    blank = await gov_client.post(f"{TASKS}/{task_id}/replies", json={"body": "   "}, headers=w["board_sec"])
    assert blank.status_code == 422
    # المُسنِد لا يغيّر حالة مهمة الجهة الأخرى.
    assert (await gov_client.patch(f"{TASKS}/{task_id}/status", json={"status": "completed"}, headers=w["board_sec"])).status_code == 403

    # الأعضاء يرون كل شيء وينزّلون المرفق.
    detail = (await gov_client.get(f"{TASKS}/{task_id}", headers=w["inv_mem"])).json()
    assert detail["status"] == "in_progress" and len(detail["replies"]) == 2
    assert [e["event_type"] for e in detail["events"]] == ["created", "status_changed", "attachment_added", "replied", "replied"]
    attachment_id = detail["attachments"][0]["attachment_id"]
    download = await gov_client.get(f"{TASKS}/{task_id}/attachments/{attachment_id}/download", headers=w["inv_mem"])
    assert download.status_code == 200 and download.content == b"%PDF-1.4"

    # من خارج الطرفين (وعضو المجلس العادي) ⇐ 404 لا 403 (لا نكشف الوجود).
    for headers in (w["outsider"], w["board_mem"]):
        assert (await gov_client.get(f"{TASKS}/{task_id}", headers=headers)).status_code == 404
        assert (await gov_client.get(f"{TASKS}/{task_id}/attachments/{attachment_id}/download", headers=headers)).status_code == 404
    assert (await gov_client.get(TASKS, headers=w["outsider"])).json() == []

    # جهة لها مهام لا تُحذف (القيد RESTRICT) ⇐ 409، والبديل التعطيل.
    assert (await gov_client.delete(f"{GOV}/entities/{w['invest']}", headers=auth_headers)).status_code == 409


async def test_secretary_change_and_member_leaving(client, gov_client, auth_headers, roles_by_name) -> None:
    w = await _world(client, gov_client, auth_headers, roles_by_name)
    old_task = (await _assign(gov_client, w, to=w["invest"], title="مهمة قديمة")).json()["task_id"]

    # تغيير أمين السر ⇐ المسؤول يتحدّث تلقائيًا، والصلاحية تنتقل.
    changed = await client.put(
        f"/api/v1/committees/{w['invest_id']}/secretary", json={"user_id": w["inv_mem_id"]}, headers=w["office"]
    )
    assert changed.status_code == 200, changed.text
    detail = (await gov_client.get(f"{TASKS}/{old_task}", headers=w["inv_mem"])).json()
    assert detail["responsible"]["user_id"] == w["inv_mem_id"] and detail["can_respond"] is True
    assert (await gov_client.patch(f"{TASKS}/{old_task}/status", json={"status": "on_hold"}, headers=w["inv_sec"])).status_code == 403

    # العضو المغادر يرى القديم فقط، للعرض.
    removed = await client.post(
        f"/api/v1/committees/{w['invest_id']}/members/{w['inv_sec_id']}/remove", json={"reason": "انتهاء"}, headers=w["office"]
    )
    assert removed.status_code == 200, removed.text
    new_task = (await _assign(gov_client, w, to=w["invest"], title="مهمة جديدة")).json()["task_id"]
    seen = {t["task_id"] for t in (await gov_client.get(TASKS, headers=w["inv_sec"])).json()}
    assert seen == {old_task}
    assert (await gov_client.get(f"{TASKS}/{new_task}", headers=w["inv_sec"])).status_code == 404
    old_view = (await gov_client.get(f"{TASKS}/{old_task}", headers=w["inv_sec"])).json()
    assert old_view["can_respond"] is False and old_view["can_reply"] is False


async def test_person_entity_task(client, gov_client, auth_headers, roles_by_name) -> None:
    w = await _world(client, gov_client, auth_headers, roles_by_name)
    task = (await _assign(gov_client, w, to=w["ceo"], title="اعتماد الخطة")).json()
    assert task["responsible"]["full_name"]
    mine = (await gov_client.get(f"{TASKS}?side=incoming", headers=w["ceo_user"])).json()
    assert [t["task_id"] for t in mine] == [task["task_id"]] and mine[0]["can_respond"] is True
    done = await gov_client.patch(f"{TASKS}/{task['task_id']}/status", json={"status": "completed"}, headers=w["ceo_user"])
    assert done.status_code == 200 and done.json()["completed_at"]
    # لجنة الاستثمار لا ترى مهمة الرئيس التنفيذي.
    assert (await gov_client.get(TASKS, headers=w["inv_mem"])).json() == []
