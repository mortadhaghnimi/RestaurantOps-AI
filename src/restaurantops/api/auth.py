"""Simple JWT + API key auth for the manager dashboard."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Annotated

from fastapi import HTTPException, Security, status
from fastapi.security import APIKeyHeader, HTTPAuthorizationCredentials, HTTPBearer
from jose import JWTError, jwt
from passlib.context import CryptContext

from restaurantops.config import get_settings

pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto")
bearer_scheme = HTTPBearer(auto_error=False)
api_key_header = APIKeyHeader(name="X-API-Key", auto_error=False)

ALGORITHM = "HS256"


def verify_password(plain: str, username: str) -> bool:
    settings = get_settings()
    # Dev-friendly: compare against configured plaintext password.
    # For production, replace with hashed password verification.
    return username == settings.manager_username and plain == settings.manager_password


def create_access_token(subject: str) -> str:
    settings = get_settings()
    expire = datetime.now(UTC) + timedelta(minutes=settings.access_token_expire_minutes)
    payload = {"sub": subject, "exp": expire, "role": "manager"}
    return jwt.encode(payload, settings.jwt_secret, algorithm=ALGORITHM)


def decode_token(token: str) -> dict:
    settings = get_settings()
    return jwt.decode(token, settings.jwt_secret, algorithms=[ALGORITHM])


async def require_auth(
    creds: Annotated[HTTPAuthorizationCredentials | None, Security(bearer_scheme)] = None,
    api_key: Annotated[str | None, Security(api_key_header)] = None,
) -> dict:
    settings = get_settings()
    if api_key and api_key == settings.api_key:
        return {"sub": "api-key", "role": "manager"}
    if creds and creds.scheme.lower() == "bearer":
        try:
            return decode_token(creds.credentials)
        except JWTError as exc:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Invalid token",
            ) from exc
    # In development, allow unauthenticated read of health; other routes still call this.
    if settings.app_env == "development" and settings.api_key == "dev-api-key-change-me":
        return {"sub": "dev", "role": "manager"}
    raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Not authenticated")
