"""Authentication (JWT) and role checks.

Sprint 0: HS256 tokens issued by `scripts/seed.py` for local use. Sprint 1 replaces the
issuer with WorkOS/SSO; the Principal contract below does not change.
"""
from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Annotated

import jwt
from fastapi import Depends, Header

from app.core.config import Settings, get_settings
from app.core.errors import AppError
from app.domain.models import Role

# Higher number = more privilege. client_viewer and reviewer are separate tracks.
ROLE_RANK = {Role.CLIENT_VIEWER: 0, Role.REVIEWER: 0, Role.ENGINEER: 1, Role.LEAD: 2, Role.OWNER: 3}


@dataclass(frozen=True)
class Principal:
    user_id: str
    tenant_id: str
    role: Role
    region: str


def issue_token(settings: Settings, user_id: str, tenant_id: str, role: Role, ttl_minutes: int = 15) -> str:
    now = datetime.now(UTC)
    claims = {"sub": user_id, "tid": tenant_id, "role": role.value, "reg": settings.attestra_region,
              "iss": settings.jwt_issuer, "iat": now, "exp": now + timedelta(minutes=ttl_minutes)}
    return jwt.encode(claims, settings.jwt_secret, algorithm="HS256")


async def current_principal(
    settings: Annotated[Settings, Depends(get_settings)],
    authorization: Annotated[str | None, Header()] = None,
) -> Principal:
    if not authorization or not authorization.lower().startswith("bearer "):
        raise AppError(401, "unauthorized", "missing bearer token")
    try:
        c = jwt.decode(authorization[7:], settings.jwt_secret, algorithms=["HS256"],
                       issuer=settings.jwt_issuer, options={"require": ["exp", "sub", "tid", "role"]})
    except jwt.PyJWTError:
        raise AppError(401, "unauthorized", "invalid or expired token") from None
    if c.get("reg") != settings.attestra_region:
        # Tenant data lives in one region only (ADR-0008).
        raise AppError(421, "wrong_region", "this tenant is served by another region",
                       {"region": c.get("reg")})
    return Principal(user_id=c["sub"], tenant_id=c["tid"], role=Role(c["role"]), region=c["reg"])


def require(minimum: Role) -> Callable[..., Principal]:
    async def dep(p: Annotated[Principal, Depends(current_principal)]) -> Principal:
        if p.role in (Role.CLIENT_VIEWER, Role.REVIEWER) and minimum not in (Role.CLIENT_VIEWER, Role.REVIEWER):
            raise AppError(403, "forbidden", "role not allowed")
        if ROLE_RANK[p.role] < ROLE_RANK[minimum]:
            raise AppError(403, "forbidden", "role not allowed")
        return p
    return dep


AnyMember = Annotated[Principal, Depends(require(Role.CLIENT_VIEWER))]
Engineer = Annotated[Principal, Depends(require(Role.ENGINEER))]
Lead = Annotated[Principal, Depends(require(Role.LEAD))]


async def _signer(p: Annotated[Principal, Depends(current_principal)]) -> Principal:
    """People allowed to sign off audit results: owner, lead, or a dedicated reviewer. Engineers cannot."""
    if p.role not in (Role.OWNER, Role.LEAD, Role.REVIEWER):
        raise AppError(403, "forbidden", "only an owner, lead or reviewer can sign off results")
    return p


Signer = Annotated[Principal, Depends(_signer)]
