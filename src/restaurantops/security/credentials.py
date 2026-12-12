"""Production credential policy — fail closed outside local development."""

from __future__ import annotations

from dataclasses import dataclass

# Well-known insecure placeholders shipped for local-only convenience.
INSECURE_API_KEYS = frozenset(
    {
        "",
        "dev-api-key-change-me",
        "changeme",
        "secret",
        "password",
        "api-key",
        "test",
    }
)
INSECURE_JWT_SECRETS = frozenset(
    {
        "",
        "dev-jwt-secret-change-me",
        "changeme",
        "secret",
        "password",
        "jwt-secret",
    }
)
INSECURE_PASSWORDS = frozenset(
    {
        "",
        "changeme",
        "password",
        "admin",
        "manager",
        "123456",
        "secret",
    }
)

MIN_API_KEY_LEN = 16
MIN_JWT_SECRET_LEN = 32
MIN_MANAGER_PASSWORD_LEN = 12


@dataclass(frozen=True)
class CredentialIssue:
    field: str
    reason: str


def _is_weak_secret(value: str, *, min_len: int, insecure: frozenset[str]) -> str | None:
    raw = (value or "").strip()
    if not raw:
        return "missing"
    if raw in insecure:
        return "insecure_default"
    if len(raw) < min_len:
        return f"too_short_min_{min_len}"
    return None


def validate_production_credentials(
    *,
    app_env: str,
    api_key: str,
    jwt_secret: str,
    manager_auth_enabled: bool,
    manager_password: str,
) -> list[CredentialIssue]:
    """Return issues that must block production boot / auth trust."""
    if (app_env or "").strip().lower() != "production":
        return []

    issues: list[CredentialIssue] = []
    api_reason = _is_weak_secret(api_key, min_len=MIN_API_KEY_LEN, insecure=INSECURE_API_KEYS)
    if api_reason:
        issues.append(CredentialIssue("API_KEY", api_reason))

    jwt_reason = _is_weak_secret(
        jwt_secret, min_len=MIN_JWT_SECRET_LEN, insecure=INSECURE_JWT_SECRETS
    )
    if jwt_reason:
        issues.append(CredentialIssue("JWT_SECRET", jwt_reason))

    if manager_auth_enabled:
        pw_reason = _is_weak_secret(
            manager_password,
            min_len=MIN_MANAGER_PASSWORD_LEN,
            insecure=INSECURE_PASSWORDS,
        )
        if pw_reason:
            issues.append(CredentialIssue("MANAGER_PASSWORD", pw_reason))

    return issues


def assert_production_credentials(**kwargs: object) -> None:
    issues = validate_production_credentials(**kwargs)  # type: ignore[arg-type]
    if not issues:
        return
    detail = ", ".join(f"{i.field}={i.reason}" for i in issues)
    raise RuntimeError(
        "Production security check failed (fail-closed): "
        f"{detail}. Set strong secrets via environment/secret refs, "
        "or set MANAGER_AUTH_ENABLED=false for API-key-only cloud deployments."
    )


def is_development_auth_bypass(*, app_env: str, api_key: str) -> bool:
    """Local-only unauthenticated bypass — never in production."""
    return (
        (app_env or "").strip().lower() == "development"
        and (api_key or "").strip() == "dev-api-key-change-me"
    )
