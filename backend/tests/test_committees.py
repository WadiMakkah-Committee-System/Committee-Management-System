"""
اختبارات وحدة "طلبات تشكيل اللجان" — Phase 2 (RF-COM-100 → RF-COM-700).

تغطي: التدفق الكامل الناجح (draft → submitted → pending_approval →
approved، مع إنشاء اللجنة فعليًا)، الرفض، RBAC (كل انتقال بدوره الصحيح
فقط)، قيود التعديل حسب الحالة والملكية، وEdge Cases (تواريخ غير صحيحة،
أعضاء غير موجودين، تكرار عضو، انتقال حالة غير صالح).
"""

import uuid

from httpx import AsyncClient

from app.models.user import User


async def _create_user_with_role(
    client: AsyncClient,
    auth_headers: dict[str, str],
    roles_by_name: dict[str, str],
    *,
    username: str,
    role_name: str,
) -> dict[str, str]:
    """ينشئ مستخدمًا بدور معيّن، يسجّل دخوله، ويرجع headers جاهزة للاستخدام."""
    create = await client.post(
        "/api/v1/users",
        json={
            "first_name": "أ",
            "middle_name": "ب",
            "last_name": "ج",
            "username": username,
            "email": f"{username}@example.com",
            "password": "StrongPass1",
            "role_id": roles_by_name[role_name],
            "dep_id": None,
        },
        headers=auth_headers,
    )
    assert create.status_code == 201, create.text
    user_id = create.json()["user_id"]

    login = await client.post(
        "/api/v1/auth/login", json={"username": username, "password": "StrongPass1"}
    )
    assert login.status_code == 200, login.text
    token = login.json()["access_token"]
    return {"Authorization": f"Bearer {token}"}, user_id


async def _setup_actors(
    client: AsyncClient, auth_headers: dict[str, str], roles_by_name: dict[str, str]
) -> dict:
    admin_headers, admin_id = await _create_user_with_role(
        client, auth_headers, roles_by_name, username="cf_admin", role_name="admin"
    )
    office_headers, _ = await _create_user_with_role(
        client,
        auth_headers,
        roles_by_name,
        username="cf_office",
        role_name="executive_office_manager",
    )
    ceo_headers, _ = await _create_user_with_role(
        client, auth_headers, roles_by_name, username="cf_ceo", role_name="executive_president"
    )
    member_headers, member_id = await _create_user_with_role(
        client, auth_headers, roles_by_name, username="cf_member1", role_name="admin"
    )
    return {
        "admin_headers": admin_headers,
        "admin_id": admin_id,
        "office_headers": office_headers,
        "ceo_headers": ceo_headers,
        "member_id": member_id,
    }


def _valid_payload(member_id: str, *, name: str = "لجنة الجودة") -> dict:
    return {
        "committee_name": name,
        "statement": "بيان اللجنة",
        "start_date": "2026-09-01",
        "end_date": "2026-12-01",
        "proposed_member_ids": [member_id],
        "chair_user_id": member_id,
    }


async def test_eligible_members_endpoint_ignores_users_view_scope_and_shows_all_departments(
    client: AsyncClient, auth_headers, roles_by_name: dict[str, str], super_admin_user: User
) -> None:
    """
    مراجعة لاما 2026-08-31 (بلاغ خطأ): مقدّم/معدّل طلب تشكيل اللجنة لازم
    يشوف مرشحين لعضوية اللجنة من كل الإدارات عبر
    /committee-requests/eligible-members — مستقل تمامًا عن نطاق users.view
    (own/department/all)، وليس نفس مسار /users المقيَّد به. الادمن هنا
    أصلًا قد لا يملك users.view إطلاقًا (لا علاقة بينهما).
    """
    actors = await _setup_actors(client, auth_headers, roles_by_name)
    dep_a = await _create_department(client, auth_headers, super_admin_user, "إدارة أ مؤهلين", "DPA5")
    dep_b = await _create_department(client, auth_headers, super_admin_user, "إدارة ب مؤهلين", "DPB5")
    await _create_member_with_dep(client, auth_headers, roles_by_name, username="elig_a", dep_id=dep_a)
    await _create_member_with_dep(client, auth_headers, roles_by_name, username="elig_b", dep_id=dep_b)

    result = await client.get(
        "/api/v1/committee-requests/eligible-members", headers=actors["admin_headers"]
    )
    assert result.status_code == 200
    # القائمة ترجع حقول شاشة الاختيار فقط (بلا اسم الدخول) منذ 2026-12-23.
    emails = {u["email"] for u in result.json()}
    assert "elig_a@example.com" in emails
    assert "elig_b@example.com" in emails


async def test_eligible_members_endpoint_requires_request_permission(
    client: AsyncClient, auth_headers, roles_by_name: dict[str, str]
) -> None:
    """من لا يملك committees.request.create ولا committees.request.update يُرفض 403."""
    viewer_headers, _ = await _create_role_and_login(
        client,
        auth_headers,
        username="no_request_perm_elig",
        permission_codes=["committees.view"],
        permission_scopes={"committees.view": "all"},
    )
    result = await client.get(
        "/api/v1/committee-requests/eligible-members", headers=viewer_headers
    )
    assert result.status_code == 403


async def test_full_approval_flow_creates_committee(
    client: AsyncClient, auth_headers, roles_by_name: dict[str, str], super_admin_user: User
) -> None:
    actors = await _setup_actors(client, auth_headers, roles_by_name)

    create = await client.post(
        "/api/v1/committee-requests",
        json=_valid_payload(actors["member_id"]),
        headers=actors["admin_headers"],
    )
    assert create.status_code == 201, create.text
    body = create.json()
    assert body["status"] == "draft"
    request_id = body["request_id"]

    submit = await client.post(
        f"/api/v1/committee-requests/{request_id}/submit", headers=actors["admin_headers"]
    )
    assert submit.status_code == 200, submit.text
    assert submit.json()["status"] == "submitted"

    escalate = await client.post(
        f"/api/v1/committee-requests/{request_id}/escalate", headers=actors["office_headers"]
    )
    assert escalate.status_code == 200, escalate.text
    assert escalate.json()["status"] == "pending_approval"

    approve = await client.post(
        f"/api/v1/committee-requests/{request_id}/approve", headers=actors["ceo_headers"]
    )
    assert approve.status_code == 200, approve.text
    assert approve.json()["status"] == "approved"

    committees = await client.get("/api/v1/committees", headers=actors["admin_headers"])
    assert committees.status_code == 200, committees.text
    created = [c for c in committees.json() if c["source_request_id"] == request_id]
    assert len(created) == 1
    assert created[0]["name"] == "لجنة الجودة"
    assert [m["user_id"] for m in created[0]["members"]] == [actors["member_id"]]


async def test_reject_flow_requires_reason_and_is_final(
    client: AsyncClient, auth_headers, roles_by_name: dict[str, str]
) -> None:
    actors = await _setup_actors(client, auth_headers, roles_by_name)

    create = await client.post(
        "/api/v1/committee-requests",
        json=_valid_payload(actors["member_id"]),
        headers=actors["admin_headers"],
    )
    request_id = create.json()["request_id"]
    await client.post(f"/api/v1/committee-requests/{request_id}/submit", headers=actors["admin_headers"])
    await client.post(f"/api/v1/committee-requests/{request_id}/escalate", headers=actors["office_headers"])

    missing_reason = await client.post(
        f"/api/v1/committee-requests/{request_id}/reject", json={}, headers=actors["ceo_headers"]
    )
    assert missing_reason.status_code == 422

    reject = await client.post(
        f"/api/v1/committee-requests/{request_id}/reject",
        json={"rejection_reason": "لا حاجة فعلية للجنة حاليًا"},
        headers=actors["ceo_headers"],
    )
    assert reject.status_code == 200, reject.text
    assert reject.json()["status"] == "rejected"

    # نهائية: لا اعتماد بعد الرفض
    approve_after_reject = await client.post(
        f"/api/v1/committee-requests/{request_id}/approve", headers=actors["ceo_headers"]
    )
    assert approve_after_reject.status_code == 409


async def test_admin_cannot_escalate_or_approve(
    client: AsyncClient, auth_headers, roles_by_name: dict[str, str]
) -> None:
    actors = await _setup_actors(client, auth_headers, roles_by_name)
    create = await client.post(
        "/api/v1/committee-requests",
        json=_valid_payload(actors["member_id"]),
        headers=actors["admin_headers"],
    )
    request_id = create.json()["request_id"]
    await client.post(f"/api/v1/committee-requests/{request_id}/submit", headers=actors["admin_headers"])

    forbidden_escalate = await client.post(
        f"/api/v1/committee-requests/{request_id}/escalate", headers=actors["admin_headers"]
    )
    assert forbidden_escalate.status_code == 403

    forbidden_approve = await client.post(
        f"/api/v1/committee-requests/{request_id}/approve", headers=actors["admin_headers"]
    )
    assert forbidden_approve.status_code == 403


async def test_office_cannot_create_or_approve(
    client: AsyncClient, auth_headers, roles_by_name: dict[str, str]
) -> None:
    actors = await _setup_actors(client, auth_headers, roles_by_name)

    forbidden_create = await client.post(
        "/api/v1/committee-requests",
        json=_valid_payload(actors["member_id"]),
        headers=actors["office_headers"],
    )
    assert forbidden_create.status_code == 403

    create = await client.post(
        "/api/v1/committee-requests",
        json=_valid_payload(actors["member_id"]),
        headers=actors["admin_headers"],
    )
    request_id = create.json()["request_id"]
    await client.post(f"/api/v1/committee-requests/{request_id}/submit", headers=actors["admin_headers"])
    await client.post(f"/api/v1/committee-requests/{request_id}/escalate", headers=actors["office_headers"])

    forbidden_approve = await client.post(
        f"/api/v1/committee-requests/{request_id}/approve", headers=actors["office_headers"]
    )
    assert forbidden_approve.status_code == 403


async def test_admin_can_edit_own_draft_but_not_after_submit(
    client: AsyncClient, auth_headers, roles_by_name: dict[str, str]
) -> None:
    actors = await _setup_actors(client, auth_headers, roles_by_name)
    create = await client.post(
        "/api/v1/committee-requests",
        json=_valid_payload(actors["member_id"]),
        headers=actors["admin_headers"],
    )
    request_id = create.json()["request_id"]

    edit_draft = await client.patch(
        f"/api/v1/committee-requests/{request_id}",
        json={"committee_name": "لجنة الجودة المعدّلة"},
        headers=actors["admin_headers"],
    )
    assert edit_draft.status_code == 200, edit_draft.text
    assert edit_draft.json()["committee_name"] == "لجنة الجودة المعدّلة"

    await client.post(f"/api/v1/committee-requests/{request_id}/submit", headers=actors["admin_headers"])

    edit_after_submit = await client.patch(
        f"/api/v1/committee-requests/{request_id}",
        json={"committee_name": "محاولة تعديل بعد الإرسال"},
        headers=actors["admin_headers"],
    )
    assert edit_after_submit.status_code == 403


async def test_office_can_edit_submitted_request_without_ownership(
    client: AsyncClient, auth_headers, roles_by_name: dict[str, str]
) -> None:
    """المكتب التنفيذي يعدّل مباشرة بعد الإرسال — بدون أي مسار إرجاع للادمن (قرار موثّق)."""
    actors = await _setup_actors(client, auth_headers, roles_by_name)
    create = await client.post(
        "/api/v1/committee-requests",
        json=_valid_payload(actors["member_id"]),
        headers=actors["admin_headers"],
    )
    request_id = create.json()["request_id"]
    await client.post(f"/api/v1/committee-requests/{request_id}/submit", headers=actors["admin_headers"])

    edit = await client.patch(
        f"/api/v1/committee-requests/{request_id}",
        json={"statement": "بيان معدَّل من المكتب التنفيذي"},
        headers=actors["office_headers"],
    )
    assert edit.status_code == 200, edit.text
    assert edit.json()["statement"] == "بيان معدَّل من المكتب التنفيذي"


async def test_admin_sees_only_own_requests_office_sees_submitted_ones(
    client: AsyncClient, auth_headers, roles_by_name: dict[str, str]
) -> None:
    """
    قرار موثّق مع المستخدمة 2026-09-13: المكتب التنفيذي يشوف طلبات
    البقية بعد إرسالها فقط (submitted فما بعده) — draft يبقى خاصًا
    بمقدّمه وحده حتى لو كان عند المكتب صلاحية واسعة النطاق.
    """
    actors = await _setup_actors(client, auth_headers, roles_by_name)
    other_admin_headers, _ = await _create_user_with_role(
        client, auth_headers, roles_by_name, username="cf_admin2", role_name="admin"
    )

    create1 = await client.post(
        "/api/v1/committee-requests",
        json=_valid_payload(actors["member_id"], name="لجنة 1"),
        headers=actors["admin_headers"],
    )
    await client.post(
        "/api/v1/committee-requests",
        json=_valid_payload(actors["member_id"], name="لجنة 2"),
        headers=other_admin_headers,
    )
    request1_id = create1.json()["request_id"]

    admin_view = await client.get("/api/v1/committee-requests", headers=actors["admin_headers"])
    assert admin_view.status_code == 200
    assert {r["committee_name"] for r in admin_view.json()} == {"لجنة 1"}

    # لسا الاثنين draft — المكتب ما يشوف ولا وحدة منهم.
    office_view_before_submit = await client.get(
        "/api/v1/committee-requests", headers=actors["office_headers"]
    )
    assert office_view_before_submit.status_code == 200
    assert office_view_before_submit.json() == []

    await client.post(
        f"/api/v1/committee-requests/{request1_id}/submit", headers=actors["admin_headers"]
    )

    office_view_after_submit = await client.get(
        "/api/v1/committee-requests", headers=actors["office_headers"]
    )
    assert office_view_after_submit.status_code == 200
    assert {r["committee_name"] for r in office_view_after_submit.json()} == {"لجنة 1"}


async def test_president_sees_request_only_after_office_escalates_it(
    client: AsyncClient, auth_headers, roles_by_name: dict[str, str], _president_can_view_requests
) -> None:
    """
    قرار موثّق مع المستخدمة 2026-09-13: الرئيس التنفيذي ما يشوف الطلب
    فور إرساله للمكتب مباشرة — بس بعد ما المكتب يرفعه له فعليًا
    (escalate → pending_approval).
    """
    actors = await _setup_actors(client, auth_headers, roles_by_name)
    create = await client.post(
        "/api/v1/committee-requests",
        json=_valid_payload(actors["member_id"], name="لجنة الرفع"),
        headers=actors["admin_headers"],
    )
    request_id = create.json()["request_id"]

    # draft — لا المكتب ولا الرئيس يشوفها.
    assert (
        await client.get("/api/v1/committee-requests", headers=actors["office_headers"])
    ).json() == []
    assert (
        await client.get("/api/v1/committee-requests", headers=actors["ceo_headers"])
    ).json() == []
    assert (
        await client.get(f"/api/v1/committee-requests/{request_id}", headers=actors["ceo_headers"])
    ).status_code == 403

    await client.post(f"/api/v1/committee-requests/{request_id}/submit", headers=actors["admin_headers"])

    # submitted/under_review — المكتب يشوفها، الرئيس لسا لا.
    office_view = await client.get("/api/v1/committee-requests", headers=actors["office_headers"])
    assert {r["committee_name"] for r in office_view.json()} == {"لجنة الرفع"}
    assert (
        await client.get("/api/v1/committee-requests", headers=actors["ceo_headers"])
    ).json() == []
    assert (
        await client.get(f"/api/v1/committee-requests/{request_id}", headers=actors["ceo_headers"])
    ).status_code == 403

    await client.post(f"/api/v1/committee-requests/{request_id}/escalate", headers=actors["office_headers"])

    # pending_approval — الرئيس يشوفها الآن.
    ceo_view = await client.get("/api/v1/committee-requests", headers=actors["ceo_headers"])
    assert {r["committee_name"] for r in ceo_view.json()} == {"لجنة الرفع"}
    assert (
        await client.get(f"/api/v1/committee-requests/{request_id}", headers=actors["ceo_headers"])
    ).status_code == 200


async def test_proposed_members_include_job_title_and_department(
    client: AsyncClient, auth_headers, roles_by_name: dict[str, str], super_admin_user: User
) -> None:
    """
    قرار موثّق مع المستخدمة 2026-09-13: الأعضاء المقترحون بطلب تشكيل
    اللجنة يظهر جمبهم المسمى الوظيفي والإدارة الحاليان (ProposedMemberOut)
    — يغطي القراءة عبر GET القائمة وGET التفاصيل معًا، ويتأكد إن عضوًا
    بدون مسمى وظيفي/إدارة محدَّدين يرجع null بدل ما يفشل الطلب بالكامل.
    """
    dep_id = await _create_department(client, auth_headers, super_admin_user)

    job_title_create = await client.post(
        "/api/v1/job-titles", json={"name": "محلل أعمال"}, headers=auth_headers
    )
    assert job_title_create.status_code == 201, job_title_create.text
    job_title_id = job_title_create.json()["job_title_id"]

    member_with_info = await client.post(
        "/api/v1/users",
        json={
            "first_name": "س",
            "middle_name": "ص",
            "last_name": "ع",
            "username": "cf_member_with_info",
            "email": "cf_member_with_info@example.com",
            "password": "StrongPass1",
            "role_id": roles_by_name["admin"],
            "dep_id": dep_id,
            "job_title_id": job_title_id,
        },
        headers=auth_headers,
    )
    assert member_with_info.status_code == 201, member_with_info.text
    member_with_info_id = member_with_info.json()["user_id"]

    member_without_info = await client.post(
        "/api/v1/users",
        json={
            "first_name": "ك",
            "middle_name": "ل",
            "last_name": "م",
            "username": "cf_member_without_info",
            "email": "cf_member_without_info@example.com",
            "password": "StrongPass1",
            "role_id": roles_by_name["admin"],
            "dep_id": None,
        },
        headers=auth_headers,
    )
    assert member_without_info.status_code == 201, member_without_info.text
    member_without_info_id = member_without_info.json()["user_id"]

    payload = {
        "committee_name": "لجنة فحص المسميات",
        "statement": None,
        "start_date": "2026-09-01",
        "end_date": "2026-12-01",
        "proposed_member_ids": [member_with_info_id, member_without_info_id],
        "chair_user_id": member_with_info_id,
    }
    create = await client.post("/api/v1/committee-requests", json=payload, headers=auth_headers)
    assert create.status_code == 201, create.text
    request_id = create.json()["request_id"]

    by_id = {m["user_id"]: m for m in create.json()["proposed_members"]}
    assert by_id[member_with_info_id]["job_title"] == "محلل أعمال"
    assert by_id[member_with_info_id]["department"] is not None
    assert by_id[member_without_info_id]["job_title"] is None
    assert by_id[member_without_info_id]["department"] is None

    detail = await client.get(f"/api/v1/committee-requests/{request_id}", headers=auth_headers)
    assert detail.status_code == 200
    detail_by_id = {m["user_id"]: m for m in detail.json()["proposed_members"]}
    assert detail_by_id[member_with_info_id]["job_title"] == "محلل أعمال"

    listing = await client.get("/api/v1/committee-requests", headers=auth_headers)
    assert listing.status_code == 200
    listed_request = next(r for r in listing.json() if r["request_id"] == request_id)
    listed_by_id = {m["user_id"]: m for m in listed_request["proposed_members"]}
    assert listed_by_id[member_with_info_id]["job_title"] == "محلل أعمال"


async def test_invalid_dates_rejected(
    client: AsyncClient, auth_headers, roles_by_name: dict[str, str]
) -> None:
    actors = await _setup_actors(client, auth_headers, roles_by_name)
    payload = _valid_payload(actors["member_id"])
    payload["end_date"] = "2026-01-01"  # قبل start_date
    response = await client.post(
        "/api/v1/committee-requests", json=payload, headers=actors["admin_headers"]
    )
    assert response.status_code == 422


async def test_unknown_member_rejected(
    client: AsyncClient, auth_headers, roles_by_name: dict[str, str]
) -> None:
    actors = await _setup_actors(client, auth_headers, roles_by_name)
    payload = _valid_payload(str(uuid.uuid4()))
    response = await client.post(
        "/api/v1/committee-requests", json=payload, headers=actors["admin_headers"]
    )
    assert response.status_code == 400


async def test_duplicate_member_rejected(
    client: AsyncClient, auth_headers, roles_by_name: dict[str, str]
) -> None:
    actors = await _setup_actors(client, auth_headers, roles_by_name)
    payload = _valid_payload(actors["member_id"])
    payload["proposed_member_ids"] = [actors["member_id"], actors["member_id"]]
    response = await client.post(
        "/api/v1/committee-requests", json=payload, headers=actors["admin_headers"]
    )
    assert response.status_code == 422


async def test_empty_members_list_rejected(
    client: AsyncClient, auth_headers, roles_by_name: dict[str, str]
) -> None:
    actors = await _setup_actors(client, auth_headers, roles_by_name)
    payload = _valid_payload(actors["member_id"])
    payload["proposed_member_ids"] = []
    response = await client.post(
        "/api/v1/committee-requests", json=payload, headers=actors["admin_headers"]
    )
    assert response.status_code == 422


async def test_cannot_escalate_draft(
    client: AsyncClient, auth_headers, roles_by_name: dict[str, str]
) -> None:
    actors = await _setup_actors(client, auth_headers, roles_by_name)
    create = await client.post(
        "/api/v1/committee-requests",
        json=_valid_payload(actors["member_id"]),
        headers=actors["admin_headers"],
    )
    request_id = create.json()["request_id"]

    escalate = await client.post(
        f"/api/v1/committee-requests/{request_id}/escalate", headers=actors["office_headers"]
    )
    assert escalate.status_code == 409


async def test_create_request_requires_authentication(client: AsyncClient) -> None:
    response = await client.post(
        "/api/v1/committee-requests", json=_valid_payload(str(uuid.uuid4()))
    )
    assert response.status_code == 401


async def test_office_returns_request_to_admin_who_edits_and_resubmits(
    client: AsyncClient, auth_headers, roles_by_name: dict[str, str]
) -> None:
    """قرار موثّق 2026-08-24: المكتب يرجع الطلب للادمن بسبب، الادمن يعدّل ويعيد الإرسال."""
    actors = await _setup_actors(client, auth_headers, roles_by_name)
    create = await client.post(
        "/api/v1/committee-requests",
        json=_valid_payload(actors["member_id"]),
        headers=actors["admin_headers"],
    )
    request_id = create.json()["request_id"]
    await client.post(f"/api/v1/committee-requests/{request_id}/submit", headers=actors["admin_headers"])

    missing_reason = await client.post(
        f"/api/v1/committee-requests/{request_id}/return-to-admin",
        json={},
        headers=actors["office_headers"],
    )
    assert missing_reason.status_code == 422

    ret = await client.post(
        f"/api/v1/committee-requests/{request_id}/return-to-admin",
        json={"return_reason": "بيانات اللجنة ناقصة"},
        headers=actors["office_headers"],
    )
    assert ret.status_code == 200, ret.text
    assert ret.json()["status"] == "returned"
    assert ret.json()["return_reason"] == "بيانات اللجنة ناقصة"

    # الادمن يقدر يعدّل الآن (returned مثل draft)
    edit = await client.patch(
        f"/api/v1/committee-requests/{request_id}",
        json={"committee_name": "لجنة الجودة (بعد التعديل)"},
        headers=actors["admin_headers"],
    )
    assert edit.status_code == 200, edit.text

    # المكتب التنفيذي ما يقدر يعدّل وهي returned (ملك الادمن فقط بهذه الحالة)
    office_edit_returned = await client.patch(
        f"/api/v1/committee-requests/{request_id}",
        json={"statement": "محاولة من المكتب"},
        headers=actors["office_headers"],
    )
    assert office_edit_returned.status_code == 403

    resubmit = await client.post(
        f"/api/v1/committee-requests/{request_id}/submit", headers=actors["admin_headers"]
    )
    assert resubmit.status_code == 200, resubmit.text
    assert resubmit.json()["status"] == "submitted"
    assert resubmit.json()["return_reason"] is None  # السبب يُمسح بعد إعادة الإرسال


async def test_ceo_returns_request_to_office_who_edits_and_escalates_again(
    client: AsyncClient, auth_headers, roles_by_name: dict[str, str]
) -> None:
    """قرار موثّق 2026-08-24: الرئيس التنفيذي يرجع الطلب للمكتب (غير نهائي)، يعدّل المكتب ويرفعه ثانية."""
    actors = await _setup_actors(client, auth_headers, roles_by_name)
    create = await client.post(
        "/api/v1/committee-requests",
        json=_valid_payload(actors["member_id"]),
        headers=actors["admin_headers"],
    )
    request_id = create.json()["request_id"]
    await client.post(f"/api/v1/committee-requests/{request_id}/submit", headers=actors["admin_headers"])
    await client.post(f"/api/v1/committee-requests/{request_id}/escalate", headers=actors["office_headers"])

    # لا أحد يعدّل وهي pending_approval — ولا حتى المكتب التنفيذي
    locked_edit = await client.patch(
        f"/api/v1/committee-requests/{request_id}",
        json={"statement": "محاولة تعديل وهي بانتظار الاعتماد"},
        headers=actors["office_headers"],
    )
    assert locked_edit.status_code == 409

    ret = await client.post(
        f"/api/v1/committee-requests/{request_id}/return-to-office",
        json={"return_reason": "محتاج تفاصيل أكثر عن أهداف اللجنة"},
        headers=actors["ceo_headers"],
    )
    assert ret.status_code == 200, ret.text
    assert ret.json()["status"] == "under_review"
    assert ret.json()["return_reason"] == "محتاج تفاصيل أكثر عن أهداف اللجنة"

    # المكتب يعدّل وهي under_review
    office_edit = await client.patch(
        f"/api/v1/committee-requests/{request_id}",
        json={"statement": "تفاصيل إضافية عن أهداف اللجنة"},
        headers=actors["office_headers"],
    )
    assert office_edit.status_code == 200, office_edit.text

    re_escalate = await client.post(
        f"/api/v1/committee-requests/{request_id}/escalate", headers=actors["office_headers"]
    )
    assert re_escalate.status_code == 200, re_escalate.text
    assert re_escalate.json()["status"] == "pending_approval"
    assert re_escalate.json()["return_reason"] is None

    approve = await client.post(
        f"/api/v1/committee-requests/{request_id}/approve", headers=actors["ceo_headers"]
    )
    assert approve.status_code == 200, approve.text


async def test_admin_cannot_return_request(
    client: AsyncClient, auth_headers, roles_by_name: dict[str, str]
) -> None:
    actors = await _setup_actors(client, auth_headers, roles_by_name)
    create = await client.post(
        "/api/v1/committee-requests",
        json=_valid_payload(actors["member_id"]),
        headers=actors["admin_headers"],
    )
    request_id = create.json()["request_id"]
    await client.post(f"/api/v1/committee-requests/{request_id}/submit", headers=actors["admin_headers"])

    forbidden = await client.post(
        f"/api/v1/committee-requests/{request_id}/return-to-admin",
        json={"return_reason": "محاولة من الادمن نفسه"},
        headers=actors["admin_headers"],
    )
    assert forbidden.status_code == 403


async def test_office_cannot_return_to_office(
    client: AsyncClient, auth_headers, roles_by_name: dict[str, str]
) -> None:
    """return-to-office حصرية على الرئيس التنفيذي فقط."""
    actors = await _setup_actors(client, auth_headers, roles_by_name)
    create = await client.post(
        "/api/v1/committee-requests",
        json=_valid_payload(actors["member_id"]),
        headers=actors["admin_headers"],
    )
    request_id = create.json()["request_id"]
    await client.post(f"/api/v1/committee-requests/{request_id}/submit", headers=actors["admin_headers"])
    await client.post(f"/api/v1/committee-requests/{request_id}/escalate", headers=actors["office_headers"])

    forbidden = await client.post(
        f"/api/v1/committee-requests/{request_id}/return-to-office",
        json={"return_reason": "محاولة من المكتب"},
        headers=actors["office_headers"],
    )
    assert forbidden.status_code == 403


async def test_get_committee_detail_returns_full_data(
    client: AsyncClient, auth_headers, roles_by_name: dict[str, str]
) -> None:
    """
    تغطية سطح القراءة committees_router (GET /committees/{id}) — لم يكن
    مغطّى سابقًا إلا ضمنيًا عبر GET /committees بقائمة الطلبات. تتأكد أن
    اللجنة المُنشأة تلقائيًا عند الاعتماد تحمل نفس بيانات الطلب المصدر
    (الاسم، البيان، التواريخ، الأعضاء) وrequest_id الصحيح.
    """
    actors = await _setup_actors(client, auth_headers, roles_by_name)
    create = await client.post(
        "/api/v1/committee-requests",
        json=_valid_payload(actors["member_id"], name="لجنة التدقيق"),
        headers=actors["admin_headers"],
    )
    request_id = create.json()["request_id"]
    await client.post(f"/api/v1/committee-requests/{request_id}/submit", headers=actors["admin_headers"])
    await client.post(f"/api/v1/committee-requests/{request_id}/escalate", headers=actors["office_headers"])
    approve = await client.post(
        f"/api/v1/committee-requests/{request_id}/approve", headers=actors["ceo_headers"]
    )
    assert approve.status_code == 200, approve.text

    committees = await client.get("/api/v1/committees", headers=actors["admin_headers"])
    committee_id = next(
        c["committee_id"] for c in committees.json() if c["source_request_id"] == request_id
    )

    detail = await client.get(f"/api/v1/committees/{committee_id}", headers=actors["admin_headers"])
    assert detail.status_code == 200, detail.text
    body = detail.json()
    assert body["name"] == "لجنة التدقيق"
    assert body["source_request_id"] == request_id
    assert [m["user_id"] for m in body["members"]] == [actors["member_id"]]

    not_found = await client.get(
        f"/api/v1/committees/{uuid.uuid4()}", headers=actors["admin_headers"]
    )
    assert not_found.status_code == 404


async def test_view_committees_requires_view_authorized_permission(
    client: AsyncClient, auth_headers, roles_by_name: dict[str, str]
) -> None:
    """
    committees.view_authorized مقصورة على admin (وsuper_admin) حسب
    permissions.xlsx — المكتب التنفيذي والرئيس التنفيذي لا يملكانها
    (لا يظهر لهما True بعمود "عرض اللجان المصرح بها لكل عضو"، وهو أصلًا
    مرتبط ببند BRS المستقبلي لعضوية/مناصب اللجان الفعلية، خارج نطاق Phase
    2). راجعي project_memory: phase2-committee-formation-requests.md.
    """
    actors = await _setup_actors(client, auth_headers, roles_by_name)

    forbidden_office = await client.get("/api/v1/committees", headers=actors["office_headers"])
    assert forbidden_office.status_code == 403

    forbidden_ceo = await client.get("/api/v1/committees", headers=actors["ceo_headers"])
    assert forbidden_ceo.status_code == 403

    allowed_admin = await client.get("/api/v1/committees", headers=actors["admin_headers"])
    assert allowed_admin.status_code == 200


async def _create_role_and_login(
    client: AsyncClient,
    auth_headers: dict[str, str],
    *,
    username: str,
    permission_codes: list[str],
    permission_scopes: dict[str, str],
    dep_id: str | None = None,
) -> tuple[dict[str, str], str]:
    role = await client.post(
        "/api/v1/roles",
        json={
            "name": f"role_{username}",
            "permission_codes": permission_codes,
            "permission_scopes": permission_scopes,
        },
        headers=auth_headers,
    )
    assert role.status_code == 201, role.text
    create = await client.post(
        "/api/v1/users",
        json={
            "first_name": "أ",
            "middle_name": "ب",
            "last_name": "ج",
            "username": username,
            "email": f"{username}@example.com",
            "password": "StrongPass1",
            "role_id": role.json()["role_id"],
            "dep_id": dep_id,
        },
        headers=auth_headers,
    )
    assert create.status_code == 201, create.text
    user_id = create.json()["user_id"]
    login = await client.post(
        "/api/v1/auth/login", json={"username": username, "password": "StrongPass1"}
    )
    assert login.status_code == 200, login.text
    return {"Authorization": f"Bearer {login.json()['access_token']}"}, user_id


async def _create_department(
    client: AsyncClient,
    auth_headers: dict[str, str],
    super_admin_user: User,
    name: str = "إدارة اختبار اللجان",
    code: str = "CDPT",
) -> str:
    response = await client.post(
        "/api/v1/departments",
        json={
            "name": name,
            "code": code,
            "description": None,
            "manager_user_id": str(super_admin_user.user_id),
        },
        headers=auth_headers,
    )
    assert response.status_code == 201, response.text
    return response.json()["dep_id"]


async def _create_member_with_dep(
    client: AsyncClient,
    auth_headers: dict[str, str],
    roles_by_name: dict[str, str],
    *,
    username: str,
    dep_id: str,
) -> str:
    create = await client.post(
        "/api/v1/users",
        json={
            "first_name": "أ",
            "middle_name": "ب",
            "last_name": "ج",
            "username": username,
            "email": f"{username}@example.com",
            "password": "StrongPass1",
            "role_id": roles_by_name["admin"],
            "dep_id": dep_id,
        },
        headers=auth_headers,
    )
    assert create.status_code == 201, create.text
    return create.json()["user_id"]


async def _approve_full_flow(
    client: AsyncClient, actors: dict, *, name: str, member_ids: list[str], chair_id: str
) -> str:
    """يُنفّذ دورة الحياة الكاملة (draft → submitted → pending_approval → approved) ويرجع committee_id."""
    payload = {
        "committee_name": name,
        "statement": "بيان اللجنة",
        "start_date": "2026-09-01",
        "end_date": "2026-12-01",
        "proposed_member_ids": member_ids,
        "chair_user_id": chair_id,
    }
    create = await client.post(
        "/api/v1/committee-requests", json=payload, headers=actors["admin_headers"]
    )
    assert create.status_code == 201, create.text
    request_id = create.json()["request_id"]
    await client.post(f"/api/v1/committee-requests/{request_id}/submit", headers=actors["admin_headers"])
    await client.post(f"/api/v1/committee-requests/{request_id}/escalate", headers=actors["office_headers"])
    approve = await client.post(
        f"/api/v1/committee-requests/{request_id}/approve", headers=actors["ceo_headers"]
    )
    assert approve.status_code == 200, approve.text
    return approve.json()["committee_id"]


async def test_committees_view_own_scope_limits_to_member_committees(
    client: AsyncClient, auth_headers, roles_by_name: dict[str, str]
) -> None:
    """
    مراجعة لاما 2026-08-30: صلاحية عرض اللجان بنطاق own يجب أن تقتصر فعليًا
    على اللجان التي المستخدم رئيسها أو عضو فيها — وليس كل اللجان المعتمدة
    (تصحيح الاسم المُضلِّل committees.view_authorized السابق، وتفعيل الفلتر
    الفعلي بطبقة الخدمة committee_service.list_committees/get_committee).
    """
    actors = await _setup_actors(client, auth_headers, roles_by_name)
    viewer_headers, viewer_id = await _create_role_and_login(
        client,
        auth_headers,
        username="committee_own_viewer",
        permission_codes=["committees.view"],
        permission_scopes={"committees.view": "own"},
    )

    my_committee_id = await _approve_full_flow(
        client,
        actors,
        name="لجنتي",
        member_ids=[actors["member_id"], viewer_id],
        chair_id=actors["member_id"],
    )
    other_committee_id = await _approve_full_flow(
        client,
        actors,
        name="لجنة غيري",
        member_ids=[actors["member_id"]],
        chair_id=actors["member_id"],
    )

    listed = await client.get("/api/v1/committees", headers=viewer_headers)
    assert listed.status_code == 200
    listed_ids = {c["committee_id"] for c in listed.json()}
    assert listed_ids == {my_committee_id}

    allowed = await client.get(f"/api/v1/committees/{my_committee_id}", headers=viewer_headers)
    assert allowed.status_code == 200

    forbidden = await client.get(f"/api/v1/committees/{other_committee_id}", headers=viewer_headers)
    assert forbidden.status_code == 403


async def test_chair_must_be_a_proposed_member_on_create(
    client: AsyncClient, auth_headers, roles_by_name: dict[str, str]
) -> None:
    """
    رئيس اللجنة المقترح (chair_user_id) يجب أن يكون أحد الأعضاء المقترحين
    فعليًا — قرار موثّق 2026-08-27 (فصل System Role عن Committee Role).
    التحقق مزدوج (Schema + طبقة الخدمة)؛ هذا الاختبار يغطي مسار الإنشاء.
    """
    actors = await _setup_actors(client, auth_headers, roles_by_name)
    outsider_headers, outsider_id = await _create_user_with_role(
        client, auth_headers, roles_by_name, username="cf_outsider", role_name="admin"
    )
    payload = _valid_payload(actors["member_id"])
    payload["chair_user_id"] = outsider_id  # ليس ضمن proposed_member_ids

    response = await client.post(
        "/api/v1/committee-requests", json=payload, headers=actors["admin_headers"]
    )
    assert response.status_code == 422, response.text


async def test_chair_must_remain_a_member_on_update(
    client: AsyncClient, auth_headers, roles_by_name: dict[str, str]
) -> None:
    """
    نفس القاعدة أعلاه، بمسار التعديل: لو مقدّم الطلب غيّر قائمة الأعضاء
    وأزال الرئيس الحالي منها دون تحديد رئيس جديد، يُرفض التعديل — رئيس
    اللجنة لا يبقى معلّقًا بلا وجود ضمن الأعضاء.
    """
    actors = await _setup_actors(client, auth_headers, roles_by_name)
    other_headers, other_id = await _create_user_with_role(
        client, auth_headers, roles_by_name, username="cf_other", role_name="admin"
    )
    create = await client.post(
        "/api/v1/committee-requests",
        json=_valid_payload(actors["member_id"]),
        headers=actors["admin_headers"],
    )
    request_id = create.json()["request_id"]

    # يستبدل قائمة الأعضاء بعضو آخر فقط — الرئيس المحفوظ (member_id) لم
    # يعد ضمن الأعضاء الجدد، ولم يُرسَل chair_user_id جديد بنفس الطلب.
    response = await client.patch(
        f"/api/v1/committee-requests/{request_id}",
        json={"proposed_member_ids": [other_id]},
        headers=actors["admin_headers"],
    )
    assert response.status_code == 400, response.text

    # يبقى صحيحًا لو حدّدت رئيسًا جديدًا ضمن نفس طلب التعديل.
    response_ok = await client.patch(
        f"/api/v1/committee-requests/{request_id}",
        json={"proposed_member_ids": [other_id], "chair_user_id": other_id},
        headers=actors["admin_headers"],
    )
    assert response_ok.status_code == 200, response_ok.text
    assert response_ok.json()["chair_user_id"] == other_id


async def test_chair_propagates_to_approved_committee(
    client: AsyncClient, auth_headers, roles_by_name: dict[str, str]
) -> None:
    """
    رئيس الطلب يُنسَخ تلقائيًا لرئيس اللجنة المعتمدة لحظة approve_request —
    التغطية الكاملة لتدفق "من رئيس الطلب إلى رئيس اللجنة" المطلوب فصله عن
    System Role نهائيًا.
    """
    actors = await _setup_actors(client, auth_headers, roles_by_name)
    create = await client.post(
        "/api/v1/committee-requests",
        json=_valid_payload(actors["member_id"], name="لجنة رئيس محدد"),
        headers=actors["admin_headers"],
    )
    request_id = create.json()["request_id"]
    assert create.json()["chair_user_id"] == actors["member_id"]
    assert create.json()["chair"]["user_id"] == actors["member_id"]
    # قبل الاعتماد لا توجد لجنة ناتجة بعد — لازم يكون committee_id فارغ
    # (Task #15: التنقّل الذكي من قائمة الطلبات يعتمد على هذا الحقل).
    assert create.json()["committee_id"] is None

    await client.post(f"/api/v1/committee-requests/{request_id}/submit", headers=actors["admin_headers"])
    await client.post(f"/api/v1/committee-requests/{request_id}/escalate", headers=actors["office_headers"])
    approve = await client.post(
        f"/api/v1/committee-requests/{request_id}/approve", headers=actors["ceo_headers"]
    )
    assert approve.status_code == 200, approve.text
    assert approve.json()["committee_id"] is not None

    committees = await client.get("/api/v1/committees", headers=actors["admin_headers"])
    created = next(c for c in committees.json() if c["source_request_id"] == request_id)
    assert created["chair_user_id"] == actors["member_id"]
    assert created["chair"]["user_id"] == actors["member_id"]
    # committee_id بالطلب المعاد من approve يطابق فعليًا معرّف اللجنة المُنشأة.
    assert approve.json()["committee_id"] == created["committee_id"]

    # نفس القيمة تظهر أيضًا عند إعادة جلب الطلب لاحقًا (GET منفصل)، لا فقط
    # باستجابة approve نفسها — تأكيد أن lazy="selectin" يعمل بكل مسارات القراءة.
    fetched = await client.get(f"/api/v1/committee-requests/{request_id}", headers=actors["admin_headers"])
    assert fetched.json()["committee_id"] == created["committee_id"]


async def test_committees_view_department_scope_limits_to_chair_department(
    client: AsyncClient, auth_headers, roles_by_name: dict[str, str], super_admin_user: User
) -> None:
    """
    مراجعة لاما 2026-08-30 (الجولة الثالثة): نطاق department على
    committees.view = اللجان التي **رئيسها** من نفس إدارة actor فقط —
    "لجان إدارتي" تعني اللجان اللي إدارتي تقودها، وليس أي لجنة له فيها
    عضو من إدارته (ذاك سطح منفصل أخف، راجعي اختبار
    department-members-elsewhere أدناه).
    """
    actors = await _setup_actors(client, auth_headers, roles_by_name)
    dep_a = await _create_department(client, auth_headers, super_admin_user, "إدارة أ لجان", "DPA3")
    dep_b = await _create_department(client, auth_headers, super_admin_user, "إدارة ب لجان", "DPB3")

    chair_a = await _create_member_with_dep(
        client, auth_headers, roles_by_name, username="chair_dep_a", dep_id=dep_a
    )
    chair_b = await _create_member_with_dep(
        client, auth_headers, roles_by_name, username="chair_dep_b", dep_id=dep_b
    )

    viewer_headers, _ = await _create_role_and_login(
        client,
        auth_headers,
        username="committee_dep_viewer",
        permission_codes=["committees.view"],
        permission_scopes={"committees.view": "department"},
        dep_id=dep_a,
    )

    committee_a = await _approve_full_flow(
        client, actors, name="لجنة أ", member_ids=[actors["member_id"], chair_a], chair_id=chair_a
    )
    committee_b = await _approve_full_flow(
        client, actors, name="لجنة ب", member_ids=[actors["member_id"], chair_b], chair_id=chair_b
    )

    listed = await client.get("/api/v1/committees", headers=viewer_headers)
    assert listed.status_code == 200
    assert {c["committee_id"] for c in listed.json()} == {committee_a}

    allowed = await client.get(f"/api/v1/committees/{committee_a}", headers=viewer_headers)
    assert allowed.status_code == 200

    forbidden = await client.get(f"/api/v1/committees/{committee_b}", headers=viewer_headers)
    assert forbidden.status_code == 403


async def test_committees_view_department_scope_without_department_sees_nothing(
    client: AsyncClient, auth_headers, roles_by_name: dict[str, str]
) -> None:
    """actor بنطاق department لكن بدون إدارة (dep_id=None) ما فيه إدارة يُقارَن بها — قائمة فارغة، مو خطأ."""
    actors = await _setup_actors(client, auth_headers, roles_by_name)
    viewer_headers, _ = await _create_role_and_login(
        client,
        auth_headers,
        username="committee_dep_viewer_no_dep",
        permission_codes=["committees.view"],
        permission_scopes={"committees.view": "department"},
    )
    await _approve_full_flow(
        client,
        actors,
        name="لجنة عشوائية",
        member_ids=[actors["member_id"]],
        chair_id=actors["member_id"],
    )

    listed = await client.get("/api/v1/committees", headers=viewer_headers)
    assert listed.status_code == 200
    assert listed.json() == []


async def test_department_members_elsewhere_lists_cross_department_participation(
    client: AsyncClient, auth_headers, roles_by_name: dict[str, str], super_admin_user: User
) -> None:
    """
    مراجعة لاما 2026-08-30 (الجولة الثالثة): موظف إدارة أ عضو بلجنة رئيسها
    من إدارة ب يظهر بقائمة "موظفو إدارتي بلجان أخرى" لرئيس إدارة أ — سطر
    تعريفي فقط (اسم الموظف/اللجنة/الإدارة)، مو وصول كامل للجنة. لجنة تقودها
    إدارة أ نفسها لا تظهر هنا إطلاقًا (تظهر بالقائمة الرئيسية بنطاق department).
    """
    actors = await _setup_actors(client, auth_headers, roles_by_name)
    dep_a = await _create_department(client, auth_headers, super_admin_user, "إدارة أ٢", "DPA4")
    dep_b = await _create_department(client, auth_headers, super_admin_user, "إدارة ب٢", "DPB4")

    chair_b = await _create_member_with_dep(
        client, auth_headers, roles_by_name, username="chair_dep_b2", dep_id=dep_b
    )
    chair_a = await _create_member_with_dep(
        client, auth_headers, roles_by_name, username="chair_dep_a2", dep_id=dep_a
    )
    employee_a = await _create_member_with_dep(
        client, auth_headers, roles_by_name, username="employee_dep_a2", dep_id=dep_a
    )

    viewer_headers, _ = await _create_role_and_login(
        client,
        auth_headers,
        username="committee_dep_viewer2",
        permission_codes=["committees.view"],
        permission_scopes={"committees.view": "department"},
        dep_id=dep_a,
    )

    elsewhere_committee = await _approve_full_flow(
        client,
        actors,
        name="لجنة مشتركة",
        member_ids=[chair_b, employee_a],
        chair_id=chair_b,
    )
    same_dep_committee = await _approve_full_flow(
        client,
        actors,
        name="لجنة إدارتي",
        member_ids=[chair_a, employee_a],
        chair_id=chair_a,
    )

    result = await client.get("/api/v1/committees/department-members-elsewhere", headers=viewer_headers)
    assert result.status_code == 200
    rows = result.json()
    ids = {r["committee_id"] for r in rows}
    assert elsewhere_committee in ids
    assert same_dep_committee not in ids  # لجنة إدارتها نفسها لا تظهر هنا — تظهر بالقائمة الرئيسية.

    row = next(r for r in rows if r["committee_id"] == elsewhere_committee)
    assert row["committee_name"] == "لجنة مشتركة"
    assert row["department_name"] == "إدارة ب٢"
    assert row["member"]["user_id"] == employee_a

    # التصفية النصية تشتغل على اسم اللجنة/اسم الإدارة.
    filtered = await client.get(
        "/api/v1/committees/department-members-elsewhere",
        params={"search": "مشتركة"},
        headers=viewer_headers,
    )
    assert filtered.status_code == 200
    assert {r["committee_id"] for r in filtered.json()} == {elsewhere_committee}

    empty = await client.get(
        "/api/v1/committees/department-members-elsewhere",
        params={"search": "اسم غير موجود إطلاقًا"},
        headers=viewer_headers,
    )
    assert empty.status_code == 200
    assert empty.json() == []

