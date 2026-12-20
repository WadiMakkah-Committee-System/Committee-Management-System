"""
الهدف:
Fixture يحفظ صلاحيات دور "admin" قبل الاختبار ويرجّعها بعده — صلاحيات الأدوار
بيانات كتالوج لا تُنظَّف بين الاختبارات، فأي اختبار يعدّلها يأثّر على غيره.
"""

import pytest
from sqlalchemy import delete, select

from app.db.session import AsyncSessionLocal
from app.models.role import Role, RolePermission


@pytest.fixture
async def restore_admin_permissions():
    async with AsyncSessionLocal() as db:
        role_id = (await db.execute(select(Role.role_id).where(Role.name == "admin"))).scalar_one()
        saved = (
            await db.execute(
                select(RolePermission.permission_id, RolePermission.scope).where(RolePermission.role_id == role_id)
            )
        ).all()
    yield
    async with AsyncSessionLocal() as db:
        await db.execute(delete(RolePermission).where(RolePermission.role_id == role_id))
        db.add_all([RolePermission(role_id=role_id, permission_id=p, scope=s) for p, s in saved])
        await db.commit()
