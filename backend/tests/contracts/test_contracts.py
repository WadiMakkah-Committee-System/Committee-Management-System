"""
اختبارات وحدة العقود — دورة العقد والصلاحيات بنطاقاتها (الخطة 5).

تنبيه أمان: تعمل فقط على قاعدة محلية (حماية conftest.py)، وتحتاج تطبيق
app/modules/contracts/migrations/c0001_contracts.sql عليها.

الإدارات: "أم" وتحتها "فرع"، و"أخرى" مستقلة عنهما.
"""

import asyncio
import uuid
from collections.abc import Awaitable, Callable

import pytest
import pytest_asyncio
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient, Response
from sqlalchemy import text

from app.api.v1.router import api_router
from app.core.modules import registry
from app.core.security import hash_password
from app.db.session import AsyncSessionLocal
from app.models.user import User
from app.models.user_role import UserRole
from app.modules.contracts.api import router as contracts_router

URL = "/api/v1/contracts"
STAMP = "2026-12-21T08:00:00.000Z"
PARENT, CHILD, OTHER = (uuid.uuid4() for _ in range(3))

ACCESS, CREATE, REVIEW, MANAGE = ("contracts.access", "contracts.create", "contracts.review", "contracts.manage")

Headers = dict[str, str]
MakeUser = Callable[..., Awaitable[Headers]]


def _build_app() -> FastAPI:
    app = FastAPI()
    app.include_router(api_router)
    app.include_router(contracts_router, prefix="/api/v1")
    return app


@pytest_asyncio.fixture
async def api(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr(registry, "ENABLED_MODULES", frozenset({"contracts"}))
    async with AsyncClient(transport=ASGITransport(app=_build_app()), base_url="http://test") as ac:
        yield ac


@pytest_asyncio.fixture
async def make_user(api: AsyncClient, auth_headers: Headers) -> MakeUser:
    """ينشئ مستخدمًا بدور مخصص فيه الصلاحيات بنطاقاتها، ويسجّل دخوله."""
    async with AsyncSessionLocal() as db:
        await db.execute(
            text("INSERT INTO departments (dep_id, name, parent_dep_id) VALUES (:p, 'أم', NULL), (:o, 'أخرى', NULL)"),
            {"p": PARENT, "o": OTHER},
        )
        await db.execute(
            text("INSERT INTO departments (dep_id, name, parent_dep_id) VALUES (:c, 'فرع', :p)"),
            {"c": CHILD, "p": PARENT},
        )
        await db.commit()

    async def _make(name: str, dep_id: uuid.UUID | None, **scopes: str) -> Headers:
        codes = {f"contracts.{key}": scope for key, scope in scopes.items()}
        role = await api.post(
            "/api/v1/roles",
            json={"name": f"دور {name}", "permission_codes": list(codes), "permission_scopes": codes},
            headers=auth_headers,
        )
        assert role.status_code == 201, role.text
        role_id = uuid.UUID(role.json()["role_id"])
        async with AsyncSessionLocal() as db:
            user = User(
                first_name="أ", middle_name="ب", last_name="ج", username=name, email=f"{name}@example.com",
                password_hash=hash_password("StrongPass1"), role_id=role_id, dep_id=dep_id, must_change_password=False,
            )
            db.add(user)
            await db.flush()
            db.add(UserRole(user_id=user.user_id, role_id=role_id))
            await db.commit()
        login = await api.post("/api/v1/auth/login", json={"username": name, "password": "StrongPass1"})
        assert login.status_code == 200, login.text
        return {"Authorization": f"Bearer {login.json()['access_token']}"}

    return _make


def _clause(key: str, order: int, **extra) -> dict:
    return {
        "id": key, "definitionId": key, "title": f"بند {key}", "kind": "editable", "text": "نص", "originalText": "نص",
        "selectedAlternativeId": None, "order": order, "updatedAt": STAMP, **extra,
    }


PARTY = {"name": "", "representative": "", "address": ""}


def _supply(title: str = "عقد توريد", **extra) -> dict:
    return {
        "title": title, "subject": "", "organization": PARTY, "supplier": {**PARTY, "crNumber": ""},
        "items": [], "payments": [], "deliveryLocation": "", "amount": None,
        "mof": {
            "templateId": "mof-supply", "version": "v1", "sourceHash": "h", "values": {"a": "قيمة"},
            "confirmed": [], "omitted": {},
        },
        **extra,
    }


def _lease() -> dict:
    sections = ("premises", "term", "rent", "tax", "deposit", "maintenance", "use", "renewal", "termination")
    return {
        "kind": "lease", "title": "إيجار", "organization": PARTY, "charges": [],
        "counterparty": {**PARTY, "idNumber": "", "crNumber": ""}, "payment": {"manualInstallments": []},
        "details": {"type": "office"}, **{name: {} for name in sections},
    }


def _content(title: str = "عقد توريد", **extra) -> dict:
    return {
        "template": {"templateId": "mof-supply", "version": "v1", "categoryId": "supply"},
        "data": _supply(title),
        "clauses": [_clause("s1", 0), _clause("s2", 1)],
        "findings": [],
        "reviews": [],
        **extra,
    }


async def _save(api: AsyncClient, headers: Headers, contract_id: str, content: dict, version: int) -> Response:
    return await api.put(f"{URL}/{contract_id}", json={"contract": content, "version": version}, headers=headers)


async def _new(api: AsyncClient, headers: Headers, content: dict | None = None) -> str:
    contract_id = str(uuid.uuid4())
    created = await _save(api, headers, contract_id, content or _content(), 0)
    assert created.status_code == 200, created.text
    return contract_id


async def _post(api: AsyncClient, headers: Headers, contract_id: str, action: str, version: int, **body) -> Response:
    return await api.post(f"{URL}/{contract_id}/{action}", json={"version": version, **body}, headers=headers)


async def _submitted(api: AsyncClient, headers: Headers, content: dict | None = None) -> str:
    """عقد قيد المراجعة، إصداره 2."""
    contract_id = await _new(api, headers, content)
    sent = await _post(api, headers, contract_id, "submit", 1)
    assert sent.status_code == 200, sent.text
    return contract_id


async def _ids(api: AsyncClient, headers: Headers) -> set[str]:
    listed = await api.get(URL, headers=headers)
    assert listed.status_code == 200, listed.text
    return {row["contract"]["id"] for row in listed.json()}


# ---------------------------------------------------------------------
# الوحدة والدخول
# ---------------------------------------------------------------------


async def test_disabled_module_returns_404(auth_headers: Headers) -> None:
    async with AsyncClient(transport=ASGITransport(app=_build_app()), base_url="http://test") as ac:
        assert (await ac.get(URL, headers=auth_headers)).status_code == 404


async def test_login_and_access_permission_are_required(api: AsyncClient, make_user: MakeUser) -> None:
    assert (await api.get(URL)).status_code == 401
    no_access = await make_user("no_access", PARENT, create="all", review="all", manage="all")
    assert (await api.get(URL, headers=no_access)).status_code == 403
    assert (await _save(api, no_access, str(uuid.uuid4()), _content(), 0)).status_code == 403

    only_access = await make_user("only_access", PARENT, access="all")
    assert await _ids(api, only_access) == set()
    assert (await _save(api, only_access, str(uuid.uuid4()), _content(), 0)).status_code == 403


async def test_permissions_show_as_active_in_the_catalogue(api: AsyncClient, auth_headers: Headers) -> None:
    catalogue = (await api.get("/api/v1/permissions", headers=auth_headers)).json()
    ours = {p["code"]: p for p in catalogue if p["category"] == "contracts"}
    assert set(ours) == {ACCESS, CREATE, REVIEW, MANAGE}
    assert all(p["is_enforced"] for p in ours.values())


# ---------------------------------------------------------------------
# الحفظ وشكل البيانات
# ---------------------------------------------------------------------


async def test_create_returns_the_shape_the_frontend_expects(api: AsyncClient, make_user: MakeUser) -> None:
    owner = await make_user("owner", PARENT, access="all", create="own")
    contract_id = str(uuid.uuid4())
    content = _content(
        clauses=[
            _clause("s1", 0),
            {**_clause("x1", 1), "kind": "custom", "definitionId": None, "afterClauseId": "s1"},
        ],
        findings=[{"id": "f1", "priority": "low", "status": "open"}],
        # حقول يملكها الخادم: تُتجاهل.
        status="approved_demo", reference="HACK-1", decisions=[{"id": "d"}], submissionRound=9,
    )
    content["clauses"][0]["reviewerEdit"] = {"text": "مزوّر", "previous": "", "at": STAMP, "round": 1}
    record = (await _save(api, owner, contract_id, content, 0)).json()

    contract = record["contract"]
    assert record["version"] == 1
    assert record["can"] == {"edit": True, "review": False}
    assert [a["type"] for a in record["activity"]] == ["created"]
    assert contract["id"] == contract_id
    assert contract["reference"].startswith("SUP-") and len(contract["reference"].split("-")[2]) == 5
    assert contract["status"] == "draft"
    assert contract["submissionRound"] == 0
    assert "submittedAt" not in contract
    assert contract["comments"] == contract["decisions"] == contract["snapshots"] == []
    assert contract["template"] == content["template"]
    assert contract["data"] == content["data"]
    assert contract["findings"] == content["findings"]
    assert contract["clauses"] == [
        _clause("s1", 0),
        {
            "id": "x1", "title": "بند x1", "kind": "custom", "text": "نص", "originalText": "نص",
            "selectedAlternativeId": None, "order": 1, "afterClauseId": "s1", "updatedAt": STAMP,
        },
    ]
    assert (await api.get(f"{URL}/{contract_id}", headers=owner)).json() == record

    lease = _content(template={"templateId": "lease-office", "version": "0.1", "categoryId": "lease"}, data=_lease())
    lease_id = await _new(api, owner, lease)
    saved = (await api.get(f"{URL}/{lease_id}", headers=owner)).json()
    assert saved["contract"]["reference"].startswith("LSE-")


async def test_save_updates_content_and_rejects_an_old_version(api: AsyncClient, make_user: MakeUser) -> None:
    owner = await make_user("owner", PARENT, access="all", create="own")
    contract_id = await _new(api, owner)
    changed = _content("عنوان جديد", clauses=[_clause("s2", 0, text="معدّل"), _clause("s3", 1)])
    saved = (await _save(api, owner, contract_id, changed, 1)).json()
    assert saved["version"] == 2
    assert saved["contract"]["data"]["title"] == "عنوان جديد"
    assert [(c["id"], c["text"]) for c in saved["contract"]["clauses"]] == [("s2", "معدّل"), ("s3", "نص")]

    stale = await _save(api, owner, contract_id, _content("قديم"), 1)
    assert stale.status_code == 409
    again = await _save(api, owner, contract_id, _content("مكرر"), 0)
    assert again.status_code == 409
    assert (await _save(api, owner, str(uuid.uuid4()), _content(), 3)).status_code == 404

    # حفظ متكرر خلال دقائق = سطر واحد في السجل.
    record = (await _save(api, owner, contract_id, _content(), 2)).json()
    assert [a["type"] for a in record["activity"]] == ["created", "data_updated"]


async def test_two_saves_at_once_keep_only_one(api: AsyncClient, make_user: MakeUser) -> None:
    owner = await make_user("owner", PARENT, access="all", create="own")
    contract_id = await _new(api, owner)
    results = await asyncio.gather(*(_save(api, owner, contract_id, _content(f"نسخة {i}"), 1) for i in range(4)))
    assert sorted(r.status_code for r in results) == [200, 409, 409, 409]
    new_id = str(uuid.uuid4())
    results = await asyncio.gather(*(_save(api, owner, new_id, _content(), 0) for _ in range(4)))
    assert sorted(r.status_code for r in results) == [200, 409, 409, 409]


@pytest.mark.parametrize(
    "broken",
    [
        {"clauses": [_clause("s1", 0), _clause("s1", 1)]},
        {"clauses": [_clause("s1", 0, kind="other")]},
        {"clauses": [_clause("s1", 0, text="x" * 50_001)]},
        {"clauses": [_clause("s1", 0, updatedAt="أمس")]},
        {"data": _supply("رمز\x00تالف")},
        {"data": _supply("x" * 2_000_001)},
        {"data": []},
        {"data": {"title": "ناقص"}},
        {"data": _supply(supplier=None)},
        {"data": _supply(items=[None])},
        {"data": _supply(mof={"values": {}})},
        {"data": _lease()},
        {"findings": ["نص"]},
        {"template": {"templateId": "t", "version": "v", "categoryId": "غير معروف"}},
    ],
)
async def test_bad_content_is_rejected(api: AsyncClient, make_user: MakeUser, broken: dict) -> None:
    owner = await make_user("owner", PARENT, access="all", create="own")
    assert (await _save(api, owner, str(uuid.uuid4()), _content(**broken), 0)).status_code == 422
    assert await _ids(api, owner) == set()


async def test_only_drafts_can_be_deleted(api: AsyncClient, make_user: MakeUser) -> None:
    owner = await make_user("owner", PARENT, access="all", create="own")
    draft = await _new(api, owner)
    assert (await api.delete(f"{URL}/{draft}?version=9", headers=owner)).status_code == 409
    assert (await api.delete(f"{URL}/{draft}?version=1", headers=owner)).status_code == 204
    assert (await api.get(f"{URL}/{draft}", headers=owner)).status_code == 404
    sent = await _submitted(api, owner)
    assert (await api.delete(f"{URL}/{sent}?version=2", headers=owner)).status_code == 409


# ---------------------------------------------------------------------
# دورة المراجعة
# ---------------------------------------------------------------------


async def test_full_cycle(api: AsyncClient, make_user: MakeUser) -> None:
    owner = await make_user("owner", PARENT, access="all", create="own")
    reviewer = await make_user("reviewer", OTHER, access="all", review="all")
    contract_id = await _new(api, owner)

    sent = (await _post(api, owner, contract_id, "submit", 1)).json()
    assert sent["contract"]["status"] == "under_review"
    assert sent["contract"]["submissionRound"] == 1
    assert sent["contract"]["submittedAt"]
    assert [(s["reason"], s["round"], s["status"]) for s in sent["contract"]["snapshots"]] == [
        ("submitted", 1, "under_review")
    ]
    # أثناء المراجعة لا يحفظ الموظف ولا يرفع مرة ثانية.
    assert (await _save(api, owner, contract_id, _content(), 2)).status_code == 409
    assert (await _post(api, owner, contract_id, "submit", 2)).status_code == 409

    # المراجع: لا إعادة بلا سبب، ثم ملاحظة، ثم إعادة بلا سبب مكتوب.
    assert (await _post(api, reviewer, contract_id, "return", 2)).status_code == 400
    assert (await _post(api, reviewer, contract_id, "return", 2, reason="   ")).status_code == 400
    missing = await _post(api, reviewer, contract_id, "comments", 2, scope="clause", clauseId="لا يوجد", text="م")
    assert missing.status_code == 400
    assert (await _post(api, reviewer, contract_id, "comments", 2, scope="clause", text="م")).status_code == 422
    assert (await _post(api, reviewer, contract_id, "comments", 2, scope="contract", text="  ")).status_code == 422
    noted = (await _post(api, reviewer, contract_id, "comments", 2, scope="clause", clauseId="s1", text=" عدّل ")).json()
    comment = noted["contract"]["comments"][0]
    assert (comment["text"], comment["clauseId"], comment["status"], comment["round"], comment["replies"]) == (
        "عدّل", "s1", "open", 1, [],
    )
    returned = (await _post(api, reviewer, contract_id, "return", 3)).json()
    assert returned["contract"]["status"] == "returned"
    assert returned["contract"]["decisions"][0]["kind"] == "returned"

    # الموظف: يرد، ويعلّم الملاحظة كمعالجة ثم يعيد فتحها، ويعدّل، ويرفع.
    comment_url = f"{URL}/{contract_id}/comments/{comment['id']}"
    replied = (await api.post(f"{comment_url}/replies", json={"version": 4, "text": "تم"}, headers=owner)).json()
    assert [r["text"] for r in replied["contract"]["comments"][0]["replies"]] == ["تم"]
    done = (await api.patch(comment_url, json={"version": 5, "addressed": True}, headers=owner)).json()
    assert done["contract"]["comments"][0]["status"] == "addressed"
    assert done["contract"]["comments"][0]["addressedAt"]
    reopened = (await api.patch(comment_url, json={"version": 6, "addressed": False}, headers=owner)).json()
    assert reopened["contract"]["comments"][0]["status"] == "open"
    assert "addressedAt" not in reopened["contract"]["comments"][0]
    unknown = f"{URL}/{contract_id}/comments/{uuid.uuid4()}"
    assert (await api.patch(unknown, json={"version": 7, "addressed": True}, headers=owner)).status_code == 404
    assert (await _save(api, owner, contract_id, _content("معدّل"), 7)).status_code == 200
    assert (await _post(api, owner, contract_id, "submit", 8)).json()["contract"]["submissionRound"] == 2

    # ملاحظة الجولة الأولى المفتوحة لا تكفي لإعادة الجولة الثانية.
    assert (await _post(api, reviewer, contract_id, "return", 9)).status_code == 400

    approved = (await _post(api, reviewer, contract_id, "approve", 9)).json()
    assert approved["contract"]["status"] == "approved_demo"
    assert [d["kind"] for d in approved["contract"]["decisions"]] == ["returned", "approved_demo"]
    snapshots = approved["contract"]["snapshots"]
    assert [(s["reason"], s["round"]) for s in snapshots] == [("submitted", 1), ("submitted", 2), ("approved_demo", 2)]
    assert [s["data"]["title"] for s in snapshots] == ["عقد توريد", "معدّل", "معدّل"]
    assert [a["type"] for a in approved["activity"]] == [
        "created", "submitted", "reviewer_comment", "decision_returned", "employee_reply", "comment_addressed",
        "comment_addressed", "data_updated", "resubmitted", "decision_approved",
    ]

    # المعتمد نهائي.
    assert (await _save(api, owner, contract_id, _content(), 10)).status_code == 409
    assert (await _post(api, owner, contract_id, "submit", 10)).status_code == 409
    assert (await _post(api, reviewer, contract_id, "return", 10, reason="رجوع")).status_code == 409
    late = await _post(api, reviewer, contract_id, "comments", 10, scope="contract", text="متأخرة")
    assert late.status_code == 409


async def test_submit_needs_a_title(api: AsyncClient, make_user: MakeUser) -> None:
    owner = await make_user("owner", PARENT, access="all", create="own")
    reviewer = await make_user("reviewer", PARENT, access="all", review="all")
    contract_id = await _new(api, owner, _content("  "))
    assert (await _post(api, owner, contract_id, "submit", 1)).status_code == 400

    # بعد الإعادة: تفريغ العنوان يُحفظ، لكن الرفع يُرفض.
    contract_id = await _submitted(api, owner)
    assert (await _post(api, reviewer, contract_id, "return", 2, reason="س")).status_code == 200
    blank = await _save(api, owner, contract_id, _content(""), 3)
    assert blank.status_code == 200, blank.text
    assert blank.json()["contract"]["data"]["title"] == ""
    assert (await _post(api, owner, contract_id, "submit", 4)).status_code == 400


async def test_approval_needs_acknowledgement_of_high_findings(api: AsyncClient, make_user: MakeUser) -> None:
    owner = await make_user("owner", PARENT, access="all", create="own")
    reviewer = await make_user("reviewer", PARENT, access="all", review="all")
    findings = [
        {"id": "1", "priority": "high", "status": "open"},
        {"id": "2", "priority": "high", "status": "stale"},
        {"id": "3", "priority": "high", "status": "accepted"},
        {"id": "4", "priority": "low", "status": "open"},
    ]
    contract_id = await _submitted(api, owner, _content(findings=findings))
    assert (await _post(api, reviewer, contract_id, "approve", 2)).status_code == 400
    approved = await _post(api, reviewer, contract_id, "approve", 2, acknowledged=True)
    assert approved.json()["contract"]["decisions"][0]["acknowledgedHighFindings"] == 2


async def test_reviewer_edit_is_owned_by_the_reviewer(api: AsyncClient, make_user: MakeUser) -> None:
    owner = await make_user("owner", PARENT, access="all", create="own")
    reviewer = await make_user("reviewer", PARENT, access="all", review="all")
    contract_id = await _submitted(api, owner)

    async def edit(headers: Headers, version: int, new_text: str | None, previous: str = "", key: str = "s1") -> Response:
        return await api.put(
            f"{URL}/{contract_id}/clauses/{key}/reviewer-edit",
            json={"version": version, "text": new_text, "previous": previous},
            headers=headers,
        )

    assert (await edit(owner, 2, "نص الموظف")).status_code == 403
    assert (await edit(reviewer, 2, "نص", key="none")).status_code == 400
    assert (await edit(reviewer, 2, None)).status_code == 400
    assert (await edit(reviewer, 2, "الأول", "الأصل")).status_code == 200
    second = (await edit(reviewer, 3, "الثاني", "الأول")).json()
    saved = second["contract"]["clauses"][0]["reviewerEdit"]
    assert (saved["text"], saved["previous"], saved["round"]) == ("الثاني", "الأصل", 1)
    assert second["contract"]["clauses"][0]["text"] == "نص"

    assert (await _post(api, reviewer, contract_id, "return", 4, reason="راجع")).status_code == 200
    assert (await edit(reviewer, 5, "بعد الإعادة")).status_code == 409
    # حفظ الموظف لا يغيّر تعديل المراجع، ولا يحذف بنده.
    forged = _content(clauses=[_clause("s1", 0, reviewerEdit={"text": "مزوّر"}), _clause("s2", 1)])
    kept = (await _save(api, owner, contract_id, forged, 5)).json()
    assert kept["contract"]["clauses"][0]["reviewerEdit"] == saved
    assert (await _save(api, owner, contract_id, _content(clauses=[_clause("s2", 0)]), 6)).status_code == 409
    current = (await api.get(f"{URL}/{contract_id}", headers=owner)).json()
    assert current["version"] == 6 and len(current["contract"]["clauses"]) == 2

    assert (await _post(api, owner, contract_id, "submit", 6)).status_code == 200
    undone = (await edit(reviewer, 7, None)).json()
    assert "reviewerEdit" not in undone["contract"]["clauses"][0]


# ---------------------------------------------------------------------
# الصلاحيات والنطاقات
# ---------------------------------------------------------------------


async def test_each_permission_allows_only_its_own_actions(api: AsyncClient, make_user: MakeUser) -> None:
    owner = await make_user("owner", PARENT, access="all", create="own")
    reviewer = await make_user("reviewer", PARENT, access="all", review="all")
    manager = await make_user("manager", PARENT, access="all", manage="all")
    draft, sent = await _new(api, owner), await _submitted(api, owner)

    # المراجع لا يرى المسودة إطلاقًا، ومدير العقود يرى الكل ولا يغيّر شيئًا.
    assert await _ids(api, reviewer) == {sent}
    assert (await api.get(f"{URL}/{draft}", headers=reviewer)).status_code == 404
    assert (await _post(api, reviewer, draft, "submit", 1)).status_code == 404
    assert await _ids(api, manager) == {draft, sent}

    assert (await _save(api, manager, draft, _content(), 1)).status_code == 403
    assert (await _save(api, manager, str(uuid.uuid4()), _content(), 0)).status_code == 403
    assert (await api.delete(f"{URL}/{draft}?version=1", headers=manager)).status_code == 403
    for headers in (owner, manager):
        assert (await _post(api, headers, sent, "approve", 2)).status_code == 403
        assert (await _post(api, headers, sent, "return", 2, reason="س")).status_code == 403
        assert (await _post(api, headers, sent, "comments", 2, scope="contract", text="م")).status_code == 403

    noted = (await _post(api, reviewer, sent, "comments", 2, scope="contract", text="م")).json()
    reply_url = f"{URL}/{sent}/comments/{noted['contract']['comments'][0]['id']}/replies"
    for headers in (reviewer, manager):
        assert (await api.post(reply_url, json={"version": 3, "text": "رد"}, headers=headers)).status_code == 403


async def test_creator_with_review_permission_may_approve_own_contract(api: AsyncClient, make_user: MakeUser) -> None:
    both = await make_user("both", PARENT, access="all", create="own", review="own")
    contract_id = await _submitted(api, both)
    assert (await _post(api, both, contract_id, "approve", 2)).json()["contract"]["status"] == "approved_demo"


@pytest.mark.parametrize("permission", ["create", "review", "manage"])
@pytest.mark.parametrize(
    ("scope", "expected"),
    [("own", set()), ("department", {"parent"}), ("department_tree", {"parent", "child"}), ("all", {"parent", "child", "other"})],
)
async def test_scope_limits_which_contracts_are_reached(
    api: AsyncClient, make_user: MakeUser, permission: str, scope: str, expected: set[str]
) -> None:
    contracts = {}
    for name, dep_id in (("parent", PARENT), ("child", CHILD), ("other", OTHER)):
        headers = await make_user(f"emp_{name}", dep_id, access="all", create="own")
        contracts[name] = await _submitted(api, headers)

    user = await make_user("scoped", PARENT, access="own", **{permission: scope})
    assert await _ids(api, user) == {contracts[name] for name in expected}
    for name, contract_id in contracts.items():
        opened = await api.get(f"{URL}/{contract_id}", headers=user)
        approved = await _post(api, user, contract_id, "approve", 2)
        if name not in expected:
            assert opened.status_code == approved.status_code == 404
            continue
        assert opened.status_code == 200
        assert opened.json()["can"] == {"edit": permission == "create", "review": permission == "review"}
        assert approved.status_code == (200 if permission == "review" else 403)


async def test_review_scope_does_not_widen_editing(api: AsyncClient, make_user: MakeUser) -> None:
    """نطاق كل صلاحية مستقل: يراجع كل العقود، ويعدّل عقوده فقط."""
    owner = await make_user("owner", PARENT, access="all", create="own")
    mixed = await make_user("mixed", PARENT, access="all", create="own", review="all")
    contract_id = await _submitted(api, owner)
    assert (await _post(api, mixed, contract_id, "return", 2, reason="س")).status_code == 200
    assert (await _save(api, mixed, contract_id, _content(), 3)).status_code == 403
    assert (await _post(api, mixed, contract_id, "submit", 3)).status_code == 403


async def test_important_steps_reach_the_audit_log(api: AsyncClient, make_user: MakeUser) -> None:
    owner = await make_user("owner", PARENT, access="all", create="own")
    reviewer = await make_user("reviewer", PARENT, access="all", review="all")
    contract_id = await _submitted(api, owner)
    await _post(api, reviewer, contract_id, "return", 2, reason="س")
    draft = await _new(api, owner)
    await api.delete(f"{URL}/{draft}?version=1", headers=owner)
    async with AsyncSessionLocal() as db:
        rows = await db.execute(
            text("SELECT target_id::text, action_type FROM audit_logs WHERE target_type = 'contract'")
        )
        logged = {(str(t), a) for t, a in rows}
    assert logged == {
        (contract_id, "create"), (contract_id, "submit"), (contract_id, "returned"), (draft, "create"), (draft, "delete"),
    }
