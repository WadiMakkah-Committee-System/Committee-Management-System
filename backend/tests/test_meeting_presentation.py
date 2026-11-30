"""
الهدف:
اختبارات "عرض للحضور" داخل غرفة الاجتماع (طلب 2026-11-30):
- GET /meetings/{id}/attachments/{doc}/preview: PDF والصور كما هي، Word/PowerPoint
  تتحول لـPDF مرة واحدة وتُحفظ، الأنواع غير المدعومة 415، والصلاحيات.
- أحداث القناة اللحظية presentation.start/page/stop: الصلاحية (رئيس اللجنة فقط)،
  التحقق من الملف، الحالة بـroom.state، وإنهاء العرض لما يخرج العارض.
- تحويل حقيقي بـLibreOffice (يُتخطّى لو غير مثبّت على جهاز الاختبار).

البريد لا يُرسل فعليًا، والتخزين وهمي (conftest.py).
"""

import asyncio
import io
import json
import os
import uuid
from datetime import UTC, date, datetime, timedelta

import pytest
from httpx import AsyncClient
from pypdf import PdfReader
from sqlalchemy import delete, select, update

from app.core import office_converter, socketio_server
from app.core.redis_client import redis_client
from app.db.session import AsyncSessionLocal
from app.models.committee import Committee
from app.models.role import Permission, Role, RolePermission
from app.models.user import User
from app.services import notification_service, user_service
from tests.test_meetings import _create_approved_committee, _grant_committee_role_permissions


def _iso(value: datetime) -> str:
    return value.isoformat().replace("+00:00", "Z")


@pytest.fixture(autouse=True)
def _no_emails(monkeypatch: pytest.MonkeyPatch) -> None:
    async def noop(*_args, **_kwargs) -> None:
        return None

    monkeypatch.setattr(notification_service, "notify_meeting_created", noop)
    monkeypatch.setattr(notification_service, "notify_agenda_item_attachments_added", noop)


@pytest.fixture
async def ctx(client: AsyncClient, auth_headers, roles_by_name: dict[str, str], super_admin_user: User) -> dict:
    context = await _create_approved_committee(client, auth_headers, roles_by_name)
    await _grant_committee_role_permissions(
        ["meetings.attachments.add", "meetings.attachments.view", "meetings.attachments.delete"], slug="chair"
    )
    await _grant_committee_role_permissions(["meetings.attachments.view"], slug="member")
    async with AsyncSessionLocal() as db:
        await db.execute(
            update(Committee)
            .where(Committee.committee_id == context["committee_id"])
            .values(start_date=date.today() - timedelta(days=30), end_date=date.today() + timedelta(days=365))
        )
        await db.commit()
    return context


async def _meeting_with_files(client: AsyncClient, ctx: dict, files: list[tuple[str, bytes, str]]) -> dict:
    """ينشئ اجتماعًا ببند واحد ويرفق الملفات بالبند. يرجع {meeting_id, item_id, docs: {اسم: معرّف}}."""
    start = datetime.now(UTC) + timedelta(days=3)
    payload = {
        "committee_id": ctx["committee_id"],
        "title": "اجتماع العرض",
        "mode": "remote",
        "scheduled_at": _iso(start),
        "scheduled_end_at": _iso(start + timedelta(hours=1)),
        "agenda_items": [{"title": "البند الأول"}],
    }
    response = await client.post(
        "/api/v1/meetings/with-attachments",
        data={"payload": json.dumps(payload), "agenda_file_indexes": ["0"] * len(files)},
        files=[("agenda_files", f) for f in files],
        headers=ctx["chair_headers"],
    )
    assert response.status_code == 201, response.text
    meeting = response.json()["meeting"]
    listed = await client.get(f"/api/v1/meetings/{meeting['meeting_id']}/attachments", headers=ctx["chair_headers"])
    return {
        "meeting_id": meeting["meeting_id"],
        "item_id": meeting["agenda_items"][0]["agenda_item_id"],
        "docs": {a["file_name"]: a["document_id"] for a in listed.json()},
    }


def _preview_url(meeting: dict, name: str) -> str:
    return f"/api/v1/meetings/{meeting['meeting_id']}/attachments/{meeting['docs'][name]}/preview"


# ============================== نسخة العرض (REST) ==============================


async def test_preview_pdf_and_image_pass_through_and_unsupported_is_415(client: AsyncClient, ctx: dict) -> None:
    meeting = await _meeting_with_files(
        client,
        ctx,
        [
            ("plan.pdf", b"%PDF plan", "application/pdf"),
            ("photo.png", b"\x89PNG photo", "image/png"),
            ("sheet.xlsx", b"xlsx", "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"),
        ],
    )

    pdf = await client.get(_preview_url(meeting, "plan.pdf"), headers=ctx["member_headers"])
    assert pdf.status_code == 200
    assert pdf.content == b"%PDF plan"
    assert pdf.headers["content-type"] == "application/pdf"
    assert pdf.headers["content-disposition"].startswith("inline;")
    assert "private" in pdf.headers["cache-control"]

    image = await client.get(_preview_url(meeting, "photo.png"), headers=ctx["member_headers"])
    assert image.status_code == 200 and image.headers["content-type"] == "image/png"

    excel = await client.get(_preview_url(meeting, "sheet.xlsx"), headers=ctx["member_headers"])
    assert excel.status_code == 415


async def test_preview_requires_attachment_view_and_same_meeting(client: AsyncClient, ctx: dict) -> None:
    meeting = await _meeting_with_files(client, ctx, [("plan.pdf", b"%PDF plan", "application/pdf")])
    outsider = await client.get(_preview_url(meeting, "plan.pdf"), headers=ctx["outsider_headers"])
    assert outsider.status_code == 403

    other = await _meeting_with_files(client, ctx, [("other.pdf", b"%PDF other", "application/pdf")])
    wrong = await client.get(
        f"/api/v1/meetings/{meeting['meeting_id']}/attachments/{other['docs']['other.pdf']}/preview",
        headers=ctx["chair_headers"],
    )
    assert wrong.status_code == 404


async def test_preview_office_converts_once_then_uses_saved_copy(
    client: AsyncClient, ctx: dict, monkeypatch: pytest.MonkeyPatch
) -> None:
    calls: list[str] = []

    async def fake_convert(content: bytes, extension: str) -> bytes:
        calls.append(extension)
        return b"%PDF converted " + content

    monkeypatch.setattr(office_converter, "is_available", lambda: True)
    monkeypatch.setattr(office_converter, "convert_to_pdf", fake_convert)
    meeting = await _meeting_with_files(
        client,
        ctx,
        [("عرض الميزانية.pptx", b"pptx-bytes", "application/vnd.openxmlformats-officedocument.presentationml.presentation")],
    )

    first = await client.get(_preview_url(meeting, "عرض الميزانية.pptx"), headers=ctx["member_headers"])
    second = await client.get(_preview_url(meeting, "عرض الميزانية.pptx"), headers=ctx["chair_headers"])
    assert first.status_code == 200 and second.status_code == 200
    assert first.content == second.content == b"%PDF converted pptx-bytes"
    assert first.headers["content-type"] == "application/pdf"
    assert calls == ["pptx"]  # تحويل واحد فقط — الثاني من النسخة المحفوظة


async def test_preview_office_unavailable_or_broken(client: AsyncClient, ctx: dict, monkeypatch: pytest.MonkeyPatch) -> None:
    meeting = await _meeting_with_files(
        client,
        ctx,
        [
            ("a.docx", b"docx-a", "application/vnd.openxmlformats-officedocument.wordprocessingml.document"),
            ("b.docx", b"docx-b", "application/vnd.openxmlformats-officedocument.wordprocessingml.document"),
        ],
    )
    monkeypatch.setattr(office_converter, "is_available", lambda: False)
    unavailable = await client.get(_preview_url(meeting, "a.docx"), headers=ctx["chair_headers"])
    assert unavailable.status_code == 503

    async def broken(content: bytes, extension: str) -> bytes:
        raise office_converter.OfficeConversionFailedError("broken")

    monkeypatch.setattr(office_converter, "is_available", lambda: True)
    monkeypatch.setattr(office_converter, "convert_to_pdf", broken)
    failed = await client.get(_preview_url(meeting, "b.docx"), headers=ctx["chair_headers"])
    assert failed.status_code == 422


@pytest.mark.skipif(not office_converter.is_available(), reason="LibreOffice غير مثبّت على جهاز الاختبار")
async def test_real_libreoffice_converts_arabic_docx() -> None:
    from docx import Document as DocxDocument

    doc = DocxDocument()
    doc.add_heading("جدول أعمال الاجتماع", level=1)
    doc.add_paragraph("البند الأول: مراجعة الميزانية")
    doc.add_page_break()
    doc.add_paragraph("البند الثاني: الخطة السنوية")
    buffer = io.BytesIO()
    doc.save(buffer)

    pdf = await office_converter.convert_to_pdf(buffer.getvalue(), "docx")
    reader = PdfReader(io.BytesIO(pdf))
    assert len(reader.pages) == 2


def _process_running(pid: int) -> bool:
    """شغّالة فعلًا؟ (عملية ميتة ما جمعها نظام التشغيل بعد "zombie" تُعتبر منتهية)."""
    try:
        with open(f"/proc/{pid}/stat", encoding="utf-8") as fh:
            return fh.read().rsplit(")", 1)[-1].split()[0] != "Z"
    except FileNotFoundError:
        return False


@pytest.mark.skipif(not os.path.isdir("/proc"), reason="يحتاج /proc (Linux)")
async def test_converter_timeout_kills_libreoffice_and_its_children(
    monkeypatch: pytest.MonkeyPatch, tmp_path
) -> None:
    """
    تحويل معلّق: مثل soffice الحقيقي (غلاف يشغّل soffice.bin كعملية فرعية) — بعد
    المهلة ما يبقى ولا عملية شغّالة بالخادم.
    """
    marker = tmp_path / "child.pid"
    fake = tmp_path / "soffice"
    fake.write_text(f"#!/bin/sh\nsleep 300 &\necho $! > {marker}\nwait\n")
    fake.chmod(0o755)
    monkeypatch.setattr(office_converter, "_soffice_path", lambda: str(fake))
    monkeypatch.setattr(office_converter, "_TIMEOUT_SECONDS", 1)
    with pytest.raises(office_converter.OfficeConversionFailedError):
        await office_converter.convert_to_pdf(b"x", "docx")
    child_pid = int(marker.read_text().strip())
    await asyncio.sleep(0.2)
    assert not _process_running(child_pid)  # العملية الفرعية انقتلت مع الغلاف


async def test_converter_without_libreoffice_raises_unavailable(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(office_converter, "_soffice_path", lambda: None)
    assert office_converter.is_available() is False
    with pytest.raises(office_converter.OfficeConverterUnavailableError):
        await office_converter.convert_to_pdf(b"x", "docx")


async def test_image_media_type_comes_from_extension_not_upload_mime(client: AsyncClient, ctx: dict) -> None:
    # المتصفح أرسل mime مزوّر (SVG) لملف امتداده png ⇒ يُرسل كـpng فقط.
    meeting = await _meeting_with_files(client, ctx, [("photo.png", b"\x89PNG fake", "image/svg+xml")])
    response = await client.get(_preview_url(meeting, "photo.png"), headers=ctx["member_headers"])
    assert response.status_code == 200
    assert response.headers["content-type"] == "image/png"


async def _revoke_committee_role_permission(code: str, *, slug: str) -> None:
    """يسحب صلاحية من دور اللجنة (اختبار فقط — تُعاد بنهاية الاختبار)."""
    async with AsyncSessionLocal() as db:
        role_id = (await db.execute(select(Role.role_id).where(Role.committee_role_slug == slug))).scalar_one()
        perm_id = (await db.execute(select(Permission.permission_id).where(Permission.code == code))).scalar_one()
        await db.execute(
            delete(RolePermission).where(RolePermission.role_id == role_id, RolePermission.permission_id == perm_id)
        )
        await db.commit()


async def test_presented_file_opens_for_attendee_without_attachment_view(client: AsyncClient, ctx: dict) -> None:
    """
    عضو بلا "عرض المرفقات" (ممكن بالإنتاج حسب منح شاشة الأدوار) يفتح الملف المعروض
    الآن فقط — مثل مشاركة الشاشة — وما يفتح غيره. ومن خارج اللجنة ممنوع دائمًا.
    """
    meeting = await _meeting_with_files(
        client,
        ctx,
        [("plan.pdf", b"%PDF plan", "application/pdf"), ("other.pdf", b"%PDF other", "application/pdf")],
    )
    await _grant_committee_role_permissions(["meetings.join"], slug="member")
    await _revoke_committee_role_permission("meetings.attachments.view", slug="member")
    key = socketio_server._presentation_key(meeting["meeting_id"])
    try:
        not_presented = await client.get(_preview_url(meeting, "plan.pdf"), headers=ctx["member_headers"])
        assert not_presented.status_code == 403

        await redis_client.set(key, json.dumps({"document_id": meeting["docs"]["plan.pdf"], "page": 1}))
        presented = await client.get(_preview_url(meeting, "plan.pdf"), headers=ctx["member_headers"])
        assert presented.status_code == 200 and presented.content == b"%PDF plan"

        other = await client.get(_preview_url(meeting, "other.pdf"), headers=ctx["member_headers"])
        assert other.status_code == 403  # الاستثناء للملف المعروض فقط

        outsider = await client.get(_preview_url(meeting, "plan.pdf"), headers=ctx["outsider_headers"])
        assert outsider.status_code == 403  # بلا دخول للاجتماع

        await redis_client.delete(key)
        ended = await client.get(_preview_url(meeting, "plan.pdf"), headers=ctx["member_headers"])
        assert ended.status_code == 403  # انتهى العرض ⇒ انتهى الاستثناء
    finally:
        await redis_client.delete(key)
        await _grant_committee_role_permissions(["meetings.attachments.view"], slug="member")


# ============================== القناة اللحظية ==============================


class _Socket:
    """بديل لجلسة Socket.IO: يحدد مستخدم كل sid ويلتقط البث."""

    def __init__(self, monkeypatch: pytest.MonkeyPatch, meeting_id: str) -> None:
        self.users: dict[str, User] = {}
        self.emitted: list[tuple[str, dict]] = []
        self.meeting_id = meeting_id

        async def fake_session(sid: str):
            user = self.users.get(sid)
            return (user, meeting_id) if user else None

        async def fake_emit(event: str, data=None, **_kwargs) -> None:
            self.emitted.append((event, data))

        monkeypatch.setattr(socketio_server, "_session_user_and_room", fake_session)
        monkeypatch.setattr(socketio_server.sio, "emit", fake_emit)

    async def login(self, sid: str, user_id: str) -> None:
        async with AsyncSessionLocal() as db:
            self.users[sid] = await user_service.get_user(db, user_id)

    def states(self) -> list[dict | None]:
        return [data["presentation"] for event, data in self.emitted if event == "presentation.state"]


@pytest.fixture
async def live(client: AsyncClient, ctx: dict, monkeypatch: pytest.MonkeyPatch):
    meeting = await _meeting_with_files(
        client,
        ctx,
        [("plan.pdf", b"%PDF plan", "application/pdf"), ("sheet.xlsx", b"xlsx", "application/vnd.ms-excel")],
    )
    sock = _Socket(monkeypatch, meeting["meeting_id"])
    await sock.login("chair", ctx["chair_id"])
    await sock.login("member", ctx["member_id"])
    await redis_client.delete(socketio_server._presentation_key(meeting["meeting_id"]))
    yield meeting, sock
    await redis_client.delete(socketio_server._presentation_key(meeting["meeting_id"]))


async def test_only_agenda_manager_can_start_and_file_must_be_presentable(live) -> None:
    meeting, sock = live
    doc_id = meeting["docs"]["plan.pdf"]

    denied = await socketio_server.presentation_start("member", {"document_id": doc_id})
    assert denied["ok"] is False and sock.states() == []

    excel = await socketio_server.presentation_start("chair", {"document_id": meeting["docs"]["sheet.xlsx"]})
    assert excel["ok"] is False

    missing = await socketio_server.presentation_start("chair", {"document_id": str(uuid.uuid4())})
    assert missing["ok"] is False

    # البند يُقرأ من القاعدة — قيمة العميل (حتى لو مزوّرة) تُتجاهل.
    started = await socketio_server.presentation_start(
        "chair", {"document_id": doc_id, "agenda_item_id": str(uuid.uuid4())}
    )
    assert started == {"ok": True}
    state = sock.states()[-1]
    assert state["document_id"] == doc_id and state["page"] == 1 and state["kind"] == "pdf"
    assert state["agenda_item_id"] == meeting["item_id"]

    # اللي يدخل متأخر يستلم العرض الحالي بـroom.state
    room = await socketio_server._room_state(meeting["meeting_id"])
    assert room["presentation"]["document_id"] == doc_id


async def test_page_changes_by_presenter_only_and_stop(live) -> None:
    meeting, sock = live
    doc_id = meeting["docs"]["plan.pdf"]
    await socketio_server.presentation_start("chair", {"document_id": doc_id})

    assert (await socketio_server.presentation_page("chair", {"document_id": doc_id, "page": 3}))["ok"] is True
    assert sock.states()[-1]["page"] == 3

    # تقليب وصل متأخر (seq أقدم) ما يرجّع الصفحة
    assert (await socketio_server.presentation_page("chair", {"document_id": doc_id, "page": 5, "seq": 20}))["ok"]
    late = await socketio_server.presentation_page("chair", {"document_id": doc_id, "page": 4, "seq": 10})
    assert late["ok"] is True and sock.states()[-1]["page"] == 5
    assert (await socketio_server._room_state(meeting["meeting_id"]))["presentation"]["page"] == 5
    assert (await socketio_server.presentation_page("chair", {"document_id": doc_id, "page": 3, "seq": 21}))["ok"]

    member_turn = await socketio_server.presentation_page("member", {"document_id": doc_id, "page": 1})
    assert member_turn["ok"] is False and sock.states()[-1]["page"] == 3

    stale = await socketio_server.presentation_page("chair", {"document_id": str(uuid.uuid4()), "page": 2})
    assert stale["ok"] is False
    bad = await socketio_server.presentation_page("chair", {"document_id": doc_id, "page": 0})
    assert bad["ok"] is False

    assert (await socketio_server.presentation_stop("member"))["ok"] is False
    assert (await socketio_server.presentation_stop("chair"))["ok"] is True
    assert sock.states()[-1] is None
    assert (await socketio_server._room_state(meeting["meeting_id"]))["presentation"] is None


async def test_presentation_ends_when_presenter_leaves(live) -> None:
    meeting, sock = live
    doc_id = meeting["docs"]["plan.pdf"]
    await socketio_server.presentation_start("chair", {"document_id": doc_id})
    chair_id = str(sock.users["chair"].user_id)

    # خروج غير العارض ما يأثر
    await socketio_server._stop_presentation_if_presenter(meeting["meeting_id"], str(sock.users["member"].user_id))
    assert (await socketio_server._room_state(meeting["meeting_id"]))["presentation"] is not None

    await socketio_server._stop_presentation_if_presenter(meeting["meeting_id"], chair_id)
    assert sock.states()[-1] is None
    assert (await socketio_server._room_state(meeting["meeting_id"]))["presentation"] is None
