"""
الهدف:
اختبارات رفع طلب التشكيل عن طريق مدير الإدارة (قرار 2026-12-23) عبر الـAPI:
المسار الكامل، والممنوعات، وإخفاء التسلسل عن مقدّم الطلب، والإشعارات.

الأدوار هنا مخصصة بأسماء عشوائية: تثبت أن الميزة تعتمد على الصلاحية لا الاسم.
"""

import asyncio
import uuid

import pytest
import pytest_asyncio
from httpx import AsyncClient
from sqlalchemy import select, text

from app.db.session import AsyncSessionLocal
from app.models.department import Department
from app.models.notification import Notification
from tests.test_meetings_query_budget import _drain_background_tasks
from tests.test_multi_roles import _create_user, _custom_role, _login

BASE = "/api/v1/committee-requests"
PROPOSE = "committees.request.propose"
REVIEW = "committees.request.department_review"


class World:
    """بيانات السيناريو: إدارة أم وتحتها إدارة تابعة، وإدارة ثالثة، ومستخدموها."""

    def __init__(self, client: AsyncClient, root: dict, roles: dict) -> None:
        self.client, self.root, self.roles = client, root, roles
        self.dep: dict[str, str] = {}
        self.role: dict[str, str] = {}
        self.headers: dict[str, dict] = {}
        self.ids: dict[str, str] = {}

    async def user(self, key: str, assignments: list[tuple[str, str]]) -> None:
        """ينشئ مستخدمًا بتعيينات (دور، إدارة) ويسجّل دخوله."""
        username = f"{key}_{uuid.uuid4().hex[:6]}"
        user = await _create_user(
            self.client,
            self.root,
            username=username,
            assignments=[{"role_id": r, "dep_id": self.dep[d]} for r, d in assignments],
        )
        self.ids[key] = user["user_id"]
        self.headers[key], _ = await _login(self.client, username)

    def payload(self, **extra) -> dict:
        member = self.ids["member"]
        return {
            "committee_name": "لجنة الجودة",
            "statement": "بيان",
            "start_date": "2027-01-01",
            "end_date": "2027-06-01",
            "proposed_member_ids": [member],
            "chair_user_id": member,
            **extra,
        }

    async def create(self, who: str = "requester", **extra) -> str:
        response = await self.client.post(BASE, json=self.payload(**extra), headers=self.headers[who])
        assert response.status_code == 201, response.text
        return response.json()["request_id"]

    async def act(self, who: str, request_id: str, action: str, body: dict | None = None, expect: int = 200) -> dict:
        response = await self.client.post(
            f"{BASE}/{request_id}/{action}", json=body, headers=self.headers[who]
        )
        assert response.status_code == expect, f"{who} {action}: {response.status_code} {response.text}"
        return response.json()

    async def get(self, who: str, request_id: str, expect: int = 200) -> dict:
        response = await self.client.get(f"{BASE}/{request_id}", headers=self.headers[who])
        assert response.status_code == expect, f"{who}: {response.status_code} {response.text}"
        return response.json()

    async def listed(self, who: str) -> set[str]:
        response = await self.client.get(BASE, headers=self.headers[who])
        assert response.status_code == 200, response.text
        return {r["request_id"] for r in response.json()}

    async def sent(self, **extra) -> str:
        """طلب وصل للآدمن."""
        request_id = await self.create(**extra)
        await self.act("requester", request_id, "submit", {"note": "يرجى قبول اللجنة"})
        return request_id


@pytest_asyncio.fixture
async def world(client: AsyncClient, auth_headers, roles_by_name) -> World:
    w = World(client, auth_headers, roles_by_name)
    async with AsyncSessionLocal() as db:
        parent = Department(name="الخدمات المشتركة")
        other = Department(name="القانونية")
        db.add_all([parent, other])
        await db.flush()
        child = Department(name="تقنية المعلومات", parent_dep_id=parent.dep_id)
        db.add(child)
        await db.commit()
        w.dep = {"parent": str(parent.dep_id), "child": str(child.dep_id), "other": str(other.dep_id)}

    w.role["requester"] = await _custom_role(client, auth_headers, codes=[PROPOSE], scope="own")
    # الآدمن: ينشئ بنفسه ويراجع. نطاق "الكل" عمدًا — لازم ما يوسّع المراجعة.
    w.role["admin"] = await _custom_role(
        client, auth_headers, codes=["committees.request.create", REVIEW], scope="all"
    )
    async with AsyncSessionLocal() as db:
        await db.execute(
            text(
                "INSERT INTO role_permissions (role_id, permission_id, scope) SELECT :r, permission_id, 'own' "
                "FROM permissions WHERE code IN ('committees.request.update', 'committees.request.view')"
            ),
            {"r": w.role["admin"]},
        )
        await db.commit()
    w.role["office"] = await _custom_role(
        client,
        auth_headers,
        codes=["committees.request.view", "committees.request.update", "committees.request.escalate"],
    )
    w.role["ceo"] = await _custom_role(
        client, auth_headers, codes=["committees.request.view", "committees.request.approve"]
    )
    await w.user("requester", [(w.role["requester"], "child")])
    await w.user("member", [(w.role["requester"], "other")])
    await w.user("admin", [(w.role["admin"], "child")])
    await w.user("admin2", [(w.role["admin"], "child")])
    await w.user("parent_admin", [(w.role["admin"], "parent")])
    await w.user("other_admin", [(w.role["admin"], "other")])
    await w.user("office", [(w.role["office"], "other")])
    await w.user("ceo", [(w.role["ceo"], "other")])
    return w


async def _recipients(event_type: str) -> set[str]:
    """مستلمو نوع إشعار بعد انتهاء مهام الخلفية."""
    await _drain_background_tasks()
    async with AsyncSessionLocal() as db:
        rows = await db.execute(
            select(Notification.recipient_user_id).where(Notification.event_type == event_type)
        )
        return {str(r) for r in rows.scalars().all()}


# ============================ المسار الكامل ============================


async def test_full_path_and_steps(world: World) -> None:
    """مستخدم ← آدمن ← مكتب ← رئيس، والتسلسل بالأسماء والصفات والملاحظات."""
    w = world
    request_id = await w.create()
    assert request_id not in await w.listed("admin")  # المسودة لصاحبها فقط
    await w.get("admin", request_id, expect=403)

    sent = await w.act("requester", request_id, "submit", {"note": "  يرجى قبول اللجنة "})
    assert sent["status"] == "department_review" and sent["steps"] is None
    assert await _recipients("committee_request_department_review") == {w.ids["admin"], w.ids["admin2"]}

    seen = await w.get("admin", request_id)
    assert seen["can_department_review"] is True
    assert seen["requester"]["user_id"] == w.ids["requester"]
    assert seen["department"]["name"] == "تقنية المعلومات"
    assert [(s["action"], s["note"]) for s in seen["steps"]] == [("sent_to_department", "يرجى قبول اللجنة")]

    # المكتب ما يشوفه إلا بعد ما يرسله الآدمن
    assert request_id not in await w.listed("office")
    await w.get("office", request_id, expect=403)

    forwarded = await w.act("admin", request_id, "forward", {"note": "يرجى اعتماد اللجنة"})
    assert forwarded["status"] == "submitted" and forwarded["forwarder"]["user_id"] == w.ids["admin"]
    assert w.ids["office"] in await _recipients("committee_request_submitted")
    assert request_id in await w.listed("office")
    assert request_id not in await w.listed("ceo")

    await w.act("office", request_id, "escalate", {"note": "جاهز للاعتماد"})
    ceo_view = await w.get("ceo", request_id)
    assert [(s["actor"]["user_id"], s["action"], s["note"]) for s in ceo_view["steps"]] == [
        (w.ids["requester"], "sent_to_department", "يرجى قبول اللجنة"),
        (w.ids["admin"], "sent_to_office", "يرجى اعتماد اللجنة"),
        (w.ids["office"], "escalated", "جاهز للاعتماد"),
    ]
    assert all(s["actor_role_name"] for s in ceo_view["steps"])
    # الآدمن يشوف الخطوة بدون ملاحظة المكتب للرئيس
    assert (await w.get("admin", request_id))["steps"][-1]["note"] is None

    approved = await w.act("ceo", request_id, "approve")
    assert approved["status"] == "approved" and approved["committee_id"]
    assert await _recipients("committee_request_approved") == {w.ids["requester"], w.ids["admin"]}


async def test_notes_are_optional(world: World) -> None:
    """الإرسال بلا جسم، أو بملاحظة فارغة، مقبول."""
    w = world
    request_id = await w.create()
    await w.act("requester", request_id, "submit")
    await w.act("admin", request_id, "forward", {"note": "   "})
    steps = (await w.act("office", request_id, "escalate"))["steps"]
    assert [s["note"] for s in steps] == [None, None, None]
    await w.act("ceo", request_id, "return-to-office", {"return_reason": "    "}, expect=422)


# ============================ مقدّم الطلب ============================


async def test_requester_sees_status_only(world: World) -> None:
    """بكل المراحل: لا تسلسل ولا أسماء ولا أسباب إرجاع بين المراحل. وسبب الرفض يظهر."""
    w = world
    request_id = await w.sent()

    async def check(status: str) -> dict:
        body = await w.get("requester", request_id)
        assert body["status"] == status
        for key in ("steps", "forwarder", "forwarded_at", "escalator", "escalated_at", "return_reason"):
            assert body[key] is None, key
        assert body["can_department_review"] is False
        listing = await w.client.get(BASE, headers=w.headers["requester"])
        row = next(r for r in listing.json() if r["request_id"] == request_id)
        assert row["forwarder"] is None and row["return_reason"] is None
        return body

    await check("department_review")
    await w.act("admin", request_id, "forward", {"note": "سري"})
    await check("submitted")
    await w.act("office", request_id, "return-to-admin", {"return_reason": "سبب للآدمن"})
    await check("department_review")
    await w.act("admin", request_id, "forward")
    await w.act("office", request_id, "escalate")
    await w.act("ceo", request_id, "return-to-office", {"return_reason": "سبب للمكتب"})
    await check("under_review")
    await w.act("office", request_id, "escalate")
    await w.act("ceo", request_id, "reject", {"rejection_reason": "غير مناسب"})
    assert (await check("rejected"))["rejection_reason"] == "غير مناسب"
    assert await _recipients("committee_request_rejected") == {w.ids["requester"], w.ids["admin"]}


async def test_requester_cannot_edit_or_skip_after_sending(world: World) -> None:
    """بعد الإرسال لا يعدّل، ولا يملك أي إجراء من إجراءات المراحل."""
    w = world
    request_id = await w.sent()
    edit = await w.client.patch(
        f"{BASE}/{request_id}", json={"committee_name": "اسم آخر"}, headers=w.headers["requester"]
    )
    assert edit.status_code == 403
    await w.act("requester", request_id, "submit", expect=409)
    for action, body in (
        ("forward", {}),
        ("return-to-requester", {"return_reason": "سبب"}),
        ("return-to-admin", {"return_reason": "سبب"}),
        ("escalate", {}),
        ("approve", None),
        ("reject", {"rejection_reason": "سبب"}),
    ):
        await w.act("requester", request_id, action, body, expect=403)


async def test_requester_cannot_send_old_direct_draft(world: World) -> None:
    """مسودة مباشرة قديمة لا تصل للمكتب بعد ما صار دوره "رفع لمدير الإدارة" فقط."""
    w = world
    request_id = await w.create("admin", duration_type="permanent")
    async with AsyncSessionLocal() as db:
        await db.execute(
            text("UPDATE committee_formation_requests SET requested_by = :u WHERE request_id = :r"),
            {"u": w.ids["requester"], "r": request_id},
        )
        await db.commit()
    await w.act("requester", request_id, "submit", expect=403)
    edit = await w.client.patch(
        f"{BASE}/{request_id}", json={"committee_name": "اسم"}, headers=w.headers["requester"]
    )
    assert edit.status_code == 403


# ============================ الآدمن ============================


async def test_admin_edits_returns_and_requester_resends(world: World) -> None:
    """الآدمن يعدّل ويرجع بسبب، وصاحب الطلب يعدّل ويعيد الإرسال للآدمن."""
    w = world
    request_id = await w.sent()
    edited = await w.client.patch(
        f"{BASE}/{request_id}", json={"committee_name": "اسم معدّل"}, headers=w.headers["admin"]
    )
    assert edited.status_code == 200 and edited.json()["committee_name"] == "اسم معدّل"
    assert len(edited.json()["steps"]) == 1  # التعديل لا يظهر في التسلسل

    await w.act("admin", request_id, "return-to-requester", {"return_reason": ""}, expect=422)
    await w.act("admin", request_id, "return-to-requester", {"return_reason": "أضف عضوًا"})
    assert await _recipients("committee_request_returned_to_admin") == {w.ids["requester"]}
    mine = await w.get("requester", request_id)
    assert mine["status"] == "returned" and mine["return_reason"] == "أضف عضوًا"
    assert request_id not in await w.listed("office")

    fixed = await w.client.patch(
        f"{BASE}/{request_id}", json={"statement": "جديد"}, headers=w.headers["requester"]
    )
    assert fixed.status_code == 200
    assert (await w.act("requester", request_id, "submit"))["status"] == "department_review"
    actions = [s["action"] for s in (await w.get("admin", request_id))["steps"]]
    assert actions == ["sent_to_department", "returned_to_requester", "sent_to_department"]


@pytest.mark.parametrize("outsider", ["parent_admin", "other_admin", "office", "ceo"])
async def test_only_direct_department_admin_can_review(world: World, outsider: str) -> None:
    """آدمن الإدارة الأم أو إدارة ثانية، والمكتب والرئيس: لا رؤية ولا إجراء."""
    w = world
    request_id = await w.sent()
    assert request_id not in await w.listed(outsider)
    await w.get(outsider, request_id, expect=403)
    await w.act(outsider, request_id, "forward", expect=403)
    await w.act(outsider, request_id, "return-to-requester", {"return_reason": "سبب"}, expect=403)
    edit = await w.client.patch(
        f"{BASE}/{request_id}", json={"committee_name": "اسم"}, headers=w.headers[outsider]
    )
    assert edit.status_code == 403
    assert w.ids[outsider] not in await _recipients("committee_request_department_review")


async def test_admin_read_only_after_forward(world: World) -> None:
    """بعد الإرسال للمكتب: اطلاع فقط، والآدمن الثاني يستلم 409."""
    w = world
    request_id = await w.sent()
    await w.act("admin", request_id, "forward")
    assert request_id in await w.listed("admin2")
    await w.act("admin2", request_id, "forward", expect=409)
    await w.act("admin", request_id, "return-to-requester", {"return_reason": "سبب"}, expect=409)
    edit = await w.client.patch(
        f"{BASE}/{request_id}", json={"committee_name": "اسم"}, headers=w.headers["admin"]
    )
    assert edit.status_code == 403


async def test_concurrent_admins_only_one_wins(world: World) -> None:
    """إرسال وإرجاع بنفس اللحظة: واحد ينجح فقط، وخطوة واحدة تنسجل."""
    w = world
    request_id = await w.sent()
    results = await asyncio.gather(
        w.client.post(f"{BASE}/{request_id}/forward", json={}, headers=w.headers["admin"]),
        w.client.post(
            f"{BASE}/{request_id}/return-to-requester",
            json={"return_reason": "سبب"},
            headers=w.headers["admin2"],
        ),
    )
    assert sorted(r.status_code for r in results) == [200, 409]
    assert len((await w.get("admin", request_id))["steps"]) == 2


async def test_permanent_is_created_by_admin_approval(world: World) -> None:
    """الدائمة تروح للآدمن أولًا، وتُنشأ مباشرة بموافقته."""
    w = world
    request_id = await w.create(duration_type="permanent")
    sent = await w.act("requester", request_id, "submit")
    assert sent["status"] == "department_review" and sent["committee_id"] is None
    approved = await w.act("admin", request_id, "forward", {"note": "موافق"})
    assert approved["status"] == "approved" and approved["committee_id"]
    assert approved["steps"][-1]["action"] == "approved"
    assert await _recipients("committee_request_approved") == {w.ids["requester"]}


async def test_office_return_goes_to_department(world: World) -> None:
    """إرجاع المكتب يروح للآدمن بالسبب، ويقدر يعدّل ويعيد الإرسال."""
    w = world
    request_id = await w.sent()
    await w.act("admin", request_id, "forward")
    returned = await w.act("office", request_id, "return-to-admin", {"return_reason": "عدّل المدة"})
    assert returned["status"] == "department_review"
    assert await _recipients("committee_request_returned_to_department") == {w.ids["admin"], w.ids["admin2"]}
    assert (await w.get("admin2", request_id))["return_reason"] == "عدّل المدة"
    edit = await w.client.patch(
        f"{BASE}/{request_id}", json={"end_date": "2027-05-01"}, headers=w.headers["admin2"]
    )
    assert edit.status_code == 200
    assert (await w.act("admin2", request_id, "forward"))["return_reason"] is None


async def test_admin_direct_request_unchanged(world: World) -> None:
    """الآدمن ينشئ ويرسل بنفسه للمكتب مباشرة، مع التسلسل والملاحظة."""
    w = world
    request_id = await w.create("admin", dep_id=w.dep["child"])
    sent = await w.act("admin", request_id, "submit", {"note": "ملاحظة"})
    assert sent["status"] == "submitted" and sent["department"] is None
    assert [(s["action"], s["note"]) for s in sent["steps"]] == [("sent_to_office", "ملاحظة")]
    returned = await w.act("office", request_id, "return-to-admin", {"return_reason": "سبب"})
    assert returned["status"] == "returned"

    permanent = await w.create("admin", duration_type="permanent")
    assert (await w.act("admin", permanent, "submit"))["status"] == "approved"


# ============================ الإدارة ============================


async def test_department_choice(world: World) -> None:
    """صاحب الإدارتين يختار، والإدارة الغريبة مرفوضة، والتغيير بالمسودة فقط."""
    w = world
    role = w.role["requester"]
    await w.user("two", [(role, "child"), (role, "other")])
    options = await w.client.get(f"{BASE}/my-departments", headers=w.headers["two"])
    assert {d["dep_id"] for d in options.json()} == {w.dep["child"], w.dep["other"]}

    for dep_id in (None, w.dep["parent"], str(uuid.uuid4())):
        response = await w.client.post(BASE, json=w.payload(dep_id=dep_id), headers=w.headers["two"])
        assert response.status_code == 400, response.text

    request_id = await w.create("two", dep_id=w.dep["child"])
    url = f"{BASE}/{request_id}"
    moved = await w.client.patch(url, json={"dep_id": w.dep["other"]}, headers=w.headers["two"])
    assert moved.json()["department"]["dep_id"] == w.dep["other"]
    await w.act("two", request_id, "submit")
    assert request_id in await w.listed("other_admin") and request_id not in await w.listed("admin")
    back = await w.client.patch(url, json={"dep_id": w.dep["child"]}, headers=w.headers["other_admin"])
    assert back.status_code == 400


async def test_department_without_admin(world: World) -> None:
    """إدارة بلا آدمن نشط: الإرسال مرفوض، والطلب يبقى مسودة."""
    w = world
    request_id = await w.create()
    async with AsyncSessionLocal() as db:
        await db.execute(
            text("UPDATE users SET status = 'suspended' WHERE user_id IN (:a, :b)"),
            {"a": w.ids["admin"], "b": w.ids["admin2"]},
        )
        await db.commit()
    body = await w.act("requester", request_id, "submit", expect=400)
    assert "لا يوجد مدير" in body["detail"]
    assert (await w.get("requester", request_id))["status"] == "draft"


async def test_user_without_department(world: World) -> None:
    """مستخدم بلا إدارة: رسالة واضحة بدل طلب معلّق."""
    w = world
    username = f"nodep_{uuid.uuid4().hex[:6]}"
    await _create_user(w.client, w.root, username=username, role_id=w.role["requester"])
    headers, _ = await _login(w.client, username)
    response = await w.client.post(BASE, json=w.payload(), headers=headers)
    assert response.status_code == 400 and "غير مرتبط بإدارة" in response.json()["detail"]


async def test_primary_department_admin_is_recognised(world: World) -> None:
    """آدمن دوره بلا تعيينات: إدارته الأساسية هي نطاقه، وتوصله الإشعارات."""
    w = world
    username = f"prim_{uuid.uuid4().hex[:6]}"
    user = await _create_user(
        w.client, w.root, username=username, role_id=w.role["admin"], dep_id=w.dep["child"]
    )
    async with AsyncSessionLocal() as db:
        await db.execute(text("DELETE FROM user_department_roles WHERE user_id = :u"), {"u": user["user_id"]})
        await db.commit()
    w.headers["primary"], _ = await _login(w.client, username)
    request_id = await w.sent()
    assert user["user_id"] in await _recipients("committee_request_department_review")
    await w.act("primary", request_id, "forward")


# ============================ الصلاحيات ============================


async def test_no_permission_no_access(world: World) -> None:
    """بلا الصلاحية: لا إنشاء ولا قائمة أعضاء. وبها: القائمة بالحقول اللازمة فقط."""
    w = world
    role = await _custom_role(w.client, w.root, codes=["tickets.create"])
    await w.user("plain", [(role, "child")])
    assert (await w.client.post(BASE, json=w.payload(), headers=w.headers["plain"])).status_code == 403
    assert (await w.client.get(f"{BASE}/eligible-members", headers=w.headers["plain"])).status_code == 403

    members = await w.client.get(f"{BASE}/eligible-members", headers=w.headers["requester"])
    assert members.status_code == 200
    row = next(m for m in members.json() if m["user_id"] == w.ids["member"])
    assert set(row) == {
        "user_id", "first_name", "middle_name", "last_name", "email", "is_guest", "job_title", "department",
    }
    assert row["department"] == {"name": "القانونية"}
