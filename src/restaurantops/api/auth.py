"""Simple JWT + API key auth for the manager dashboard."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Annotated

from fastapi import HTTPException, Query, Security, status
from fastapi.security import APIKeyHeader, HTTPAuthorizationCredentials, HTTPBearer
from jose import JWTError, jwt
from passlib.context import CryptContext

from restaurantops.config import get_settings
from restaurantops.security.credentials import (
    INSECURE_API_KEYS,
    INSECURE_JWT_SECRETS,
    INSECURE_PASSWORDS,
    is_development_auth_bypass,
)

pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto")
bearer_scheme = HTTPBearer(auto_error=False)
api_key_header = APIKeyHeader(name="X-API-Key", auto_error=False)

ALGORITHM = "HS256"


def verify_password(plain: str, username: str) -> bool:
    settings = get_settings()
    if not settings.manager_auth_enabled:
        return False
    # Dev-friendly: compare against configured plaintext password.
    # For production, replace with hashed password verification.
    return username == settings.manager_username and plain == settings.manager_password


def create_access_token(subject: str) -> str:
    settings = get_settings()
    if settings.app_env.strip().lower() == "production":
        if (settings.jwt_secret or "").strip() in INSECURE_JWT_SECRETS:
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="JWT signing disabled until a strong JWT_SECRET is configured",
            )
    expire = datetime.now(UTC) + timedelta(minutes=settings.access_token_expire_minutes)
    payload = {"sub": subject, "exp": expire, "role": "manager"}
    return jwt.encode(payload, settings.jwt_secret, algorithm=ALGORITHM)


def decode_token(token: str) -> dict:
    settings = get_settings()
    return jwt.decode(token, settings.jwt_secret, algorithms=[ALGORITHM])


async def require_auth(
    creds: Annotated[HTTPAuthorizationCredentials | None, Security(bearer_scheme)] = None,
    api_key: Annotated[str | None, Security(api_key_header)] = None,
    # <img>/<video> cannot set headers; allow stream URLs to pass ?api_key=
    api_key_query: Annotated[str | None, Query(alias="api_key")] = None,
) -> dict:
    settings = get_settings()
    presented = api_key or api_key_query
    configured = (settings.api_key or "").strip()
    env = settings.app_env.strip().lower()

    if presented:
        # Never accept a presented key that matches a known insecure default in production.
        if env == "production" and (
            presented.strip() in INSECURE_API_KEYS or configured in INSECURE_API_KEYS
        ):
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Not authenticated",
            )
        if presented == configured and configured not in INSECURE_API_KEYS:
            return {"sub": "api-key", "role": "manager"}
        # Development may still use the local placeholder key explicitly.
        if env == "development" and presented == configured:
            return {"sub": "api-key", "role": "manager"}
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Not authenticated",
        )

    if creds and creds.scheme.lower() == "bearer":
        if env == "production" and (settings.jwt_secret or "").strip() in INSECURE_JWT_SECRETS:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Not authenticated",
            )
        try:
            return decode_token(creds.credentials)
        except JWTError as exc:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Invalid token",
            ) from exc

    # Local-only unauthenticated bypass.
    if is_development_auth_bypass(app_env=settings.app_env, api_key=settings.api_key):
        return {"sub": "dev", "role": "manager"}

    raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Not authenticated")


def manager_login_allowed() -> bool:
    settings = get_settings()
    if not settings.manager_auth_enabled:
        return False
    if settings.app_env.strip().lower() != "production":
        return True
    pw = (settings.manager_password or "").strip()
    return pw not in INSECURE_PASSWORDS and len(pw) >= 12
