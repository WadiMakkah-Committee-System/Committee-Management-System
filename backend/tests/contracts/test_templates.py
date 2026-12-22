"""
اختبارات القوالب التي يضيفها المراجع القانوني (templates.py — c0002_templates.sql).

تنبيه أمان: تعمل فقط على قاعدة محلية (حماية conftest.py)، وتحتاج تطبيق
migrations/c0001_contracts.sql ثم c0002_templates.sql عليها.
"""

import copy

import pytest
import pytest_asyncio
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient, Response
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError

from app.api.v1.router import api_router
from app.core.modules import registry
from app.db.session import AsyncSessionLocal
from app.modules.contracts.api import router as contracts_router
from app.modules.contracts.templates_api import router as templates_router

import test_contracts as base  # noqa: I001 — نفس مجلد الاختبارات

URL = "/api/v1/contract-templates"
PARENT = base.PARENT
Headers = base.Headers
MakeUser = base.MakeUser
make_user = base.make_user


def _build_app() -> FastAPI:
    app = FastAPI()
    app.include_router(api_router)
    app.include_router(contracts_router, prefix="/api/v1")
    app.include_router(templates_router, prefix="/api/v1")
    return app


@pytest_asyncio.fixture
async def api(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr(registry, "ENABLED_MODULES", frozenset({"contracts"}))
    async with AsyncClient(transport=ASGITransport(app=_build_app()), base_url="http://test") as ac:
        yield ac


def _source(fixed: str = " بما يلي.") -> dict:
    party = "[اسم الطرف الثاني]"
    return {
        "sections": [
            {
                "id": "s0",
                "title": "المقدمة",
                "blocks": [
                    {
                        "type": "paragraph", "id": "b1", "heading": 0, "number": "",
                        "spans": [{"text": "يلتزم "}, {"text": party, "fieldId": "f0001"}, {"text": fixed}],
                    }
                ],
            },
            {
                "id": "s1",
                "title": "المادة الأولى",
                "blocks": [
                    {"type": "paragraph", "id": "b2", "heading": 2, "number": "", "spans": [{"text": "المادة الأولى"}]},
                    {
                        "type": "table", "id": "b3",
                        "rows": [[{"colSpan": 1, "rowSpan": 1, "continuation": False, "blocks": [
                            {"type": "paragraph", "id": "b4", "heading": 0, "number": "",
                             "spans": [{"text": "المدة: "}, {"text": "سنة", "fieldId": "f0002"}]},
                        ]}]],
                    },
                ],
            },
        ],
        "fields": [
            {"id": "f0001", "sectionId": "s0", "paragraphId": "b1", "kind": "input", "original": party,
             "context": "", "label": party, "link": True},
            {"id": "f0002", "sectionId": "s1", "paragraphId": "b4", "kind": "variable", "original": "سنة",
             "context": "", "label": "مدة العقد"},
        ],
        # الخادم يتجاهل هوية القالب القادمة من المتصفح ويضع هويته.
        "id": "mof-supply", "categoryId": "supply", "version": "x",
    }


def _payload(**extra) -> dict:
    return {
        "name": "اتفاقية تجربة", "group": "legal", "fileName": "اتفاقية.docx", "fileSha256": "a" * 64,
        "document": {"kept": []}, "source": _source(), **extra,
    }


async def _create(api: AsyncClient, headers: Headers, **extra) -> dict:
    created = await api.post(URL, json=_payload(**extra), headers=headers)
    assert created.status_code == 201, created.text
    return created.json()


async def _publish(api: AsyncClient, headers: Headers, row: dict) -> Response:
    return await api.post(f"{URL}/{row['id']}/publish", json={"revision": row["revision"]}, headers=headers)


async def _contract(api: AsyncClient, headers: Headers, key: str, version: str = "v1") -> Response:
    content = base._content()
    content["template"] = {"templateId": key, "version": version, "categoryId": "company"}
    content["data"]["mof"]["templateId"] = key
    return await base._save(api, headers, str(__import__("uuid").uuid4()), content, 0)


async def test_only_reviewers_prepare_templates(api: AsyncClient, make_user: MakeUser) -> None:
    creator = await make_user("creator", PARENT, access="all", create="all", manage="all")
    reviewer = await make_user("reviewer", PARENT, access="all", review="own")
    assert (await api.post(URL, json=_payload(), headers=creator)).status_code == 403

    row = await _create(api, reviewer)
    assert row["status"] == "draft" and row["version"] == 1 and row["key"].startswith("custom-")
    source = row["source"]
    assert (source["id"], source["version"], source["categoryId"]) == (row["key"], "v1", "company")
    assert source["source"]["publisher"] == "شركة وادي مكة للتقنية"
    assert source["source"]["sha256"] == ""

    # المسودة لا يراها إلا المراجع، والموظف ما يحتاج نسخة العمل.
    assert [r["id"] for r in (await api.get(URL, headers=creator)).json()] == []
    listed = (await api.get(URL, headers=reviewer)).json()
    assert [r["id"] for r in listed] == [row["id"]] and listed[0]["document"] == {"kept": []}


async def test_draft_lifecycle_and_publish(api: AsyncClient, make_user: MakeUser) -> None:
    creator = await make_user("creator", PARENT, access="all", create="all")
    reviewer = await make_user("reviewer", PARENT, access="all", review="all")
    row = await _create(api, reviewer)

    body = {"revision": 1, "name": "اتفاقية معدلة", "group": "hr", "document": {"kept": []}, "source": _source(" فقط.")}
    saved = await api.put(f"{URL}/{row['id']}", json=body, headers=reviewer)
    assert saved.status_code == 200, saved.text
    assert (saved.json()["revision"], saved.json()["name"], saved.json()["group"]) == (2, "اتفاقية معدلة", "hr")
    assert (await api.put(f"{URL}/{row['id']}", json=body, headers=reviewer)).status_code == 409

    published = await _publish(api, reviewer, saved.json())
    assert published.status_code == 200, published.text
    out = published.json()
    assert out["status"] == "published" and out["publishedBy"] and len(out["source"]["source"]["sha256"]) == 64

    # المعتمد ثابت: لا حفظ ولا حذف.
    again = {**body, "revision": out["revision"]}
    assert (await api.put(f"{URL}/{row['id']}", json=again, headers=reviewer)).status_code == 409
    gone = await api.delete(f"{URL}/{row['id']}", params={"revision": out["revision"]}, headers=reviewer)
    assert gone.status_code == 409

    seen = (await api.get(URL, headers=creator)).json()
    assert [r["id"] for r in seen] == [row["id"]] and "document" not in seen[0]


async def test_publish_needs_personal_data_removed_or_kept(api: AsyncClient, make_user: MakeUser) -> None:
    reviewer = await make_user("reviewer", PARENT, access="all", review="all")
    row = await _create(api, reviewer, source=_source(" جوال ٠٥٥٥١٢٣٤٥٦ وبريد a.b@example.com."))
    blocked = await _publish(api, reviewer, row)
    assert blocked.status_code == 400 and "0555123456" in blocked.text and "a.b@example.com" in blocked.text

    body = {"revision": row["revision"], "name": row["name"], "group": "legal",
            "document": {"kept": ["0555123456", "a.b@example.com"]}, "source": _source(" جوال ٠٥٥٥١٢٣٤٥٦ وبريد a.b@example.com.")}
    kept = await api.put(f"{URL}/{row['id']}", json=body, headers=reviewer)
    assert (await _publish(api, reviewer, kept.json())).status_code == 200


async def test_personal_data_in_editable_text_blocks_publish(api: AsyncClient, make_user: MakeUser) -> None:
    """النص القابل للتعديل يظهر في كل عقد كما هو، فيُفحص مثل الثابت؛ نص خانة التعبئة اسمها فلا يُفحص."""
    reviewer = await make_user("reviewer", PARENT, access="all", review="all")
    source = _source()
    source["sections"][1]["blocks"][1]["rows"][0][0]["blocks"][0]["spans"][1]["text"] = "سنة، جوال ٠٥٥٥١٢٣٤٥٦"
    source["fields"][0]["original"] = source["fields"][0]["label"] = "[a.b@example.com]"
    source["sections"][0]["blocks"][0]["spans"][1]["text"] = "[a.b@example.com]"
    row = await _create(api, reviewer, source=source)
    blocked = await _publish(api, reviewer, row)
    assert blocked.status_code == 400 and "0555123456" in blocked.text and "a.b@example.com" not in blocked.text


@pytest.mark.parametrize(
    "break_source",
    [
        lambda s: s.update(sections=[]),
        lambda s: s["fields"].append({**s["fields"][0], "id": "f0009"}),
        lambda s: s["sections"][0]["blocks"][0]["spans"][0].update(auto="articles"),
        lambda s: s["fields"][1].update(paragraphId="b1"),
        lambda s: s["fields"][0].update(kind="select"),
    ],
)
async def test_invalid_template_is_rejected(api: AsyncClient, make_user: MakeUser, break_source) -> None:
    reviewer = await make_user("reviewer", PARENT, access="all", review="all")
    source = copy.deepcopy(_source())
    break_source(source)
    assert (await api.post(URL, json=_payload(source=source), headers=reviewer)).status_code == 400


async def test_new_version_keeps_the_old_one(api: AsyncClient, make_user: MakeUser) -> None:
    reviewer = await make_user("reviewer", PARENT, access="all", review="all")
    first = await _create(api, reviewer)
    assert (await api.post(URL, json=_payload(baseKey=first["key"]), headers=reviewer)).status_code == 404
    assert (await _publish(api, reviewer, first)).status_code == 200

    second = await _create(api, reviewer, baseKey=first["key"])
    assert (second["key"], second["version"], second["source"]["version"]) == (first["key"], 2, "v2")
    # مسودة واحدة لكل قالب.
    assert (await api.post(URL, json=_payload(baseKey=first["key"]), headers=reviewer)).status_code == 409
    assert (await _publish(api, reviewer, second)).status_code == 200
    statuses = {(r["version"], r["status"]) for r in (await api.get(URL, headers=reviewer)).json()}
    assert statuses == {(1, "published"), (2, "published")}


async def test_contracts_only_from_offered_templates(api: AsyncClient, make_user: MakeUser) -> None:
    creator = await make_user("creator", PARENT, access="all", create="all")
    reviewer = await make_user("reviewer", PARENT, access="all", review="all")
    row = await _create(api, reviewer)
    key = row["key"]
    assert (await _contract(api, creator, key)).status_code == 400  # مسودة
    published = (await _publish(api, reviewer, row)).json()
    made = await _contract(api, creator, key)
    assert made.status_code == 200, made.text
    assert (await _contract(api, creator, key, "v2")).status_code == 400
    assert (await _contract(api, creator, "custom-000000000000")).status_code == 400

    retired = await api.post(f"{URL}/{published['id']}/retire", headers=reviewer)
    assert retired.status_code == 200 and retired.json()["status"] == "retired"
    assert (await _contract(api, creator, key)).status_code == 400
    # العقد القائم يبقى، والقالب الموقوف يبقى ظاهرًا لعرض نصه.
    contract_id = made.json()["contract"]["id"]
    assert (await api.get(f"/api/v1/contracts/{contract_id}", headers=creator)).status_code == 200
    assert [r["status"] for r in (await api.get(URL, headers=creator)).json()] == ["retired"]
    assert (await api.post(f"{URL}/{published['id']}/retire", headers=reviewer)).status_code == 409
    assert (await api.post(f"{URL}/{published['id']}/retire", headers=creator)).status_code == 403

    assert (await api.post(f"{URL}/{published['id']}/restore", headers=reviewer)).status_code == 200
    assert (await _contract(api, creator, key)).status_code == 200


async def test_delete_draft(api: AsyncClient, make_user: MakeUser) -> None:
    reviewer = await make_user("reviewer", PARENT, access="all", review="all")
    row = await _create(api, reviewer)
    assert (await api.delete(f"{URL}/{row['id']}", params={"revision": 9}, headers=reviewer)).status_code == 409
    assert (await api.delete(f"{URL}/{row['id']}", params={"revision": 1}, headers=reviewer)).status_code == 204
    assert (await api.get(URL, headers=reviewer)).json() == []


async def test_published_text_is_fixed_in_the_database(api: AsyncClient, make_user: MakeUser) -> None:
    reviewer = await make_user("reviewer", PARENT, access="all", review="all")
    row = await _create(api, reviewer)
    assert (await _publish(api, reviewer, row)).status_code == 200
    async with AsyncSessionLocal() as db:
        with pytest.raises(DBAPIError, match="القالب المعتمد ثابت"):
            await db.execute(
                text("UPDATE ctr_templates SET source = '{}'::jsonb WHERE template_row_id = :id"), {"id": row["id"]}
            )
        await db.rollback()
        with pytest.raises(DBAPIError, match="لا يُحذف إلا القالب المسودة"):
            await db.execute(text("DELETE FROM ctr_templates WHERE template_row_id = :id"), {"id": row["id"]})
        await db.rollback()
