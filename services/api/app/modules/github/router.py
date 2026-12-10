from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Header, Request, Response
from pydantic import BaseModel, ConfigDict, Field
from pymongo import DESCENDING
from pymongo.errors import DuplicateKeyError

from app.core.auth import AnyMember, Lead
from app.core.config import Settings, get_settings
from app.core.db import TenantRepo, get_db, new_id, public
from app.core.errors import AppError, not_found
from app.domain.models import utcnow
from app.modules.github import state, webhooks
from app.modules.github.client import get_github

router = APIRouter(prefix="/github", tags=["github"])
hooks = APIRouter(tags=["webhooks"])
Cfg = Annotated[Settings, Depends(get_settings)]


def installs(tenant_id: str) -> TenantRepo:
    return TenantRepo(get_db(), "installations", tenant_id)


async def owned(tenant_id: str, installation_id: int) -> dict:
    doc = await installs(tenant_id).col.find_one({"tenant_id": tenant_id, "installation_id": installation_id})
    if doc is None:
        raise not_found("installation")
    if doc["status"] != "active":
        raise AppError(409, "installation_inactive", f"this GitHub installation is {doc['status']}")
    return doc


@router.get("/install-url")
async def install_url(p: Lead, s: Cfg):
    st = state.sign(s, p.tenant_id, p.user_id)
    if s.github_fake:  # local demo: skip github.com and land straight on the callback
        return {"url": f"{s.app_url}/github/callback?installation_id=1000001&setup_action=install&state={st}"}
    return {"url": f"https://github.com/apps/{s.github_app_slug}/installations/new?state={st}"}


class InstallationClaim(BaseModel):
    model_config = ConfigDict(extra="forbid")
    installation_id: int = Field(gt=0)
    state: str = Field(min_length=10, max_length=2048)


@router.post("/installations", status_code=201)
async def claim_installation(body: InstallationClaim, p: Lead, s: Cfg, response: Response):
    state.verify(s, body.state, p.tenant_id, p.user_id)
    col = installs(p.tenant_id).col
    existing = await col.find_one({"installation_id": body.installation_id})
    if existing is not None:
        if existing["tenant_id"] != p.tenant_id:
            raise AppError(409, "installation_claimed", "this GitHub installation is linked to another workspace")
        response.status_code = 200
        return public(existing)
    info = await get_github().get_installation(body.installation_id)  # proves the installation exists
    doc = {"_id": new_id("ghi"), "installation_id": body.installation_id, "account_login": info["account_login"],
           "account_type": info["account_type"], "repository_selection": info["repository_selection"],
           "status": "active", "created_by": p.user_id, "created_at": utcnow()}
    try:
        await installs(p.tenant_id).insert(doc)
    except DuplicateKeyError:
        raise AppError(409, "installation_claimed", "this GitHub installation is linked to another workspace") from None
    return public(doc)


@router.get("/installations")
async def list_installations(p: AnyMember):
    docs = await installs(p.tenant_id).find({}, sort=[("created_at", DESCENDING)], limit=50)
    return {"items": [public(d) for d in docs], "next_cursor": None}


@router.get("/installations/{installation_id}/repos")
async def list_repos(installation_id: int, p: AnyMember):
    await owned(p.tenant_id, installation_id)
    repos = await get_github().list_repos(installation_id)
    connected = {d["repo"]["full_name"]: d["_id"] async for d in get_db().projects.find(
        {"tenant_id": p.tenant_id, "repo.provider": "github"}, {"repo.full_name": 1})}
    return {"items": [{**r, "project_id": connected.get(r["full_name"])} for r in repos]}


class RepoImport(BaseModel):
    model_config = ConfigDict(extra="forbid")
    installation_id: int = Field(gt=0)
    client_id: str
    repos: list[str] = Field(min_length=1, max_length=100)
    schedule: Literal["manual", "on_pr", "weekly"] = "on_pr"


@router.post("/import", status_code=201)
async def import_repos(body: RepoImport, p: Lead):
    await owned(p.tenant_id, body.installation_id)
    if await TenantRepo(get_db(), "clients", p.tenant_id).get(body.client_id) is None:
        raise not_found("client")
    available = {r["full_name"]: r for r in await get_github().list_repos(body.installation_id)}
    unknown = sorted(set(body.repos) - available.keys())
    if unknown:
        raise AppError(422, "repo_not_in_installation", "these repositories are not shared with Attestra", {"repos": unknown})
    projects = TenantRepo(get_db(), "projects", p.tenant_id)
    created, skipped = [], []
    for name in dict.fromkeys(body.repos):  # de-duplicate, keep order
        r = available[name]
        doc = {"_id": new_id("prj"), "client_id": body.client_id, "schedule": body.schedule, "monitoring": False,
               "repo": {"provider": "github", "full_name": name, "default_branch": r["default_branch"],
                        "installation_id": str(body.installation_id)},
               "repo_access": "active", "risk_score": 0, "last_audit_id": None, "certificate_status": None,
               "created_at": utcnow()}
        try:
            await projects.insert(doc)
            created.append(public(doc))
        except DuplicateKeyError:
            skipped.append(name)
    return {"created": created, "skipped": skipped}


@hooks.post("/webhooks/github", status_code=204)
async def github_webhook(request: Request, s: Cfg,
                         x_github_event: Annotated[str, Header()],
                         x_hub_signature_256: Annotated[str | None, Header()] = None):
    raw = await request.body()
    webhooks.verify_signature(s.github_webhook_secret, raw, x_hub_signature_256)
    await webhooks.handle(get_db(), x_github_event, await request.json())
    return Response(status_code=204)
