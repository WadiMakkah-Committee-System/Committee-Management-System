"""
اختبارات وحدة الحوكمة — المرحلة 3: إحالة القرارات المعتمدة.

تنبيه أمان: تعمل فقط على قاعدة Docker المحلية (حماية conftest.py)، وتحتاج
migrations g0001 و g0002 و g0003 للوحدة. التخزين وهمي (conftest).

نفس عالم المرحلة 2 (_world): المجلس (أمين سره pm_m2) ← لجنة الاستثمار والرئيس التنفيذي.
القرارات تُنشأ مباشرة في القاعدة (معتمد/معلّق) لأن مسار اعتمادها نفسه مُختبر في النواة.
"""

import uuid
from datetime import date

from httpx import ASGITransport, AsyncClient

from app.db.session import AsyncSessionLocal
from app.models.committee import Committee
from app.models.decision import Decision, DecisionClassification, DecisionStatus
from tests.governance.test_governance_tasks import GOV, _build_app, _world, gov_client  # noqa: F401

REF = f"{GOV}/referrals"


async def _decision(committee_id: str, *, status: DecisionStatus = DecisionStatus.approved) -> str:
    """قرار نهائي في لجنة معيّنة بالحالة المطلوبة (منشئه رئيس اللجنة)."""
    async with AsyncSessionLocal() as db:
        committee = await db.get(Committee, uuid.UUID(committee_id))
        decision = Decision(
            committee_id=committee.committee_id,
            title="اعتماد خطة الاستثمار 2027",
            classification=DecisionClassification.final,
            status=status,
            start_date=date(2026, 12, 1),
            end_date=date(2027, 12, 1),
            created_by=committee.chair_user_id,
        )
        db.add(decision)
        await db.commit()
        return str(decision.decision_id)


async def test_module_disabled_returns_404(auth_headers) -> None:
    async with AsyncClient(transport=ASGITransport(app=_build_app()), base_url="http://test") as ac:
        assert (await ac.get(REF, headers=auth_headers)).status_code == 404


async def test_referral_flow(client, gov_client, auth_headers, roles_by_name) -> None:
    w = await _world(client, gov_client, auth_headers, roles_by_name)
    decision_id = await _decision(w["board_id"])

    # لوحة صفحة القرار: أمين سر المجلس يقدر يحيل للجنة الاستثمار والرئيس التنفيذي.
    panel = (await gov_client.get(f"{REF}/decision/{decision_id}", headers=w["board_sec"])).json()
    assert panel["can_refer"] is True
    assert {t["entity_id"] for t in panel["targets"]} == {w["invest"], w["ceo"]}
    # عضو المجلس العادي: لا شيء.
    member_panel = (await gov_client.get(f"{REF}/decision/{decision_id}", headers=w["board_mem"])).json()
    assert member_panel == {"can_refer": False, "targets": [], "referrals": []}
    denied = await gov_client.post(
        REF, json={"decision_id": decision_id, "to_entity_id": w["invest"]}, headers=w["board_mem"]
    )
    assert denied.status_code == 403

    created = await gov_client.post(
        REF,
        json={"decision_id": decision_id, "to_entity_id": w["invest"], "note": "  للعلم والتنفيذ  "},
        headers=w["board_sec"],
    )
    assert created.status_code == 201, created.text
    referral = created.json()
    rid = referral["referral_id"]
    assert referral["note"] == "للعلم والتنفيذ" and referral["referrer"]["full_name"]
    assert referral["decision"]["title"] == "اعتماد خطة الاستثمار 2027" and referral["my_side"] == "outgoing"

    # تكرار لنفس الجهة ⇐ 409، واختفاؤها من الجهات المتاحة.
    again = await gov_client.post(REF, json={"decision_id": decision_id, "to_entity_id": w["invest"]}, headers=w["board_sec"])
    assert again.status_code == 409
    panel = (await gov_client.get(f"{REF}/decision/{decision_id}", headers=w["board_sec"])).json()
    assert [t["entity_id"] for t in panel["targets"]] == [w["ceo"]] and len(panel["referrals"]) == 1

    # مرفق اختياري من المُحيل فقط.
    up = await gov_client.post(
        f"{REF}/{rid}/attachments", files={"file": ("نص القرار.pdf", b"%PDF-ref", "application/pdf")}, headers=w["board_sec"]
    )
    assert up.status_code == 201, up.text
    no_upload = await gov_client.post(
        f"{REF}/{rid}/attachments", files={"file": ("x.pdf", b"%PDF", "application/pdf")}, headers=w["inv_sec"]
    )
    assert no_upload.status_code == 403

    # أعضاء الجهة المستلمة يرونها للاطلاع، وينزّلون المرفق.
    incoming = (await gov_client.get(f"{REF}?side=incoming", headers=w["inv_mem"])).json()
    assert [r["referral_id"] for r in incoming] == [rid] and incoming[0]["can_attach"] is False
    detail = (await gov_client.get(f"{REF}/{rid}", headers=w["inv_sec"])).json()
    assert detail["from_entity"]["entity_id"] == w["board"] and len(detail["attachments"]) == 1
    aid = detail["attachments"][0]["attachment_id"]
    download = await gov_client.get(f"{REF}/{rid}/attachments/{aid}/download", headers=w["inv_mem"])
    assert download.status_code == 200 and download.content == b"%PDF-ref"

    # من خارج الطرفين ⇐ 404.
    for headers in (w["outsider"], w["board_mem"], w["ceo_user"]):
        assert (await gov_client.get(f"{REF}/{rid}", headers=headers)).status_code == 404
    assert (await gov_client.get(REF, headers=w["outsider"])).json() == []

    # لا مسار لتعديل أو رد أو حذف.
    assert (await gov_client.patch(f"{REF}/{rid}", json={"note": "x"}, headers=w["board_sec"])).status_code == 405
    assert (await gov_client.delete(f"{REF}/{rid}", headers=w["board_sec"])).status_code == 405


async def test_referral_rules(client, gov_client, auth_headers, roles_by_name) -> None:
    w = await _world(client, gov_client, auth_headers, roles_by_name)
    pending = await _decision(w["board_id"], status=DecisionStatus.pending)
    # قرار غير معتمد ⇐ 400، ولا يظهر زر الإحالة.
    assert (await gov_client.get(f"{REF}/decision/{pending}", headers=w["board_sec"])).json()["can_refer"] is False
    r = await gov_client.post(REF, json={"decision_id": pending, "to_entity_id": w["invest"]}, headers=w["board_sec"])
    assert r.status_code == 400

    # قرار لجنة الاستثمار لا يُحال للمجلس (لا مسار للأعلى).
    invest_decision = await _decision(w["invest_id"])
    up = await gov_client.post(REF, json={"decision_id": invest_decision, "to_entity_id": w["board"]}, headers=w["inv_sec"])
    assert up.status_code == 400
    ok = await gov_client.post(REF, json={"decision_id": invest_decision, "to_entity_id": w["ceo"]}, headers=w["inv_sec"])
    assert ok.status_code == 201, ok.text
    # الرئيس التنفيذي (جهة شخص) يراها، ولجنة الاستثمار المُحيلة تراها "صادرة".
    assert [x["my_side"] for x in (await gov_client.get(REF, headers=w["ceo_user"])).json()] == ["incoming"]
    assert [x["my_side"] for x in (await gov_client.get(REF, headers=w["inv_sec"])).json()] == ["outgoing"]

    # قرار غير موجود ⇐ 404. والمسار المعطّل للقرارات ⇐ لا إحالة.
    missing = await gov_client.post(
        REF, json={"decision_id": "00000000-0000-0000-0000-000000000000", "to_entity_id": w["ceo"]}, headers=w["board_sec"]
    )
    assert missing.status_code == 404
    routes = (await gov_client.get(f"{GOV}/routes", headers=auth_headers)).json()
    board_ceo = next(x for x in routes if x["from_entity"]["entity_id"] == w["board"] and x["to_entity"]["entity_id"] == w["ceo"])
    patched = await gov_client.patch(f"{GOV}/routes/{board_ceo['rule_id']}", json={"allow_decision": False}, headers=auth_headers)
    assert patched.status_code == 200, patched.text
    board_decision = await _decision(w["board_id"])
    blocked = await gov_client.post(REF, json={"decision_id": board_decision, "to_entity_id": w["ceo"]}, headers=w["board_sec"])
    assert blocked.status_code == 400
