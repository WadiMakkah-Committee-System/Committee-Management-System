"""
اختبارات محادثة المهمة (migration 0055 — طلب صاحب المشروع 2026-12-13).

المشاركون: رئيس اللجنة وأمين سرها والمكلّف بالمهمة فقط. الرد نص أو مرفق،
وصاحبه يعدّله أو يحذفه خلال 10 دقائق. المهمة المكتملة: قراءة فقط.
تُعاد استخدام أدوات test_tasks.py لإنشاء لجنة معتمدة ومهمة.
"""

import asyncio
import uuid

from httpx import AsyncClient
from sqlalchemy import select, text

from app.core import background
from app.db.session import AsyncSessionLocal
from app.models.audit_log import AuditLog
from app.models.notification import Notification
from app.models.user import User
from tests.test_tasks import _create_approved_committee, _create_task


async def _wait_background() -> None:
    """ينتظر إشعارات run_detached قبل فحص جدول الإشعارات."""
    pending = list(background._pending_tasks)
    if pending:
        await asyncio.wait(pending, timeout=10)


async def _setup(client: AsyncClient, auth_headers, roles_by_name, *, suffix: str) -> dict:
    """لجنة برئيس و3 أعضاء: العضو 0 مكلّف بالمهمة، والعضو 1 أمين السر، والعضو 2 عضو عادي."""
    ctx = await _create_approved_committee(client, auth_headers, roles_by_name, suffix=suffix, member_count=3)
    async with AsyncSessionLocal() as db:
        # تعيين أمين السر مباشرة (الاختبار عن المحادثة، لا عن مسار تعيين الأمين).
        await db.execute(
            text("UPDATE committees SET secretary_user_id = :uid WHERE committee_id = :cid"),
            {"uid": ctx["member_ids"][1], "cid": ctx["committee_id"]},
        )
        await db.commit()
    created = await _create_task(client, ctx, assignee_id=ctx["member_ids"][0])
    assert created.status_code == 201, created.text
    ctx["task_id"] = created.json()["task_id"]
    ctx["assignee_headers"] = ctx["member_headers_list"][0]
    ctx["secretary_headers"] = ctx["member_headers_list"][1]
    ctx["member_headers"] = ctx["member_headers_list"][2]
    return ctx


def _url(ctx: dict, suffix: str = "") -> str:
    return f"/api/v1/tasks/{ctx['task_id']}/replies{suffix}"


async def test_participants_chat_and_others_are_forbidden(
    client: AsyncClient, auth_headers, roles_by_name: dict[str, str], super_admin_user: User
) -> None:
    ctx = await _setup(client, auth_headers, roles_by_name, suffix="chat1")

    empty = await client.get(_url(ctx), headers=ctx["chair_headers"])
    assert empty.status_code == 200, empty.text
    assert empty.json()["replies"] == [] and empty.json()["can_reply"] is True

    sent = await client.post(_url(ctx), data={"body": "  يرجى رفع التقرير  "}, headers=ctx["chair_headers"])
    assert sent.status_code == 201, sent.text
    reply = sent.json()["replies"][0]
    assert reply["body"] == "يرجى رفع التقرير"
    assert reply["author"]["role_label"] == "رئيس اللجنة"
    assert reply["author_side"] == "outgoing" and reply["can_edit"] is True

    answered = await client.post(_url(ctx), data={"body": "تم، مرفق التقرير"}, headers=ctx["assignee_headers"])
    assert answered.status_code == 201, answered.text
    second = answered.json()["replies"][1]
    assert second["author"]["role_label"] == "المكلّف بالمهمة" and second["author_side"] == "incoming"

    # أمين السر يشارك مثل الرئيس.
    from_secretary = await client.post(_url(ctx), data={"body": "شكرًا"}, headers=ctx["secretary_headers"])
    assert from_secretary.status_code == 201, from_secretary.text
    assert from_secretary.json()["replies"][2]["author"]["role_label"] == "أمين السر"

    # الرئيس يشوف ردود غيره بدون صلاحية تعديلها.
    seen = (await client.get(_url(ctx), headers=ctx["chair_headers"])).json()["replies"]
    assert [r["can_edit"] for r in seen] == [True, False, False]

    # عضو اللجنة العادي، ومن خارج اللجنة، والسوبر أدمن: ما يشوفون المحادثة.
    for headers in (ctx["member_headers"], ctx["outsider_headers"], auth_headers):
        assert (await client.get(_url(ctx), headers=headers)).status_code == 403
        assert (await client.post(_url(ctx), data={"body": "x"}, headers=headers)).status_code == 403


async def test_secretary_can_view_task_and_its_attachments(
    client: AsyncClient, auth_headers, roles_by_name: dict[str, str], super_admin_user: User
) -> None:
    ctx = await _setup(client, auth_headers, roles_by_name, suffix="chat2")
    detail = await client.get(f"/api/v1/tasks/{ctx['task_id']}", headers=ctx["secretary_headers"])
    assert detail.status_code == 200, detail.text
    listing = await client.get("/api/v1/tasks", headers=ctx["secretary_headers"])
    assert listing.status_code == 200, listing.text
    assert ctx["task_id"] in {t["task_id"] for t in listing.json()}
    attachments = await client.get(f"/api/v1/tasks/{ctx['task_id']}/attachments", headers=ctx["secretary_headers"])
    assert attachments.status_code == 200, attachments.text
    # العضو العادي ما زال ما يشوف مهمة غيره.
    assert (await client.get(f"/api/v1/tasks/{ctx['task_id']}", headers=ctx["member_headers"])).status_code == 403


async def test_reply_validation(
    client: AsyncClient, auth_headers, roles_by_name: dict[str, str], super_admin_user: User
) -> None:
    ctx = await _setup(client, auth_headers, roles_by_name, suffix="chat3")
    empty = await client.post(_url(ctx), data={"body": "   "}, headers=ctx["chair_headers"])
    assert empty.status_code == 400 and "اكتب ردًا" in empty.json()["detail"]
    too_long = await client.post(_url(ctx), data={"body": "أ" * 5001}, headers=ctx["chair_headers"])
    assert too_long.status_code == 400
    six = [("files", (f"f{i}.txt", b"x", "text/plain")) for i in range(6)]
    assert (await client.post(_url(ctx), files=six, headers=ctx["chair_headers"])).status_code == 400
    empty_file = await client.post(
        _url(ctx), files=[("files", ("a.txt", b"", "text/plain"))], headers=ctx["chair_headers"]
    )
    assert empty_file.status_code == 400
    missing = await client.get(f"/api/v1/tasks/{uuid.uuid4()}/replies", headers=ctx["chair_headers"])
    assert missing.status_code == 404


async def test_attachments_download_and_soft_delete(
    client: AsyncClient, auth_headers, roles_by_name: dict[str, str], super_admin_user: User
) -> None:
    ctx = await _setup(client, auth_headers, roles_by_name, suffix="chat4")
    sent = await client.post(
        _url(ctx),
        files=[("files", ("التقرير.pdf", b"%PDF-1.4 test", "application/pdf"))],
        headers=ctx["assignee_headers"],
    )
    assert sent.status_code == 201, sent.text
    reply = sent.json()["replies"][0]
    assert reply["body"] is None and len(reply["attachments"]) == 1
    attachment_id = reply["attachments"][0]["attachment_id"]

    downloaded = await client.get(_url(ctx, f"/attachments/{attachment_id}/download"), headers=ctx["chair_headers"])
    assert downloaded.status_code == 200 and downloaded.content == b"%PDF-1.4 test"
    assert "filename*=" in downloaded.headers["content-disposition"]
    forbidden = await client.get(
        _url(ctx, f"/attachments/{attachment_id}/download"), headers=ctx["member_headers"]
    )
    assert forbidden.status_code == 403

    # الرئيس ما يحذف رد غيره.
    not_owner = await client.delete(_url(ctx, f"/{reply['reply_id']}"), headers=ctx["chair_headers"])
    assert not_owner.status_code == 403

    deleted = await client.delete(_url(ctx, f"/{reply['reply_id']}"), headers=ctx["assignee_headers"])
    assert deleted.status_code == 200, deleted.text
    gone = deleted.json()["replies"][0]
    assert gone["is_deleted"] is True and gone["body"] is None and gone["attachments"] == []
    after = await client.get(_url(ctx, f"/attachments/{attachment_id}/download"), headers=ctx["chair_headers"])
    assert after.status_code == 404
    again = await client.delete(_url(ctx, f"/{reply['reply_id']}"), headers=ctx["assignee_headers"])
    assert again.status_code == 400


async def test_edit_within_window_and_audit(
    client: AsyncClient, auth_headers, roles_by_name: dict[str, str], super_admin_user: User
) -> None:
    ctx = await _setup(client, auth_headers, roles_by_name, suffix="chat5")
    sent = await client.post(_url(ctx), data={"body": "النص الأول"}, headers=ctx["chair_headers"])
    reply_id = sent.json()["replies"][0]["reply_id"]

    edited = await client.patch(_url(ctx, f"/{reply_id}"), json={"body": "النص المعدّل"}, headers=ctx["chair_headers"])
    assert edited.status_code == 200, edited.text
    assert edited.json()["replies"][0]["body"] == "النص المعدّل"
    assert edited.json()["replies"][0]["is_edited"] is True
    # رد نصي بدون مرفق ما يصير فارغ (حارس القاعدة).
    emptied = await client.patch(_url(ctx, f"/{reply_id}"), json={"body": ""}, headers=ctx["chair_headers"])
    assert emptied.status_code == 400

    async with AsyncSessionLocal() as db:
        logs = (
            await db.scalars(select(AuditLog).where(AuditLog.target_type == "task_reply").order_by(AuditLog.created_at))
        ).all()
        assert [log.action_type for log in logs] == ["create", "update"]
        assert logs[1].metadata_["old_body"] == "النص الأول"

        # تجاوز المهلة: نرجّع وقت الرد 11 دقيقة (بدون الحارس) ونتأكد من الرفض.
        await db.execute(text("SET LOCAL session_replication_role = replica"))
        await db.execute(
            text("UPDATE task_replies SET created_at = created_at - interval '11 minutes' WHERE reply_id = :rid"),
            {"rid": reply_id},
        )
        await db.commit()

    listed = (await client.get(_url(ctx), headers=ctx["chair_headers"])).json()["replies"][0]
    assert listed["can_edit"] is False and listed["editable_until"] is None
    late = await client.patch(_url(ctx, f"/{reply_id}"), json={"body": "متأخر"}, headers=ctx["chair_headers"])
    assert late.status_code == 400 and "انتهت مهلة" in late.json()["detail"]
    late_delete = await client.delete(_url(ctx, f"/{reply_id}"), headers=ctx["chair_headers"])
    assert late_delete.status_code == 400


async def test_completed_task_is_read_only(
    client: AsyncClient, auth_headers, roles_by_name: dict[str, str], super_admin_user: User
) -> None:
    ctx = await _setup(client, auth_headers, roles_by_name, suffix="chat6")
    sent = await client.post(_url(ctx), data={"body": "قبل الإكمال"}, headers=ctx["assignee_headers"])
    reply_id = sent.json()["replies"][0]["reply_id"]

    done = await client.post(
        f"/api/v1/tasks/{ctx['task_id']}/status", json={"status": "completed"}, headers=ctx["assignee_headers"]
    )
    assert done.status_code == 200, done.text

    convo = await client.get(_url(ctx), headers=ctx["chair_headers"])
    assert convo.status_code == 200
    body = convo.json()
    assert body["can_reply"] is False and "للقراءة فقط" in body["read_only_reason"]
    assert body["replies"][0]["body"] == "قبل الإكمال"

    blocked = await client.post(_url(ctx), data={"body": "بعد الإكمال"}, headers=ctx["chair_headers"])
    assert blocked.status_code == 409
    no_edit = await client.patch(_url(ctx, f"/{reply_id}"), json={"body": "x"}, headers=ctx["assignee_headers"])
    assert no_edit.status_code == 409


async def test_reply_notifies_other_participants(
    client: AsyncClient, auth_headers, roles_by_name: dict[str, str], super_admin_user: User
) -> None:
    ctx = await _setup(client, auth_headers, roles_by_name, suffix="chat7")
    sent = await client.post(_url(ctx), data={"body": "سري"}, headers=ctx["assignee_headers"])
    assert sent.status_code == 201
    await _wait_background()
    async with AsyncSessionLocal() as db:
        rows = (await db.scalars(select(Notification).where(Notification.event_type == "task_reply"))).all()
    recipients = {str(n.recipient_user_id) for n in rows}
    assert recipients == {ctx["chair_id"], ctx["member_ids"][1]}
    assert all(n.related_entity_type == "task" and str(n.related_entity_id) == ctx["task_id"] for n in rows)
    # الإشعار ما ينقل نص الرد.
    assert all("سري" not in (n.body or "") and "سري" not in n.title for n in rows)


async def test_chat_belongs_to_the_assignee(
    client: AsyncClient, auth_headers, roles_by_name: dict[str, str], super_admin_user: User
) -> None:
    """
    قرار 2026-12-14: محادثة لكل مكلّف. إعادة الإسناد = محادثة نظيفة للجديد، والقديمة
    للقراءة (للرئيس والأمين وصاحبها)، ورجوع المهمة لنفس الشخص يرجّع محادثته.
    """
    ctx = await _setup(client, auth_headers, roles_by_name, suffix="chat8")
    khalid, mohammed = ctx["member_ids"][0], ctx["member_ids"][2]
    khalid_h, mohammed_h, chair_h = ctx["assignee_headers"], ctx["member_headers"], ctx["chair_headers"]
    await client.post(_url(ctx), data={"body": "من الرئيس لخالد"}, headers=chair_h)
    sent = await client.post(
        _url(ctx),
        data={"body": "من خالد"},
        files=[("files", ("خالد.pdf", b"%PDF k", "application/pdf"))],
        headers=khalid_h,
    )
    khalid_reply = sent.json()["replies"][1]
    khalid_file = khalid_reply["attachments"][0]["attachment_id"]

    async def reassign(to: str) -> None:
        moved = await client.post(
            f"/api/v1/tasks/{ctx['task_id']}/reassign", json={"assignee_user_id": to}, headers=chair_h
        )
        assert moved.status_code == 200, moved.text

    await reassign(mohammed)

    # محمد: محادثة نظيفة يقدر يرد فيها، وما يشوف محادثة خالد.
    fresh = (await client.get(_url(ctx), headers=mohammed_h)).json()
    assert fresh["replies"] == [] and fresh["can_reply"] is True
    assert fresh["thread"]["assignee"]["user_id"] == mohammed and fresh["thread"]["is_current"] is True
    assert [t["assignee"]["user_id"] for t in fresh["threads"]] == [mohammed]
    assert (await client.get(_url(ctx), params={"assignee_id": khalid}, headers=mohammed_h)).status_code == 403
    assert (
        await client.get(_url(ctx, f"/attachments/{khalid_file}/download"), headers=mohammed_h)
    ).status_code == 404

    # خالد: يفتح المهمة ويقرأ محادثته فقط، بدون رد ولا تعديل.
    assert (await client.get(f"/api/v1/tasks/{ctx['task_id']}", headers=khalid_h)).status_code == 200
    old = (await client.get(_url(ctx), headers=khalid_h)).json()
    assert [r["body"] for r in old["replies"]] == ["من الرئيس لخالد", "من خالد"]
    assert old["can_reply"] is False and "لم تعد المهمة مسندة إليك" in old["read_only_reason"]
    assert old["replies"][1]["author"]["role_label"] == "المكلّف سابقًا" and old["replies"][1]["can_edit"] is False
    assert (await client.post(_url(ctx), data={"body": "x"}, headers=khalid_h)).status_code == 409
    late_edit = await client.patch(_url(ctx, f"/{khalid_reply['reply_id']}"), json={"body": "y"}, headers=khalid_h)
    assert late_edit.status_code == 409
    assert (await client.get(_url(ctx), params={"assignee_id": mohammed}, headers=khalid_h)).status_code == 403
    downloaded = await client.get(_url(ctx, f"/attachments/{khalid_file}/download"), headers=khalid_h)
    assert downloaded.status_code == 200

    # الرئيس: الافتراضي محادثة محمد، ويشوف محادثة خالد للقراءة، ورده يروح لمحمد.
    to_mohammed = await client.post(_url(ctx), data={"body": "مرحبًا محمد"}, headers=chair_h)
    assert to_mohammed.status_code == 201
    assert to_mohammed.json()["thread"]["assignee"]["user_id"] == mohammed
    chair_view = (await client.get(_url(ctx), headers=chair_h)).json()
    assert [r["body"] for r in chair_view["replies"]] == ["مرحبًا محمد"]
    assert [(t["assignee"]["user_id"], t["is_current"]) for t in chair_view["threads"]] == [
        (mohammed, True),
        (khalid, False),
    ]
    khalid_thread = (await client.get(_url(ctx), params={"assignee_id": khalid}, headers=chair_h)).json()
    assert len(khalid_thread["replies"]) == 2 and khalid_thread["can_reply"] is False
    assert "مكلّف سابق" in khalid_thread["read_only_reason"]
    # الأمين يشوف نفس الشي.
    sec_threads = (await client.get(_url(ctx), headers=ctx["secretary_headers"])).json()["threads"]
    assert {t["assignee"]["user_id"] for t in sec_threads} == {mohammed, khalid}

    # رجوع المهمة لخالد: ترجع محادثته القديمة ويقدر يرد، ومحادثة محمد تصير للقراءة.
    await reassign(khalid)
    back = (await client.get(_url(ctx), headers=khalid_h)).json()
    assert [r["body"] for r in back["replies"]] == ["من الرئيس لخالد", "من خالد"] and back["can_reply"] is True
    assert (await client.post(_url(ctx), data={"body": "رجعت"}, headers=khalid_h)).status_code == 201
    mohammed_old = (await client.get(_url(ctx), headers=mohammed_h)).json()
    assert [r["body"] for r in mohammed_old["replies"]] == ["مرحبًا محمد"] and mohammed_old["can_reply"] is False
