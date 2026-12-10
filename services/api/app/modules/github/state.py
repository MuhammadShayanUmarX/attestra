"""Signed `state` for the install round-trip: binds the callback to the tenant and user who started it (CSRF)."""
import secrets
from datetime import UTC, datetime, timedelta

import jwt

from app.core.config import Settings
from app.core.errors import AppError

AUD = "attestra:github-install"


def sign(s: Settings, tenant_id: str, user_id: str) -> str:
    now = datetime.now(UTC)
    return jwt.encode({"tid": tenant_id, "sub": user_id, "aud": AUD, "iss": s.jwt_issuer, "n": secrets.token_hex(8),
                       "iat": now, "exp": now + timedelta(minutes=10)}, s.jwt_secret, algorithm="HS256")


def verify(s: Settings, token: str, tenant_id: str, user_id: str) -> None:
    try:
        c = jwt.decode(token, s.jwt_secret, algorithms=["HS256"], audience=AUD, issuer=s.jwt_issuer)
    except jwt.PyJWTError:
        raise AppError(400, "invalid_state", "the install link expired or was tampered with; start again") from None
    if c["tid"] != tenant_id or c["sub"] != user_id:
        raise AppError(400, "invalid_state", "this install was started by another account")
