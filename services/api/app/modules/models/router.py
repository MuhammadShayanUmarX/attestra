"""Workspace model settings: bring your own API key (BYOK, ADR-0012).

Keys are encrypted at rest, never returned (only the last four characters), and only owners/leads manage them.
Exactly one connection per workspace is the default the agents use.
"""
from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Response
from pydantic import BaseModel, ConfigDict, Field
from pymongo import ReturnDocument

from app.core.auth import AnyMember, Lead
from app.core.config import Settings, get_settings
from app.core.crypto import encrypt
from app.core.db import client, get_db, new_id
from app.core.errors import AppError, not_found
from app.domain.models import utcnow
from app.modules.models.providers import PROVIDERS, check_base_url, get_validator

router = APIRouter(prefix="/settings/models", tags=["settings"])
Cfg = Annotated[Settings, Depends(get_settings)]


def view(d: dict) -> dict:
    p = PROVIDERS[d["provider"]]
    return {"provider": d["provider"], "name": p.name, "key_last4": d.get("key_last4"), "base_url": d.get("base_url"),
            "model": d.get("model"), "available_models": d.get("available_models", []), "is_default": d.get("is_default", False),
            "validated_at": d.get("validated_at"), "updated_at": d.get("updated_at")}


@router.get("/providers")
async def providers(p: AnyMember):
    return {"items": [{"id": v.id, "name": v.name, "needs_key": v.needs_key, "needs_base_url": v.needs_base_url,
                       "key_hint": v.key_hint, "docs": v.docs} for v in PROVIDERS.values()]}


@router.get("")
async def list_connections(p: AnyMember):
    docs = [d async for d in get_db().model_keys.find({"tenant_id": p.tenant_id}).sort("created_at", 1)]
    return {"items": [view(d) for d in docs]}


class ConnectionIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    api_key: str | None = Field(None, min_length=8, max_length=500)
    base_url: str | None = Field(None, max_length=300)


@router.put("/{provider}")
async def connect(provider: str, body: ConnectionIn, p: Lead, s: Cfg):
    prov = PROVIDERS.get(provider)
    if prov is None:
        raise not_found("provider")
    key = (body.api_key or "").strip() or None
    if prov.needs_key and not key:
        raise AppError(422, "api_key_required", f"enter your {prov.name} API key")
    base = None
    if prov.needs_base_url:
        if not body.base_url:
            raise AppError(422, "base_url_required", "enter the endpoint URL")
        base = check_base_url(body.base_url.strip(), allow_private=s.attestra_env in ("local", "test"))
    models = await get_validator().validate(provider, key, base)
    col = get_db().model_keys
    now = utcnow()
    first = await col.count_documents({"tenant_id": p.tenant_id}) == 0
    existing = await col.find_one({"tenant_id": p.tenant_id, "provider": provider})
    model = existing.get("model") if existing and existing.get("model") in models else (models[0] if models else None)
    doc = await col.find_one_and_update(
        {"tenant_id": p.tenant_id, "provider": provider},
        {"$set": {"key_enc": encrypt(key) if key else None, "key_last4": key[-4:] if key else None, "base_url": base,
                  "available_models": models, "model": model, "validated_at": now, "updated_at": now, "updated_by": p.user_id},
         "$setOnInsert": {"_id": new_id("mdl"), "created_at": now, "is_default": first}},
        upsert=True, return_document=ReturnDocument.AFTER)
    return view(doc)


class ConnectionPatch(BaseModel):
    model_config = ConfigDict(extra="forbid")
    model: str | None = Field(None, min_length=1, max_length=200)
    is_default: bool | None = None


@router.patch("/{provider}")
async def update(provider: str, body: ConnectionPatch, p: Lead):
    col = get_db().model_keys
    doc = await col.find_one({"tenant_id": p.tenant_id, "provider": provider})
    if doc is None:
        raise not_found("model connection")
    changes: dict = {"updated_at": utcnow()}
    if body.model is not None:
        if doc.get("available_models") and body.model not in doc["available_models"]:
            raise AppError(422, "unknown_model", "this model is not available with your key")
        changes["model"] = body.model
    if body.is_default:
        async def txn(sess):
            await col.update_many({"tenant_id": p.tenant_id}, {"$set": {"is_default": False}}, session=sess)
            await col.update_one({"_id": doc["_id"]}, {"$set": {**changes, "is_default": True}}, session=sess)
        async with client().start_session() as sess:
            await sess.with_transaction(txn)
    else:
        await col.update_one({"_id": doc["_id"]}, {"$set": changes})
    return view(await col.find_one({"_id": doc["_id"]}))


@router.delete("/{provider}", status_code=204)
async def disconnect(provider: str, p: Lead):
    col = get_db().model_keys
    doc = await col.find_one_and_delete({"tenant_id": p.tenant_id, "provider": provider})
    if doc is None:
        raise not_found("model connection")
    if doc.get("is_default"):  # promote the oldest remaining connection
        nxt = await col.find_one({"tenant_id": p.tenant_id}, sort=[("created_at", 1)])
        if nxt:
            await col.update_one({"_id": nxt["_id"]}, {"$set": {"is_default": True}})
    return Response(status_code=204)
