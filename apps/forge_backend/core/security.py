"""JWT authentication, bcrypt password hashing, and 4-role RBAC guards."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from enum import StrEnum

import bcrypt
import jwt
from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import BaseModel

from apps.forge_backend.core.config import Settings, get_settings

bearer_scheme = HTTPBearer(auto_error=False)


class Role(StrEnum):
    VIEWER = "VIEWER"
    QA_ENGINEER = "QA_ENGINEER"
    LEAD_DESIGNER = "LEAD_DESIGNER"
    ADMIN = "ADMIN"


class AuthenticatedUser(BaseModel):
    user_id: str
    tenant_id: str
    username: str
    role: Role


def hash_password(plain_password: str) -> str:
    return bcrypt.hashpw(plain_password.encode("utf-8"), bcrypt.gensalt()).decode("utf-8")


def verify_password(plain_password: str, hashed_password: str) -> bool:
    return bcrypt.checkpw(plain_password.encode("utf-8"), hashed_password.encode("utf-8"))


def create_access_token(
    *,
    user_id: str,
    tenant_id: str,
    username: str,
    role: Role,
    settings: Settings | None = None,
) -> str:
    cfg = settings or get_settings()
    now = datetime.now(timezone.utc)
    payload = {
        "sub": user_id,
        "tid": tenant_id,
        "usr": username,
        "role": role.value,
        "iat": int(now.timestamp()),
        "exp": int((now + timedelta(minutes=cfg.jwt_expire_minutes)).timestamp()),
    }
    return jwt.encode(payload, cfg.jwt_secret, algorithm="HS256")


def decode_access_token(token: str, settings: Settings | None = None) -> AuthenticatedUser:
    cfg = settings or get_settings()
    try:
        payload = jwt.decode(token, cfg.jwt_secret, algorithms=["HS256"])
        return AuthenticatedUser(
            user_id=str(payload["sub"]),
            tenant_id=str(payload["tid"]),
            username=str(payload["usr"]),
            role=Role(str(payload["role"])),
        )
    except (jwt.PyJWTError, KeyError, ValueError) as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail=f"Invalid or expired JWT token: {exc}",
        ) from exc


def get_current_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
    settings: Settings = Depends(get_settings),
) -> AuthenticatedUser:
    if credentials is None or not credentials.credentials:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Missing Bearer JWT token",
        )
    return decode_access_token(credentials.credentials, settings=settings)


def require_roles(*allowed_roles: Role):
    allowed = set(allowed_roles)

    def _dependency(user: AuthenticatedUser = Depends(get_current_user)) -> AuthenticatedUser:
        if user.role not in allowed:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=(
                    f"Role '{user.role.value}' is not authorized. "
                    f"Required: {sorted(r.value for r in allowed)}"
                ),
            )
        return user

    return _dependency
