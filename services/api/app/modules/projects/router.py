from typing import Literal

from fastapi import APIRouter, Query
from pydantic import BaseModel, ConfigDict
from pymongo import DESCENDING
from pymongo.errors import DuplicateKeyError

from app.core.auth import AnyMember, Lead
from app.core.db import TenantRepo, get_db, new_id, public
from app.core.errors import AppError, not_found
from app.domain.models import RepoRef, utcnow

router = APIRouter(prefix="/projects", tags=["projects"])


class ProjectCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    client_id: str
    repo: RepoRef
    schedule: Literal["manual", "on_pr", "weekly"] = "on_pr"
    monitoring: bool = False


def repo(tenant_id: str) -> TenantRepo:
    return TenantRepo(get_db(), "projects", tenant_id)


@router.get("")
async def list_projects(p: AnyMember, client_id: str | None = None, cursor: str | None = None,
                        limit: int = Query(25, ge=1, le=100)):
    flt = {"client_id": client_id} if client_id else {}
    docs = await repo(p.tenant_id).find(flt, sort=[("_id", DESCENDING)], limit=limit + 1, after=cursor)
    items = [public(d) for d in docs[:limit]]
    return {"items": items, "next_cursor": docs[limit - 1]["_id"] if len(docs) > limit else None}


@router.post("", status_code=201)
async def create_project(body: ProjectCreate, p: Lead):
    client = await TenantRepo(get_db(), "clients", p.tenant_id).get(body.client_id)
    if client is None:
        raise not_found("client")
    doc = {"_id": new_id("prj"), **body.model_dump(), "risk_score": 0, "last_audit_id": None,
           "certificate_status": None, "created_at": utcnow()}
    try:
        await repo(p.tenant_id).insert(doc)
    except DuplicateKeyError:
        raise AppError(409, "project_exists", "this repository is already connected") from None
    return public(doc)


@router.get("/{project_id}")
async def get_project(project_id: str, p: AnyMember):
    doc = await repo(p.tenant_id).get(project_id)
    if doc is None:
        raise not_found("project")
    return public(doc)
