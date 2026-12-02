"""
الهدف:
اختبارات المرحلة 0 من خطة الوحدات القابلة للتفعيل والإيقاف (2026-12-02):
سجل الوحدات، وإخفاء صلاحيات الوحدات غير المفعلة، وحقل enabled_modules.

تنبيه أمان: مثل كل الاختبارات، تعمل فقط على قاعدة Docker المحلية (حماية
conftest.py ترفض أي قاعدة غير محلية). الاختبار الذي يضيف صلاحية تجريبية
يحذفها بنفسه في النهاية، لأن جدول permissions مستثنى من التفريغ بين الاختبارات.
"""

import pytest
from fastapi import APIRouter
from httpx import AsyncClient
from sqlalchemy import text

from app.core.modules import registry
from app.db.session import AsyncSessionLocal

_FAKE_CODE = "zz_phase0_test.view"


def test_parse_enabled_modules_handles_spaces_case_and_duplicates() -> None:
    assert registry._parse_enabled_modules("") == frozenset()
    assert registry._parse_enabled_modules(" Governance , governance,,") == frozenset({"governance"})


def test_parse_enabled_modules_rejects_invalid_keys() -> None:
    with pytest.raises(ValueError):
        registry._parse_enabled_modules("../etc")


def test_core_permissions_always_active_and_module_permissions_follow_switch() -> None:
    assert registry.is_permission_active(None) is True
    assert registry.is_permission_active("zz_not_enabled_module") is False


def test_default_platform_has_no_enabled_modules() -> None:
    # الافتراضي بلا ENABLED_MODULES = المنصة كما هي تمامًا.
    assert registry.ENABLED_MODULES == frozenset()


def test_load_modules_fails_clearly_for_missing_module(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(registry, "ENABLED_MODULES", frozenset({"zz_missing_module"}))
    with pytest.raises(RuntimeError):
        registry.load_modules(APIRouter())


async def test_require_module_returns_404_when_disabled() -> None:
    checker = registry.require_module("zz_not_enabled_module").dependency
    with pytest.raises(Exception) as exc_info:
        await checker()
    assert getattr(exc_info.value, "status_code", None) == 404


async def test_me_includes_enabled_modules(client: AsyncClient, auth_headers: dict[str, str]) -> None:
    response = await client.get("/api/v1/users/me", headers=auth_headers)
    assert response.status_code == 200
    assert response.json()["enabled_modules"] == []


async def test_disabled_module_permission_is_hidden_from_catalog(
    client: AsyncClient, auth_headers: dict[str, str]
) -> None:
    async with AsyncSessionLocal() as session:
        await session.execute(
            text(
                "INSERT INTO permissions (code, category, label_ar, sort_order, kind, module_key) "
                "VALUES (:code, 'tasks', 'صلاحية تجريبية للمرحلة 0', 9999, 'system', 'zz_not_enabled_module')"
            ),
            {"code": _FAKE_CODE},
        )
        await session.commit()
    try:
        response = await client.get("/api/v1/permissions", headers=auth_headers)
        assert response.status_code == 200
        codes = {p["code"] for p in response.json()}
        assert _FAKE_CODE not in codes
        assert "tasks.create" in codes  # صلاحيات النواة كما هي
    finally:
        async with AsyncSessionLocal() as session:
            await session.execute(text("DELETE FROM permissions WHERE code = :code"), {"code": _FAKE_CODE})
            await session.commit()
