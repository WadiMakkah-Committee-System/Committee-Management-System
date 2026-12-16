"""
اختبارات وحدة الحوكمة — إسناد القرارات وتعميمها (g0004، بدل إحالة القرارات).
مرجع المتطلبات: claude/decision_assignments_spec.md (مشروع "ادارة اللجان").

تنبيه أمان: تعمل فقط على قاعدة محلية (حماية conftest.py)، وتحتاج مهاجرات النواة حتى
0054 ثم g0001 وg0002 وg0004 للوحدة. التخزين وهمي (conftest يستبدل storage_client).

السيناريو: مجلس الإدارة (رئيسه cf_member1، أمين سره pm_m2، عضو pm_m3)، ولجنة المراجعة
(رئيسها inv_chair، أمين سرها inv_sec، عضو inv_mem)، والرئيس التنفيذي (شخص)، وإدارة
المراجعة الداخلية (مديرها aud_mgr يملك الرد، وموظفها aud_staff ما يملكه).
المسارات: المجلس ← المراجعة، المجلس ← الرئيس التنفيذي، المجلس ← الإدارة،
المراجعة ← الرئيس التنفيذي، المراجعة ← المجلس (للأعلى، مثل لجنة المراجعة والمخاطر).
"""

import json
import uuid
from datetime import UTC, datetime, timedelta

import pytest
import pytest_asyncio
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient
from sqlalchemy import text

from app.api.v1.router import api_router
from app.core.extensions import DECISION_DATES_OPTIONAL, USER_PROFILE_FLAGS, unregister_extension
from app.core.modules import registry
from app.db.session import AsyncSessionLocal
from app.modules.governance import decision_services, manifest
from app.modules.governance.api import router as gov_router
from app.modules.governance.decision_api import router as decision_router
from app.modules.governance.task_api import router as task_router
from tests.test_committee_duration_type import _approve, _permanent_payload
from tests.test_committee_membership import _permanent_committee
from tests.test_committees import _create_user_with_role

GOV = "/api/v1/governance"
ASG = f"{GOV}/decision-assignments"
SHARES = f"{GOV}/decision-shares"


def _build_app() -> FastAPI:
    app = FastAPI()
    app.include_router(api_router)
    app.include_router(task_router, prefix="/api/v1")
    app.include_router(decision_router, prefix="/api/v1")
    app.include_router(gov_router, prefix="/api/v1")
    return app


def _unregister() -> None:
    unregister_extension(DECISION_DATES_OPTIONAL, decision_services.decision_dates_optional)
    unregister_extension(USER_PROFILE_FLAGS, decision_services.profile_flags)


@pytest_asyncio.fixture
async def gov_client(monkeypatch: pytest.MonkeyPatch):
    """الوحدة مفعلة: المسارات + نقاط التوسعة (تنشال بعد الاختبار حتى ما تأثر على اختبارات النواة)."""
    monkeypatch.setattr(registry, "ENABLED_MODULES", frozenset({"governance"}))
    manifest.register_extensions()
    try:
        async with AsyncClient(transport=ASGITransport(app=_build_app()), base_url="http://test") as ac:
            yield ac
    finally:
        _unregister()


@pytest_asyncio.fixture
async def dept_respond_grant():
    """
    "الرد على القرارات المسندة للإدارة" ما تنعطى لأحد بالمهاجرة (تنمنح من الشاشة)، فنمنحها
    هنا مؤقتًا لدور مدير المكتب التنفيذي (يمثل دور مدير الإدارة) ثم نسحبها — role_permissions
    ما تتفرّغ بين الاختبارات.
    """
    grant = text(
        "INSERT INTO role_permissions (role_id, permission_id, scope) "
        "SELECT r.role_id, p.permission_id, 'all' FROM roles r, permissions p "
        "WHERE r.name = 'executive_office_manager' AND p.code = 'gov.decisions.department_respond' "
        "ON CONFLICT DO NOTHING"
    )
    revoke = text(
        "DELETE FROM role_permissions rp USING roles r, permissions p WHERE rp.role_id = r.role_id "
        "AND rp.permission_id = p.permission_id AND r.name = 'executive_office_manager' "
        "AND p.code = 'gov.decisions.department_respond'"
    )
    async with AsyncSessionLocal() as db:
        await db.execute(grant)
        await db.commit()
    yield
    async with AsyncSessionLocal() as db:
        await db.execute(revoke)
        await db.commit()


@pytest_asyncio.fixture(autouse=True)
async def _committee_roles_view_decisions():
    """
    بالإنتاج أدوار اللجان (الرئيس والأمين والعضو) تملك decisions.view من شاشة الأدوار، وقاعدة
    الاختبار تفتقدها. نمنحها لكل اختبار ونسحب بالضبط اللي أضفناه بعده.
    """
    async with AsyncSessionLocal() as db:
        added = (await db.execute(text(
            "INSERT INTO role_permissions (role_id, permission_id, scope) "
            "SELECT r.role_id, p.permission_id, 'all' FROM roles r, permissions p "
            "WHERE r.kind = 'committee' AND p.code = 'decisions.view' "
            "ON CONFLICT DO NOTHING RETURNING role_id, permission_id"
        ))).all()
        await db.commit()
    yield
    async with AsyncSessionLocal() as db:
        for role_id, permission_id in added:
            await db.execute(
                text("DELETE FROM role_permissions WHERE role_id = :r AND permission_id = :p"),
                {"r": role_id, "p": permission_id},
            )
        await db.commit()


async def _login(client: AsyncClient, username: str) -> dict[str, str]:
    login = await client.post("/api/v1/auth/login", json={"username": username, "password": "StrongPass1"})
    assert login.status_code == 200, login.text
    return {"Authorization": f"Bearer {login.json()['access_token']}"}


async def _user_in_department(client, auth_headers, roles_by_name, *, username, role_name, dep_id):
    created = await client.post(
        "/api/v1/users",
        json={
            "first_name": "أ", "middle_name": "ب", "last_name": username, "username": username,
            "email": f"{username}@example.com", "password": "StrongPass1",
            "role_id": roles_by_name[role_name], "dep_id": dep_id,
        },
        headers=auth_headers,
    )
    assert created.status_code == 201, created.text
    return await _login(client, username), created.json()["user_id"]


async def _world(client, gov_client, auth_headers, roles_by_name) -> dict:
    actors, board_id, (m2, m3) = await _permanent_committee(client, auth_headers, roles_by_name)
    office = actors["office_headers"]
    assert (await client.put(f"/api/v1/committees/{board_id}/secretary", json={"user_id": m2}, headers=office)).status_code == 200

    users = {}
    for name in ("inv_chair", "inv_sec", "inv_mem", "t_ceo", "outsider", "ia_head"):
        users[name] = await _create_user_with_role(client, auth_headers, roles_by_name, username=name, role_name="admin")
    payload = _permanent_payload(users["inv_chair"][1], name="لجنة المراجعة")
    payload["proposed_member_ids"] = [users["inv_chair"][1], users["inv_sec"][1], users["inv_mem"][1]]
    created = await client.post("/api/v1/committee-requests", json=payload, headers=actors["admin_headers"])
    assert created.status_code == 201, created.text
    invest_id = await _approve(client, actors, created.json()["request_id"])
    sec = await client.put(f"/api/v1/committees/{invest_id}/secretary", json={"user_id": users["inv_sec"][1]}, headers=office)
    assert sec.status_code == 200, sec.text

    dep = await client.post("/api/v1/departments", json={"name": "المراجعة الداخلية", "code": "IA", "manager_user_id": users["ia_head"][1]}, headers=auth_headers)
    assert dep.status_code == 201, dep.text
    dep_id = dep.json()["dep_id"]
    aud_mgr = await _user_in_department(
        client, auth_headers, roles_by_name, username="aud_mgr", role_name="executive_office_manager", dep_id=dep_id
    )
    aud_staff = await _user_in_department(
        client, auth_headers, roles_by_name, username="aud_staff", role_name="executive_office_secretary", dep_id=dep_id
    )

    async def entity(body):
        r = await gov_client.post(f"{GOV}/entities", json=body, headers=auth_headers)
        assert r.status_code == 201, r.text
        return r.json()["entity_id"]

    board = await entity({"entity_type": "committee", "committee_id": board_id})
    invest = await entity({"entity_type": "committee", "committee_id": invest_id})
    ceo = await entity({"entity_type": "user", "user_id": users["t_ceo"][1], "name_ar": "الرئيس التنفيذي"})
    audit_dep = await entity({"entity_type": "department", "department_id": dep_id})
    for frm, to in ((board, invest), (board, ceo), (board, audit_dep), (invest, ceo), (invest, board)):
        r = await gov_client.post(f"{GOV}/routes", json={"from_entity_id": frm, "to_entity_id": to}, headers=auth_headers)
        assert r.status_code == 201, r.text

    return {
        "board_id": board_id, "invest_id": invest_id,
        "board": board, "invest": invest, "ceo": ceo, "audit_dep": audit_dep,
        "board_chair": await _login(client, "cf_member1"), "board_chair_id": actors["member_id"],
        "board_sec": await _login(client, "pm_m2"), "board_sec_id": m2,
        "board_mem": await _login(client, "pm_m3"), "board_mem_id": m3,
        "inv_chair": users["inv_chair"][0],
        "inv_sec": users["inv_sec"][0], "inv_sec_id": users["inv_sec"][1],
        "inv_mem": users["inv_mem"][0], "inv_mem_id": users["inv_mem"][1],
        "ceo_user": users["t_ceo"][0],
        "outsider": users["outsider"][0],
        "aud_mgr": aud_mgr[0], "aud_staff": aud_staff[0],
    }


async def _decision(client, w, *, committee="board", headers=None, meeting_id=None, title="اعتماد خطة المراجعة السنوية") -> str:
    """قرار نهائي معتمد بخدمة النواة (رئيس اللجنة ينشئ ويعتمد)."""
    headers = headers or w[f"{committee}_chair" if committee == "board" else "inv_chair"]
    body = {"committee_id": w[f"{committee}_id"], "title": title, "classification": "final"}
    if meeting_id:
        body["meeting_id"] = meeting_id
    created = await client.post("/api/v1/decisions", json=body, headers=headers)
    assert created.status_code == 201, created.text
    decision_id = created.json()["decision_id"]
    approved = await client.post(f"/api/v1/decisions/{decision_id}/approve", headers=headers)
    assert approved.status_code == 200, approved.text
    return decision_id


async def _assign(gov_client, w, headers, *, committee="board", decision_ids=(), to=(), new=None, note=None, files=()):
    payload = {"committee_id": w[f"{committee}_id"], "to_entity_ids": list(to), "note": note}
    if new is not None:
        payload.update(mode="new", new_decision=new)
    else:
        payload.update(mode="existing", decision_ids=list(decision_ids))
    return await gov_client.post(
        ASG, data={"payload": json.dumps(payload)}, files=[("files", f) for f in files], headers=headers
    )


async def _sql(statement: str, **params):
    async with AsyncSessionLocal() as db:
        result = await db.execute(text(statement), params)
        await db.commit()
        return result


# ------------------------------------------------------------------ tests


async def test_module_disabled_returns_404(auth_headers) -> None:
    async with AsyncClient(transport=ASGITransport(app=_build_app()), base_url="http://test") as ac:
        assert (await ac.get(ASG, headers=auth_headers)).status_code == 404
        assert (await ac.get(f"{SHARES}/mine", headers=auth_headers)).status_code == 404


async def test_decision_dates_required_in_core_and_optional_with_module(
    client, gov_client, auth_headers, roles_by_name
) -> None:
    w = await _world(client, gov_client, auth_headers, roles_by_name)
    body = {"committee_id": w["board_id"], "title": "قرار بدون تاريخ", "classification": "final"}

    # الوحدة مفعلة: التاريخ اختياري (إنشاء، ونهاية فقط، ومسح بالتعديل).
    ok = await client.post("/api/v1/decisions", json=body, headers=w["board_chair"])
    assert ok.status_code == 201, ok.text
    assert ok.json()["start_date"] is None and ok.json()["end_date"] is None
    decision_id = ok.json()["decision_id"]
    dated = await client.patch(
        f"/api/v1/decisions/{decision_id}", json={"start_date": "2026-12-01", "end_date": "2026-12-31"}, headers=auth_headers
    )
    assert dated.status_code == 200 and dated.json()["end_date"] == "2026-12-31", dated.text
    # التعديل بالسوبر أدمن: رئيس اللجنة في قاعدة الاختبار ما عنده decisions.update (بالإنتاج من الشاشة).
    cleared = await client.patch(f"/api/v1/decisions/{decision_id}", json={"end_date": None}, headers=auth_headers)
    assert cleared.status_code == 200 and cleared.json()["end_date"] is None and cleared.json()["start_date"] == "2026-12-01"
    bad = await client.post(
        "/api/v1/decisions", json={**body, "start_date": "2026-12-10", "end_date": "2026-12-01"}, headers=w["board_chair"]
    )
    assert bad.status_code == 422
    me = (await client.get("/api/v1/users/me", headers=w["board_chair"])).json()
    assert me["feature_flags"]["decision_dates_optional"] is True

    # الوحدة موقوفة (بلا نقاط توسعة): التاريخ مطلوب كما في SRS.
    _unregister()
    required = await client.post("/api/v1/decisions", json=body, headers=w["board_chair"])
    assert required.status_code == 400 and "مطلوبان" in required.json()["detail"]
    no_clear = await client.patch(f"/api/v1/decisions/{decision_id}", json={"start_date": None}, headers=auth_headers)
    assert no_clear.status_code == 400
    assert (await client.get("/api/v1/users/me", headers=w["board_chair"])).json()["feature_flags"] == {}
    # بيانات قرار قديم بدون تاريخ ما تكسر القراءة (القرار معلّق، فيشوفه من يعدّل — السوبر أدمن هنا).
    assert (await client.get(f"/api/v1/decisions/{decision_id}", headers=auth_headers)).status_code == 200


async def test_secretary_creates_and_approves_with_module_grants(client, gov_client, auth_headers, roles_by_name) -> None:
    w = await _world(client, gov_client, auth_headers, roles_by_name)
    decision_id = await _decision(client, w, headers=w["board_sec"], title="قرار يصدره أمين السر")
    detail = await client.get(f"/api/v1/decisions/{decision_id}", headers=w["board_mem"])
    assert detail.status_code == 200 and detail.json()["status"] == "approved"
    # العضو العادي ما ينشئ.
    denied = await client.post(
        "/api/v1/decisions", json={"committee_id": w["board_id"], "title": "عضو", "classification": "final"}, headers=w["board_mem"]
    )
    assert denied.status_code == 403


async def test_options_and_meeting_decisions(client, gov_client, auth_headers, roles_by_name) -> None:
    w = await _world(client, gov_client, auth_headers, roles_by_name)
    meeting = await _sql(
        "INSERT INTO meetings (committee_id, title, scheduled_at, created_by, mode) "
        "VALUES (:c, 'اجتماع المجلس الأول', now(), :u, 'remote') RETURNING meeting_id",
        c=w["board_id"], u=w["board_chair_id"],
    )
    meeting_id = str(meeting.scalar())
    approved = await _decision(client, w, meeting_id=meeting_id, title="قرار معتمد من الاجتماع")
    await _sql(
        "INSERT INTO decisions (committee_id, meeting_id, title, classification, status, voting_opened_at, voting_closed_at, created_by) "
        "VALUES (:c, :m, 'قرار ينتظر الاعتماد', 'voting', 'voting', now(), now(), :u)",
        c=w["board_id"], m=meeting_id, u=w["board_chair_id"],
    )
    await _decision(client, w, title="قرار خارج الاجتماعات")

    options = (await gov_client.get(f"{ASG}/options", headers=w["board_sec"])).json()
    assert [o["committee_id"] for o in options] == [w["board_id"]]
    board = options[0]
    assert {t["entity_id"] for t in board["targets"]} == {w["invest"], w["ceo"], w["audit_dep"]}
    assert board["can_create_new"] is True and board["can_share"] is True
    assert (await gov_client.get(f"{ASG}/options", headers=w["board_mem"])).json() == []
    inv = (await gov_client.get(f"{ASG}/options", headers=w["inv_chair"])).json()
    assert {t["entity_id"] for t in inv[0]["targets"]} == {w["ceo"], w["board"]}

    groups = (await gov_client.get(f"{ASG}/meeting-decisions", headers=w["board_mem"])).json()
    assert len(groups) == 1 and groups[0]["meeting_id"] == meeting_id
    items = {i["title"]: i for i in groups[0]["decisions"]}
    assert set(items) == {"قرار معتمد من الاجتماع", "قرار ينتظر الاعتماد"}
    assert items["قرار معتمد من الاجتماع"]["selectable"] is True
    assert items["قرار ينتظر الاعتماد"]["selectable"] is False and items["قرار ينتظر الاعتماد"]["awaiting_approval"] is True
    assert items["قرار معتمد من الاجتماع"]["decision_id"] == approved
    # من خارج اللجنة ما يشوف قراراتها.
    assert (await gov_client.get(f"{ASG}/meeting-decisions", headers=w["inv_mem"])).json() == []


async def test_assign_existing_and_new(client, gov_client, auth_headers, roles_by_name) -> None:
    w = await _world(client, gov_client, auth_headers, roles_by_name)
    d1 = await _decision(client, w, title="قرار أول")
    d2 = await _decision(client, w, title="قرار ثاني")

    # قرارين × جهتين = 4 إسنادات، والمرفق نفسه في كلها.
    r = await _assign(
        gov_client, w, w["board_sec"], decision_ids=[d1, d2], to=[w["invest"], w["ceo"]], note="للتنفيذ",
        files=[("plan.pdf", b"%PDF-1 plan", "application/pdf")],
    )
    assert r.status_code == 201, r.text
    body = r.json()
    assert len(body["created"]) == 4 and body["skipped"] == 0
    assert all(a["attachments_count"] == 1 and a["note"] == "للتنفيذ" and a["status"] == "todo" for a in body["created"])
    assert {a["my_side"] for a in body["created"]} == {"outgoing"}
    # صفة المرسل في لجنته تنحفظ مع الإسناد وتظهر مع اسمه.
    assert {a["sender_role"] for a in body["created"]} == {"أمين السر"}
    assert all(a["sender"]["full_name"] for a in body["created"])

    # التكرار: الكل مكرر ⇐ 409، وجزء مكرر ⇐ يتخطى ويرجع العدد.
    dup = await _assign(gov_client, w, w["board_sec"], decision_ids=[d1], to=[w["invest"]])
    assert dup.status_code == 409
    partial = await _assign(gov_client, w, w["board_chair"], decision_ids=[d1], to=[w["invest"], w["audit_dep"]])
    assert partial.status_code == 201 and partial.json()["skipped"] == 1 and len(partial.json()["created"]) == 1

    # قرار جديد بدون تاريخ: ينحفظ نهائيًا معتمدًا في قائمة اللجنة ويُسند.
    new = await _assign(gov_client, w, w["board_chair"], new={"title": "قرار جديد من الإسناد"}, to=[w["ceo"]])
    assert new.status_code == 201, new.text
    new_id = new.json()["new_decision_id"]
    assert new.json()["created"][0]["sender_role"] == "رئيس اللجنة"
    core = await client.get(f"/api/v1/decisions/{new_id}", headers=w["board_mem"])
    assert core.status_code == 200 and core.json()["status"] == "approved" and core.json()["classification"] == "final"
    assert core.json()["start_date"] is None

    # الممنوع.
    pending = await client.post(
        "/api/v1/decisions", json={"committee_id": w["board_id"], "title": "معلّق", "classification": "final"}, headers=w["board_chair"]
    )
    no_pending = await _assign(gov_client, w, w["board_sec"], decision_ids=[pending.json()["decision_id"]], to=[w["ceo"]])
    assert no_pending.status_code == 400
    member = await _assign(gov_client, w, w["board_mem"], decision_ids=[d1], to=[w["ceo"]])
    assert member.status_code == 403
    other_committee = await _assign(gov_client, w, w["inv_sec"], committee="invest", decision_ids=[d1], to=[w["ceo"]])
    assert other_committee.status_code == 404
    no_route = await _assign(gov_client, w, w["inv_sec"], committee="invest", new={"title": "بدون مسار"}, to=[w["audit_dep"]])
    assert no_route.status_code == 400
    too_many = await _assign(
        gov_client, w, w["board_sec"], decision_ids=[d2], to=[w["audit_dep"]],
        files=[(f"f{i}.pdf", b"x", "application/pdf") for i in range(6)],
    )
    assert too_many.status_code == 400
    bad_payload = await gov_client.post(ASG, data={"payload": json.dumps({"committee_id": w["board_id"], "mode": "existing", "to_entity_ids": [w["ceo"]]})}, headers=w["board_sec"])
    assert bad_payload.status_code == 422
    # للأعلى عبر مسار موجود (لجنة المراجعة ← المجلس) مسموح.
    upward = await _assign(gov_client, w, w["inv_chair"], committee="invest", new={"title": "توصية للمجلس"}, to=[w["board"]])
    assert upward.status_code == 201, upward.text


async def test_inbox_links_before_anything_is_assigned(client, gov_client, auth_headers, roles_by_name) -> None:
    """
    رابطا "القرارات" و"المهام" يظهران للجهة المستلمة (مثل الرئيس التنفيذي) حتى قبل ما يوصلها
    شيء، ما دام لها مسار نشط يسمح بهذا النوع (طلب صاحبة المشروع 2026-12-08).
    """
    w = await _world(client, gov_client, auth_headers, roles_by_name)

    async def flags(who: str) -> dict:
        return (await client.get("/api/v1/users/me", headers=w[who])).json()["feature_flags"]

    assert (await flags("ceo_user"))["decisions_inbox"] is True
    assert (await flags("ceo_user"))["tasks_inbox"] is True
    assert (await flags("aud_staff"))["tasks_inbox"] is True  # موظف إدارة مستلمة
    outsider = await flags("outsider")
    assert outsider["decisions_inbox"] is False and outsider["tasks_inbox"] is False

    # مسارات الرئيس التنفيذي: القرارات بس ⇐ رابط المهام يختفي.
    routes = (await gov_client.get(f"{GOV}/routes", headers=auth_headers)).json()
    for rule in (r for r in routes if r["to_entity"]["entity_id"] == w["ceo"]):
        upd = await gov_client.patch(f"{GOV}/routes/{rule['rule_id']}", json={"allow_task": False}, headers=auth_headers)
        assert upd.status_code == 200, upd.text
    assert (await flags("ceo_user"))["decisions_inbox"] is True
    assert (await flags("ceo_user"))["tasks_inbox"] is False

    # كل مساراته موقفة ⇐ ولا رابط.
    for rule in (r for r in routes if r["to_entity"]["entity_id"] == w["ceo"]):
        await gov_client.patch(f"{GOV}/routes/{rule['rule_id']}", json={"is_active": False}, headers=auth_headers)
    assert (await flags("ceo_user"))["decisions_inbox"] is False


async def test_visibility_inbox_and_status(client, gov_client, auth_headers, roles_by_name, dept_respond_grant) -> None:
    w = await _world(client, gov_client, auth_headers, roles_by_name)
    d1 = await _decision(client, w)
    r = await _assign(gov_client, w, w["board_sec"], decision_ids=[d1], to=[w["invest"], w["ceo"], w["audit_dep"]])
    assert r.status_code == 201, r.text
    by_to = {a["to_entity"]["entity_id"]: a["assignment_id"] for a in r.json()["created"]}
    to_invest, to_ceo, to_dep = by_to[w["invest"]], by_to[w["ceo"]], by_to[w["audit_dep"]]

    # الوارد والصادر.
    ceo_in = (await gov_client.get(ASG, params={"side": "incoming"}, headers=w["ceo_user"])).json()
    assert [a["assignment_id"] for a in ceo_in] == [to_ceo] and ceo_in[0]["can_respond"] is True
    inv_mem = (await gov_client.get(ASG, headers=w["inv_mem"])).json()
    assert [a["assignment_id"] for a in inv_mem] == [to_invest] and inv_mem[0]["can_respond"] is False
    assert len((await gov_client.get(ASG, params={"side": "outgoing"}, headers=w["board_chair"])).json()) == 3
    assert (await gov_client.get(ASG, headers=w["board_mem"])).json() == []
    assert (await gov_client.get(ASG, headers=w["outsider"])).json() == []
    for headers in (w["outsider"], w["board_mem"], w["inv_mem"]):
        assert (await gov_client.get(f"{ASG}/{to_ceo}", headers=headers)).status_code == 404

    # رابط "القرارات" للي ما عنده صلاحية القرارات (الرئيس التنفيذي) — والغريب لا.
    assert (await client.get("/api/v1/users/me", headers=w["ceo_user"])).json()["feature_flags"]["decisions_inbox"] is True
    assert (await client.get("/api/v1/users/me", headers=w["aud_staff"])).json()["feature_flags"]["decisions_inbox"] is True
    assert (await client.get("/api/v1/users/me", headers=w["outsider"])).json()["feature_flags"]["decisions_inbox"] is False

    # الحالة: المسؤول في الجهة المستلمة فقط.
    status_url = lambda aid: f"{ASG}/{aid}/status"  # noqa: E731
    assert (await gov_client.patch(status_url(to_invest), json={"status": "in_progress"}, headers=w["inv_mem"])).status_code == 403
    assert (await gov_client.patch(status_url(to_invest), json={"status": "in_progress"}, headers=w["board_sec"])).status_code == 403
    done = await gov_client.patch(status_url(to_invest), json={"status": "completed"}, headers=w["inv_sec"])
    assert done.status_code == 200 and done.json()["status"] == "completed" and done.json()["completed_at"]
    reopened = await gov_client.patch(status_url(to_invest), json={"status": "in_progress"}, headers=w["inv_chair"])
    assert reopened.json()["completed_at"] is None
    assert (await gov_client.patch(status_url(to_ceo), json={"status": "on_hold"}, headers=w["ceo_user"])).status_code == 200
    assert (await gov_client.patch(status_url(to_ceo), json={"status": "done"}, headers=w["ceo_user"])).status_code == 422
    # الإدارة: مديرها (عنده الصلاحية) يتصرف، وموظفها يشوف بس.
    assert (await gov_client.get(f"{ASG}/{to_dep}", headers=w["aud_staff"])).status_code == 200
    assert (await gov_client.patch(status_url(to_dep), json={"status": "in_progress"}, headers=w["aud_staff"])).status_code == 403
    assert (await gov_client.patch(status_url(to_dep), json={"status": "in_progress"}, headers=w["aud_mgr"])).status_code == 200
    events = (await gov_client.get(f"{ASG}/{to_invest}", headers=w["board_sec"])).json()["events"]
    assert [e["event_type"] for e in events] == ["created", "status_changed", "status_changed"]


async def test_chat_attachments_and_ten_minute_edit(client, gov_client, auth_headers, roles_by_name) -> None:
    w = await _world(client, gov_client, auth_headers, roles_by_name)
    d1 = await _decision(client, w)
    r = await _assign(gov_client, w, w["board_sec"], decision_ids=[d1], to=[w["invest"]],
                      files=[("brief.pdf", b"%PDF brief", "application/pdf")])
    aid = r.json()["created"][0]["assignment_id"]
    replies = f"{ASG}/{aid}/replies"

    # الطرفين يردون، والعضو العادي في الجهة المستلمة لا.
    first = await gov_client.post(replies, data={"body": "تم الاستلام"}, headers=w["inv_sec"])
    assert first.status_code == 201, first.text
    assert (await gov_client.post(replies, data={"body": "شكرًا"}, headers=w["board_chair"])).status_code == 201
    assert (await gov_client.post(replies, data={"body": "أنا عضو"}, headers=w["inv_mem"])).status_code == 403
    assert (await gov_client.post(replies, data={"body": "   "}, headers=w["inv_sec"])).status_code == 400
    with_file = await gov_client.post(
        replies, files=[("files", ("report.xlsx", b"PK report", "application/vnd.ms-excel"))], headers=w["inv_sec"]
    )
    assert with_file.status_code == 201, with_file.text
    detail = with_file.json()
    assert [rep["author_side"] for rep in detail["replies"]] == ["incoming", "outgoing", "incoming"]
    file_reply = detail["replies"][2]
    assert file_reply["body"] is None and file_reply["attachments"][0]["file_name"] == "report.xlsx"
    assert file_reply["can_edit"] is True and file_reply["editable_until"]

    # التنزيل: مرفق الإسناد ومرفق الرد للي يشوف (حتى العضو)، والغريب 404.
    att = detail["attachments"][0]["attachment_id"]
    got = await gov_client.get(f"{ASG}/{aid}/attachments/{att}/download", headers=w["inv_mem"])
    assert got.status_code == 200 and got.content == b"%PDF brief"
    assert (await gov_client.get(f"{ASG}/{aid}/attachments/{att}/download", headers=w["outsider"])).status_code == 404

    # تعديل وحذف خلال 10 دقائق — صاحب الرد فقط.
    reply_id = detail["replies"][0]["reply_id"]
    assert (await gov_client.patch(f"{replies}/{reply_id}", json={"body": "تعديل غيري"}, headers=w["inv_chair"])).status_code == 403
    edited = await gov_client.patch(f"{replies}/{reply_id}", json={"body": "تم الاستلام والبدء"}, headers=w["inv_sec"])
    assert edited.status_code == 200, edited.text
    rep = edited.json()["replies"][0]
    assert rep["body"] == "تم الاستلام والبدء" and rep["is_edited"] is True
    assert all("old_body" not in e["details"] for e in edited.json()["events"])
    # تفريغ نص رد بدون مرفق ⇐ مرفوض، ومع مرفق ⇐ مقبول.
    assert (await gov_client.patch(f"{replies}/{reply_id}", json={"body": ""}, headers=w["inv_sec"])).status_code == 400

    file_reply_id = file_reply["reply_id"]
    file_att = file_reply["attachments"][0]["attachment_id"]
    deleted = await gov_client.delete(f"{replies}/{file_reply_id}", headers=w["inv_sec"])
    assert deleted.status_code == 200, deleted.text
    gone = next(x for x in deleted.json()["replies"] if x["reply_id"] == file_reply_id)
    assert gone["is_deleted"] is True and gone["body"] is None and gone["attachments"] == [] and gone["can_edit"] is False
    assert deleted.json()["replies_count"] == 2
    assert (await gov_client.get(f"{ASG}/{aid}/attachments/{file_att}/download", headers=w["board_sec"])).status_code == 404
    assert (await gov_client.patch(f"{replies}/{file_reply_id}", json={"body": "رجوع"}, headers=w["inv_sec"])).status_code == 400

    # بعد 10 دقائق: ما يتعدّل ولا ينحذف.
    old = await _sql(
        "INSERT INTO gov_decision_assignment_replies (assignment_id, body, author_id, created_at) "
        "SELECT :a, 'رد قديم', u.user_id, now() - interval '11 minutes' FROM users u WHERE u.username = 'inv_sec' RETURNING reply_id",
        a=aid,
    )
    old_id = str(old.scalar())
    late_edit = await gov_client.patch(f"{replies}/{old_id}", json={"body": "متأخر"}, headers=w["inv_sec"])
    assert late_edit.status_code == 400 and "10" in late_edit.json()["detail"]
    assert (await gov_client.delete(f"{replies}/{old_id}", headers=w["inv_sec"])).status_code == 400
    late = next(x for x in (await gov_client.get(f"{ASG}/{aid}", headers=w["inv_sec"])).json()["replies"] if x["reply_id"] == old_id)
    assert late["can_edit"] is False and late["editable_until"] is None
    # رد من إسناد ثاني ما ينعدّل عبر هذا الإسناد.
    assert (await gov_client.patch(f"{ASG}/{uuid.uuid4()}/replies/{reply_id}", json={"body": "x"}, headers=w["inv_sec"])).status_code == 404


async def test_share_and_decision_panel(client, gov_client, auth_headers, roles_by_name) -> None:
    w = await _world(client, gov_client, auth_headers, roles_by_name)
    d1 = await _decision(client, w)

    panel = (await gov_client.get(f"{GOV}/decision-panel/{d1}", headers=w["board_sec"])).json()
    assert panel["can_assign"] is True and panel["can_share"] is True
    assert {t["entity_id"] for t in panel["targets"]} == {w["invest"], w["ceo"], w["audit_dep"]}
    member_ids = {m["user_id"] for m in panel["members"]}
    assert w["board_mem_id"] in member_ids and w["board_chair_id"] in member_ids and w["board_sec_id"] not in member_ids
    empty = (await gov_client.get(f"{GOV}/decision-panel/{d1}", headers=w["board_mem"])).json()
    assert empty == {
        "decision_id": None, "decision_title": None, "committee_id": None,
        "can_assign": False, "can_share": False, "targets": [], "members": [], "assignments": [], "shared_with": [],
    }
    assert panel["decision_id"] == d1 and panel["committee_id"] == w["board_id"] and panel["decision_title"]

    one = await gov_client.post(SHARES, json={"decision_id": d1, "user_ids": [w["board_mem_id"]]}, headers=w["board_sec"])
    assert one.status_code == 201 and one.json() == {"shared": 1, "skipped": 0}, one.text
    mine = (await gov_client.get(f"{SHARES}/mine", headers=w["board_mem"])).json()
    assert [s["decision"]["decision_id"] for s in mine] == [d1]
    assert (await client.get("/api/v1/users/me", headers=w["board_mem"])).json()["feature_flags"]["decisions_inbox"] is True
    again = await gov_client.post(SHARES, json={"decision_id": d1, "user_ids": [w["board_mem_id"]]}, headers=w["board_sec"])
    assert again.status_code == 409
    everyone = await gov_client.post(SHARES, json={"decision_id": d1, "all_members": True}, headers=w["board_sec"])
    assert everyone.status_code == 201 and everyone.json() == {"shared": 1, "skipped": 1}, everyone.text  # الرئيس فقط جديد
    stranger = await gov_client.post(SHARES, json={"decision_id": d1, "user_ids": [w["inv_mem_id"]]}, headers=w["board_chair"])
    assert stranger.status_code == 400
    assert (await gov_client.post(SHARES, json={"decision_id": d1, "all_members": True}, headers=w["board_mem"])).status_code == 403
    assert (await gov_client.post(SHARES, json={"decision_id": d1}, headers=w["board_sec"])).status_code == 422

    pending = await client.post(
        "/api/v1/decisions", json={"committee_id": w["board_id"], "title": "معلّق", "classification": "final"}, headers=w["board_chair"]
    )
    no_pending = await gov_client.post(
        SHARES, json={"decision_id": pending.json()["decision_id"], "all_members": True}, headers=w["board_sec"]
    )
    assert no_pending.status_code == 400

    after = (await gov_client.get(f"{GOV}/decision-panel/{d1}", headers=w["board_sec"])).json()
    assert {m["user_id"] for m in after["shared_with"]} == {w["board_mem_id"], w["board_chair_id"]}
    assert after["can_share"] is False  # كل الأعضاء (غير الأمين نفسه) عُمّم لهم
    # الرئيس يشوف الأمين (اللي عمّم) لسا ما انعمّم له، فيقدر يعمّم له.
    assert (await gov_client.get(f"{GOV}/decision-panel/{d1}", headers=w["board_chair"])).json()["can_share"] is True

    await _assign(gov_client, w, w["board_sec"], decision_ids=[d1], to=[w["ceo"]])
    after_assign = (await gov_client.get(f"{GOV}/decision-panel/{d1}", headers=w["board_chair"])).json()
    assert [a["to_entity"]["entity_id"] for a in after_assign["assignments"]] == [w["ceo"]]
    assert w["ceo"] not in {t["entity_id"] for t in after_assign["targets"]}


async def test_roles_screen_round_trip_when_module_disabled(client, auth_headers, roles_by_name) -> None:
    """
    g0004 تمنح الرئيس صلاحيات الوحدة. لو الوحدة موقفة، تفاصيل الدور ما تعرضها، وحفظ الدور
    بنفس ما رجع ينجح (كان يرجع 400 "صلاحيات غير معروفة")، وربطها يبقى محفوظًا.
    """
    chair_role = roles_by_name["رئيس اللجنة"]
    detail = await client.get(f"/api/v1/roles/{chair_role}", headers=auth_headers)
    assert detail.status_code == 200, detail.text
    codes = [p["code"] for p in detail.json()["permissions"]]
    assert not [c for c in codes if c.startswith("gov.")]
    saved = await client.patch(
        f"/api/v1/roles/{chair_role}",
        json={"permission_codes": codes, "permission_scopes": {p["code"]: p["scope"] for p in detail.json()["permissions"]}},
        headers=auth_headers,
    )
    assert saved.status_code == 200, saved.text
    kept = await _sql(
        "SELECT count(*) FROM role_permissions rp JOIN permissions p USING (permission_id) "
        "WHERE rp.role_id = :r AND p.code LIKE 'gov.decisions.%'",
        r=chair_role,
    )
    assert kept.scalar() == 3


async def test_non_governance_committee_stays_normal(client, gov_client, auth_headers, roles_by_name) -> None:
    """
    طلب صاحبة المشروع 2026-12-15: حتى والوحدة شغّالة، اللجنة اللي مو معرّفة كجهة تبقى عادية —
    رئيسها ما يطلع له إسناد ولا تعميم ولا تبويب "قرارات الاجتماعات" (مثل د. عبدالعزيز،
    رئيس لجنة تقييم الفرص والعروض). لجان الحوكمة ما تتأثر.
    """
    w = await _world(client, gov_client, auth_headers, roles_by_name)
    khalifa = await _create_user_with_role(client, auth_headers, roles_by_name, username="khalifa", role_name="admin")
    kh_mem = await _create_user_with_role(client, auth_headers, roles_by_name, username="kh_mem", role_name="admin")
    office = await _create_user_with_role(
        client, auth_headers, roles_by_name, username="office_kh", role_name="executive_office_manager"
    )
    payload = _permanent_payload(khalifa[1], name="لجنة تقييم الفرص والعروض")
    payload["proposed_member_ids"] = [khalifa[1], kh_mem[1]]
    created = await client.post("/api/v1/committee-requests", json=payload, headers=auth_headers)
    assert created.status_code == 201, created.text
    other_id = await _approve(client, {"office_headers": office[0], "admin_headers": auth_headers}, created.json()["request_id"])
    kh = await _login(client, "khalifa")
    decision_id = await _decision(client, {**w, "other_id": other_id, "inv_chair": kh}, committee="other", title="قرار لجنة عادية")

    async def flags(headers) -> dict:
        return (await client.get("/api/v1/users/me", headers=headers)).json()["feature_flags"]

    kh_flags = await flags(kh)
    assert kh_flags["governance_member"] is False and kh_flags["decisions_inbox"] is False
    assert (await gov_client.get(f"{ASG}/options", headers=kh)).json() == []
    panel = (await gov_client.get(f"{GOV}/decision-panel/{decision_id}", headers=kh)).json()
    assert panel["can_share"] is False and panel["can_assign"] is False
    shared = await gov_client.post(SHARES, json={"decision_id": decision_id, "all_members": True, "user_ids": []}, headers=kh)
    assert shared.status_code == 403, shared.text

    # لجان الحوكمة زي ما هي: رئيس المجلس يعمّم، وعضو المجلس العادي من هيكل الحوكمة.
    assert (await flags(w["board_chair"]))["governance_member"] is True
    assert (await flags(w["board_mem"]))["governance_member"] is True
    assert (await flags(w["outsider"]))["governance_member"] is False
    board_decision = await _decision(client, w)
    board_panel = (await gov_client.get(f"{GOV}/decision-panel/{board_decision}", headers=w["board_chair"])).json()
    assert board_panel["can_share"] is True and board_panel["can_assign"] is True


async def test_direct_attachment_without_reply(client, gov_client, auth_headers, roles_by_name) -> None:
    """
    طلب لجين 2026-12-08 (بلاغ): كانت المرفقات تُرفع فقط عند الإسناد أو داخل رد —
    بلا طريقة لإرفاق ملف مباشر بعدها دون كتابة رد. إضافة POST .../attachments:
    متاح لطرفي الإسناد (المُسنِد والمسؤول بالجهة المستلمة)، لا للعضو العادي.
    يُخزَّن بلا reply_id فيظهر ضمن "المرفقات" لا "المحادثة".
    """
    w = await _world(client, gov_client, auth_headers, roles_by_name)
    d1 = await _decision(client, w)
    r = await _assign(gov_client, w, w["board_sec"], decision_ids=[d1], to=[w["invest"]])
    aid = r.json()["created"][0]["assignment_id"]
    url = f"{ASG}/{aid}/attachments"

    # عضو عادي بالجهة المستلمة: ممنوع.
    denied = await gov_client.post(url, files=[("file", ("x.pdf", b"x", "application/pdf"))], headers=w["inv_mem"])
    assert denied.status_code == 403, denied.text

    # المسؤول بالجهة المستلمة (أمين سرها): مسموح، بلا رد بالمحادثة.
    mine = await gov_client.post(
        url, files=[("file", ("مرفق.xlsx", b"PK data", "application/vnd.ms-excel"))], headers=w["inv_sec"]
    )
    assert mine.status_code == 201, mine.text
    detail = mine.json()
    assert detail["replies"] == []
    assert detail["attachments"][0]["file_name"] == "مرفق.xlsx"

    # المُسنِد (رئيس مجلسه): مسموح كذلك.
    theirs = await gov_client.post(
        url, files=[("file", ("ثاني.pdf", b"%PDF y", "application/pdf"))], headers=w["board_chair"]
    )
    assert theirs.status_code == 201, theirs.text
    assert len(theirs.json()["attachments"]) == 2

    # غريب عن الإسناد: 404 (لا يُرى أصلًا).
    assert (
        await gov_client.post(url, files=[("file", ("z.pdf", b"z", "application/pdf"))], headers=w["outsider"])
    ).status_code == 404
