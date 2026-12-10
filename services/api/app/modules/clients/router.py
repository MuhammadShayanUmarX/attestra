from fastapi import APIRouter
from pydantic import BaseModel, ConfigDict, Field

from app.core.auth import AnyMember, Lead
from app.core.db import TenantRepo, get_db, new_id, public
from app.domain.models import utcnow

router = APIRouter(prefix="/clients", tags=["clients"])


def repo(tenant_id: str) -> TenantRepo:
    return TenantRepo(get_db(), "clients", tenant_id)


class ClientCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str = Field(min_length=1, max_length=120)


@router.get("")
async def list_clients(p: AnyMember):
    docs = await repo(p.tenant_id).find({}, sort=[("name", 1)], limit=200)
    return {"items": [public(d) for d in docs], "next_cursor": None}


@router.post("", status_code=201)
async def create_client(body: ClientCreate, p: Lead):
    doc = {"_id": new_id("cli"), "name": body.name.strip(), "created_at": utcnow()}
    await repo(p.tenant_id).insert(doc)
    return public(doc)
