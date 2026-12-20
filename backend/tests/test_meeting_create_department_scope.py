"""
الهدف:
اختبار انحدار لخطأ 500 عند إنشاء اجتماع (بلاغ لاما 2026-12-07): منشئ الاجتماع
عضو في اللجنة ودوره النظامي يملك meetings.view بنطاق "إدارته". إعادة تحميل
الاجتماع بمشاركيه (raiseload) كانت تُفقد كائن المستخدم الحالي عمود
department_assignment_rows، فيفشل فحص النطاق بـInvalidRequestError.
"""

import uuid

from sqlalchemy import select, update

from app.models.department import Department
from app.models.user import User

from app.db.session import AsyncSessionLocal
from app.models.role import Permission, Role, RolePermission
from tests.role_perm_restore import restore_admin_permissions  # noqa: F401 (fixture)
from tests.test_agenda_item_attachments import _payload, captured, ctx  # noqa: F401 (fixtures)


async def _set_admin_scope(code: str, scope: str) -> None:
    async with AsyncSessionLocal() as db:
        role_id = (await db.execute(select(Role.role_id).where(Role.name == "admin"))).scalar_one()
        perm_id = (await db.execute(select(Permission.permission_id).where(Permission.code == code))).scalar_one()
        link = (
            await db.execute(
                select(RolePermission).where(RolePermission.role_id == role_id, RolePermission.permission_id == perm_id)
            )
        ).scalar_one_or_none()
        if link is None:
            db.add(RolePermission(role_id=role_id, permission_id=perm_id, scope=scope))
        else:
            link.scope = scope
        await db.commit()


async def test_create_meeting_by_member_with_department_scope(client, ctx, captured, restore_admin_permissions) -> None:  # noqa: F811
    await _set_admin_scope("meetings.view", "department")
    # رئيس اللجنة (والمنشئ) في إدارة فعلية — بدونها يتوقف فحص النطاق قبل قراءة التعيينات.
    async with AsyncSessionLocal() as db:
        dep = Department(dep_id=uuid.uuid4(), name="إدارة الاختبار")
        db.add(dep)
        await db.flush()
        await db.execute(update(User).where(User.user_id == ctx["chair_id"]).values(dep_id=dep.dep_id))
        await db.commit()
    response = await client.post(
        "/api/v1/meetings/with-attachments",
        data={"payload": _payload(ctx, ["بند"])},
        headers=ctx["chair_headers"],
    )
    assert response.status_code == 201, response.text
