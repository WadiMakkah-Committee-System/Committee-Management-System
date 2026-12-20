"""
الهدف:
اختبار انحدار (بلاغ لاما 2026-12-20): مستخدم يملك جدولة الاجتماعات
(meetings.schedule بنطاق all) بدون صلاحية عرضها على هذه اللجنة. كان إنشاء
الاجتماع بمرفقاته يحفظ الاجتماع ثم يرجع 500 (MeetingForbiddenError عند إعادة
قراءته)، فيتكرر الاجتماع مع كل محاولة. المتوقع: 201 واجتماع واحد فقط.
"""

from sqlalchemy import delete, func, select

from app.db.session import AsyncSessionLocal
from app.models.meeting import Meeting
from app.models.role import Permission, Role, RolePermission
from tests.role_perm_restore import restore_admin_permissions  # noqa: F401 (fixture)
from tests.test_agenda_item_attachments import _flush, _payload, captured, ctx  # noqa: F401 (fixtures)


async def _admin_schedule_without_view() -> None:
    async with AsyncSessionLocal() as db:
        role_id = (await db.execute(select(Role.role_id).where(Role.name == "admin"))).scalar_one()
        perms = dict((await db.execute(select(Permission.code, Permission.permission_id))).all())
        await db.execute(
            delete(RolePermission).where(
                RolePermission.role_id == role_id,
                RolePermission.permission_id.in_([perms["meetings.view"], perms["meetings.schedule"]]),
            )
        )
        db.add(RolePermission(role_id=role_id, permission_id=perms["meetings.schedule"], scope="all"))
        await db.commit()


async def test_schedule_without_view_creates_one_meeting(client, ctx, captured, restore_admin_permissions) -> None:  # noqa: F811
    await _admin_schedule_without_view()
    response = await client.post(
        "/api/v1/meetings/with-attachments",
        data={"payload": _payload(ctx, ["بند"])},
        headers=ctx["outsider_headers"],  # دوره admin وليس عضوًا باللجنة
    )
    assert response.status_code == 201, response.text
    async with AsyncSessionLocal() as db:
        count = (await db.execute(select(func.count()).select_from(Meeting))).scalar_one()
    assert count == 1
    # إشعار "اجتماع جديد" لأعضاء اللجنة ينطلق (كان يسقط مع الـ500 قبل الإصلاح).
    await _flush()
    assert len(captured["created"]) == 1
    recipients = {u.user_id for u in captured["created"][0]["meeting"].participants}
    assert {str(r) for r in recipients} == {ctx["chair_id"], ctx["member_id"]}
