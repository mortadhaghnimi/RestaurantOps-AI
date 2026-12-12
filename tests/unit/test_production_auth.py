"""Production fail-closed authentication regression tests."""

from __future__ import annotations

import pytest
from fastapi import HTTPException

from restaurantops.api import auth
from restaurantops.config.settings import Settings
from restaurantops.security.credentials import (
    assert_production_credentials,
    validate_production_credentials,
)


def _patch_settings(monkeypatch: pytest.MonkeyPatch, **kwargs: object) -> Settings:
    settings = Settings(**kwargs)  # type: ignore[arg-type]
    monkeypatch.setattr(auth, "get_settings", lambda: settings)
    return settings


@pytest.mark.asyncio
async def test_production_rejects_missing_credentials(monkeypatch: pytest.MonkeyPatch) -> None:
    _patch_settings(
        monkeypatch,
        app_env="production",
        api_key="strong-production-api-key-32c",
        jwt_secret="y" * 32,
        manager_auth_enabled=False,
    )
    with pytest.raises(HTTPException) as exc:
        await auth.require_auth()
    assert exc.value.status_code == 401


@pytest.mark.asyncio
async def test_production_rejects_default_api_key_even_if_presented(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _patch_settings(
        monkeypatch,
        app_env="production",
        api_key="dev-api-key-change-me",
        jwt_secret="y" * 32,
        manager_auth_enabled=False,
    )
    with pytest.raises(HTTPException) as exc:
        await auth.require_auth(api_key="dev-api-key-change-me")
    assert exc.value.status_code == 401


@pytest.mark.asyncio
async def test_production_accepts_strong_api_key(monkeypatch: pytest.MonkeyPatch) -> None:
    key = "prod-api-key-value-ok!!"
    _patch_settings(
        monkeypatch,
        app_env="production",
        api_key=key,
        jwt_secret="y" * 32,
        manager_auth_enabled=False,
    )
    principal = await auth.require_auth(api_key=key)
    assert principal["sub"] == "api-key"


def test_assert_production_fails_on_default_jwt() -> None:
    with pytest.raises(RuntimeError, match="JWT_SECRET"):
        assert_production_credentials(
            app_env="production",
            api_key="strong-production-api-key-32c",
            jwt_secret="dev-jwt-secret-change-me",
            manager_auth_enabled=False,
            manager_password="unused",
        )


def test_assert_production_fails_on_default_manager_password() -> None:
    with pytest.raises(RuntimeError, match="MANAGER_PASSWORD"):
        assert_production_credentials(
            app_env="production",
            api_key="strong-production-api-key-32c",
            jwt_secret="y" * 32,
            manager_auth_enabled=True,
            manager_password="changeme",
        )


def test_assert_production_ok_when_manager_auth_disabled() -> None:
    assert_production_credentials(
        app_env="production",
        api_key="strong-production-api-key-32c",
        jwt_secret="y" * 32,
        manager_auth_enabled=False,
        manager_password="changeme",
    )


def test_development_still_allows_local_defaults() -> None:
    issues = validate_production_credentials(
        app_env="development",
        api_key="dev-api-key-change-me",
        jwt_secret="dev-jwt-secret-change-me",
        manager_auth_enabled=True,
        manager_password="changeme",
    )
    assert issues == []


@pytest.mark.asyncio
async def test_development_bypass_preserved(monkeypatch: pytest.MonkeyPatch) -> None:
    _patch_settings(
        monkeypatch,
        app_env="development",
        api_key="dev-api-key-change-me",
        jwt_secret="dev-jwt-secret-change-me",
        manager_auth_enabled=True,
        manager_password="changeme",
    )
    principal = await auth.require_auth()
    assert principal["sub"] == "dev"


def test_manager_login_blocked_when_disabled(monkeypatch: pytest.MonkeyPatch) -> None:
    _patch_settings(
        monkeypatch,
        app_env="production",
        api_key="strong-production-api-key-32c",
        jwt_secret="y" * 32,
        manager_auth_enabled=False,
        manager_password="changeme",
    )
    assert auth.manager_login_allowed() is False


def test_manager_login_blocked_for_insecure_production_password(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _patch_settings(
        monkeypatch,
        app_env="production",
        api_key="strong-production-api-key-32c",
        jwt_secret="y" * 32,
        manager_auth_enabled=True,
        manager_password="changeme",
    )
    assert auth.manager_login_allowed() is False
