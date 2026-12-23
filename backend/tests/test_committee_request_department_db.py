"""
الهدف:
اختبارات قاعدة البيانات لرفع طلب التشكيل عن طريق مدير الإدارة (migrations
0056 و0057): الانتقالات المسموحة والممنوعة، وثبات التسلسل، والصلاحيتان.

تُنفَّذ بـSQL مباشر عمدًا: تتأكد أن القاعدة نفسها تمنع تخطي الآدمن حتى لو أخطأ
كود الخادم. كل اختبار يعمل داخل معاملة تُلغى بنهايته.
"""

import uuid
from collections.abc import AsyncGenerator

import pytest
import pytest_asyncio
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncConnection

from app.db.session import engine


@pytest_asyncio.fixture
async def conn() -> AsyncGenerator[AsyncConnection, None]:
    """اتصال داخل معاملة تُلغى دائمًا (لا يبقى أي أثر)."""
    async with engine.connect() as connection:
        transaction = await connection.begin()
        yield connection
        await transaction.rollback()


async def _user(conn: AsyncConnection) -> uuid.UUID:
    """ينشئ مستخدمًا بلا دور ويرجع معرّفه."""
    name = f"u{uuid.uuid4().hex[:10]}"
    return (
        await conn.execute(
            text(
                "INSERT INTO users (first_name, middle_name, last_name, username, email, password_hash) "
                "VALUES ('أ', 'ب', 'ج', CAST(:n AS varchar), CAST(:n AS varchar) || '@example.com', 'x') "
                "RETURNING user_id"
            ),
            {"n": name},
        )
    ).scalar_one()


async def _department(conn: AsyncConnection) -> uuid.UUID:
    """ينشئ إدارة ويرجع معرّفها."""
    name = f"d{uuid.uuid4().hex[:8]}"
    return (
        await conn.execute(
            text("INSERT INTO departments (name) VALUES (:n) RETURNING dep_id"), {"n": name}
        )
    ).scalar_one()


async def _request(
    conn: AsyncConnection,
    *,
    requester: uuid.UUID,
    dep_id: uuid.UUID | None,
    duration_type: str = "temporary",
    status: str = "draft",
) -> uuid.UUID:
    """ينشئ طلب تشكيل ويرجع معرّفه."""
    return (
        await conn.execute(
            text(
                "INSERT INTO committee_formation_requests "
                "(committee_name, start_date, end_date, requested_by, dep_id, duration_type, status) "
                "VALUES ('لجنة', '2027-01-01', '2027-06-01', :u, :d, "
                "CAST(:t AS committee_duration_type), CAST(:s AS committee_request_status)) RETURNING request_id"
            ),
            {"u": requester, "d": dep_id, "t": duration_type, "s": status},
        )
    ).scalar_one()


async def _move(
    conn: AsyncConnection, request_id: uuid.UUID, status: str, *, forwarded_by: uuid.UUID | None = None
) -> None:
    """يغيّر حالة الطلب، ويسجّل موافقة الآدمن لو مُرّرت."""
    await conn.execute(
        text(
            "UPDATE committee_formation_requests SET status = CAST(:s AS committee_request_status), "
            "forwarded_by = COALESCE(CAST(:f AS uuid), forwarded_by), "
            "forwarded_at = CASE WHEN CAST(:f AS uuid) IS NULL THEN forwarded_at ELSE now() END "
            "WHERE request_id = :r"
        ),
        {"s": status, "f": forwarded_by, "r": request_id},
    )


async def _assert_rejected(conn: AsyncConnection, action) -> None:
    """يتأكد أن القاعدة ترفض العملية، مع بقاء المعاملة صالحة (SAVEPOINT)."""
    savepoint = await conn.begin_nested()
    with pytest.raises(IntegrityError):
        await action()
    await savepoint.rollback()


async def test_full_path_with_returns(conn: AsyncConnection) -> None:
    """المسار كامل مع كل أنواع الإرجاع ينجح."""
    requester, admin = await _user(conn), await _user(conn)
    request_id = await _request(conn, requester=requester, dep_id=await _department(conn))
    await _move(conn, request_id, "department_review")
    await _move(conn, request_id, "returned")
    await _move(conn, request_id, "department_review")
    await _move(conn, request_id, "submitted", forwarded_by=admin)
    await _move(conn, request_id, "department_review")  # المكتب أرجعه للآدمن
    await _move(conn, request_id, "submitted", forwarded_by=admin)
    await _move(conn, request_id, "pending_approval")
    await _move(conn, request_id, "under_review")
    await _move(conn, request_id, "pending_approval")
    await _move(conn, request_id, "approved")


@pytest.mark.parametrize(
    "status", ["submitted", "under_review", "pending_approval", "approved", "rejected"]
)
@pytest.mark.parametrize("duration_type", ["temporary", "permanent"])
async def test_requester_cannot_skip_department(
    conn: AsyncConnection, status: str, duration_type: str
) -> None:
    """من المسودة لا يوصل لأي مرحلة بعد الآدمن، حتى لو سُجّلت موافقة مزوّرة."""
    requester = await _user(conn)
    request_id = await _request(
        conn, requester=requester, dep_id=await _department(conn), duration_type=duration_type
    )
    await _assert_rejected(conn, lambda: _move(conn, request_id, status))
    await _assert_rejected(conn, lambda: _move(conn, request_id, status, forwarded_by=requester))


async def test_forward_requires_recorded_admin(conn: AsyncConnection) -> None:
    """الإرسال للمكتب بدون تسجيل الآدمن الموافق مرفوض."""
    request_id = await _request(conn, requester=await _user(conn), dep_id=await _department(conn))
    await _move(conn, request_id, "department_review")
    await _assert_rejected(conn, lambda: _move(conn, request_id, "submitted"))


async def test_duration_type_decides_destination(conn: AsyncConnection) -> None:
    """الدائمة تُعتمد بموافقة الآدمن ولا تذهب للمكتب، والمؤقتة بالعكس."""
    requester, admin, dep_id = await _user(conn), await _user(conn), await _department(conn)
    permanent = await _request(conn, requester=requester, dep_id=dep_id, duration_type="permanent")
    await _move(conn, permanent, "department_review")
    await _assert_rejected(conn, lambda: _move(conn, permanent, "submitted", forwarded_by=admin))
    await _move(conn, permanent, "approved", forwarded_by=admin)

    temporary = await _request(conn, requester=requester, dep_id=dep_id)
    await _move(conn, temporary, "department_review")
    await _assert_rejected(conn, lambda: _move(conn, temporary, "approved", forwarded_by=admin))


async def test_department_and_requester_are_fixed_after_sending(conn: AsyncConnection) -> None:
    """الإدارة تتغير بالمسودة فقط، ولا تُفرَّغ بعد الإرسال لتخطي الآدمن."""
    requester, other = await _user(conn), await _user(conn)
    first, second = await _department(conn), await _department(conn)
    request_id = await _request(conn, requester=requester, dep_id=first)

    async def set_column(column: str, value: uuid.UUID | None) -> None:
        await conn.execute(
            text(f"UPDATE committee_formation_requests SET {column} = :v WHERE request_id = :r"),
            {"v": value, "r": request_id},
        )

    await set_column("dep_id", second)
    await _move(conn, request_id, "department_review")
    await _assert_rejected(conn, lambda: set_column("dep_id", first))
    await _assert_rejected(conn, lambda: set_column("dep_id", None))
    await _assert_rejected(conn, lambda: set_column("requested_by", other))


async def test_department_request_starts_as_draft(conn: AsyncConnection) -> None:
    """لا يُنشأ طلب إدارة بحالة متقدمة مباشرة."""
    requester, dep_id = await _user(conn), await _department(conn)
    await _assert_rejected(
        conn, lambda: _request(conn, requester=requester, dep_id=dep_id, status="department_review")
    )


async def test_admin_direct_request_path_unchanged(conn: AsyncConnection) -> None:
    """طلب الآدمن المباشر (بلا إدارة) يبقى على مساره، ولا يدخل مراجعة الإدارة."""
    admin = await _user(conn)
    request_id = await _request(conn, requester=admin, dep_id=None)
    await _assert_rejected(conn, lambda: _move(conn, request_id, "department_review"))
    for status in ("submitted", "returned", "submitted", "pending_approval", "approved"):
        await _move(conn, request_id, status)
    permanent = await _request(conn, requester=admin, dep_id=None, duration_type="permanent")
    await _move(conn, permanent, "approved")


async def test_steps_are_append_only_and_reasons_required(conn: AsyncConnection) -> None:
    """الخطوات ثابتة، والملاحظة اختيارية للإرسال وإلزامية للإرجاع والرفض."""
    requester = await _user(conn)
    request_id = await _request(conn, requester=requester, dep_id=await _department(conn))

    async def add(action: str, note: str | None) -> None:
        await conn.execute(
            text(
                "INSERT INTO committee_request_steps (request_id, action, actor_user_id, note) "
                "VALUES (:r, :a, :u, :n)"
            ),
            {"r": request_id, "a": action, "u": requester, "n": note},
        )

    await add("sent_to_department", None)
    await add("sent_to_office", "يرجى اعتماد اللجنة")
    for action in ("returned_to_requester", "returned_to_department", "returned_to_office", "rejected"):
        await _assert_rejected(conn, lambda a=action: add(a, None))
        await add(action, "سبب")
    await _assert_rejected(conn, lambda: add("escalated", "   "))
    await _assert_rejected(conn, lambda: add("escalated", "س" * 1001))
    await _assert_rejected(conn, lambda: add("unknown", None))
    await _assert_rejected(
        conn, lambda: conn.execute(text("UPDATE committee_request_steps SET note = 'غيره'"))
    )
    await _assert_rejected(conn, lambda: conn.execute(text("DELETE FROM committee_request_steps")))

    order = (
        await conn.execute(
            text("SELECT action FROM committee_request_steps WHERE request_id = :r ORDER BY seq"),
            {"r": request_id},
        )
    ).scalars().all()
    assert order[:2] == ["sent_to_department", "sent_to_office"]

    # حذف الطلب نهائيًا يحذف تسلسله معه.
    await conn.execute(
        text("DELETE FROM committee_formation_requests WHERE request_id = :r"), {"r": request_id}
    )
    assert (await conn.execute(text("SELECT count(*) FROM committee_request_steps"))).scalar_one() == 0


async def test_permission_grants(conn: AsyncConnection) -> None:
    """المراجعة لكل من يملك الإنشاء (والإنشاء باقٍ له)، والرفع لا يُمنح لأحد."""

    async def roles_with(code: str) -> set[str]:
        rows = await conn.execute(
            text(
                "SELECT r.name FROM roles r JOIN role_permissions USING (role_id) "
                "JOIN permissions p USING (permission_id) WHERE p.code = :c"
            ),
            {"c": code},
        )
        return set(rows.scalars().all())

    creators = await roles_with("committees.request.create")
    assert "admin" in creators
    assert creators == await roles_with("committees.request.department_review")
    assert await roles_with("committees.request.propose") == set()
