from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Header, Query
from pydantic import BaseModel, ConfigDict, Field
from pymongo import DESCENDING
from pymongo.errors import DuplicateKeyError

from app.core.auth import AnyMember, Engineer
from app.core.config import Settings, get_settings
from app.core.db import TenantRepo, client, get_db, new_id, public
from app.core.errors import AppError, not_found
from app.domain.models import AUDIT_TRANSITIONS, AuditStatus, utcnow
from app.modules.audits import credits
from app.modules.audits.queue import JobQueue, get_queue

router = APIRouter(prefix="/audits", tags=["audits"])

AGENTS = ["prepare", "cartographer", "security", "reliability", "reproducer", "fixer", "referee", "reporter"]


class AuditCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    project_id: str
    ref: str = Field("main", min_length=1, max_length=255)
    depth: Literal["quick", "full"] = "full"
    request_signoff: bool = False


def audits(tenant_id: str) -> TenantRepo:
    return TenantRepo(get_db(), "audits", tenant_id)


@router.post("", status_code=202)
async def create_audit(
    body: AuditCreate, p: Engineer,
    settings: Annotated[Settings, Depends(get_settings)],
    queue: Annotated[JobQueue, Depends(get_queue)],
    idempotency_key: Annotated[str | None, Header(max_length=64)] = None,
):
    db = get_db()
    a_repo = audits(p.tenant_id)
    if idempotency_key:
        existing = await a_repo.col.find_one({"tenant_id": p.tenant_id, "idempotency_key": idempotency_key})
        if existing:
            return public(existing)

    if await TenantRepo(db, "projects", p.tenant_id).get(body.project_id) is None:
        raise not_found("project")
    # BYOK (ADR-0012): no credits are reserved until the workspace has a model to audit with.
    if not await db.model_keys.find_one({"tenant_id": p.tenant_id, "is_default": True, "model": {"$ne": None}}, {"_id": 1}):
        raise AppError(409, "model_key_required", "add an AI model key in Settings → AI models before running an audit")

    cost = settings.credits_full if body.depth == "full" else settings.credits_quick
    cap = settings.cap_full_usd_minor if body.depth == "full" else settings.cap_quick_usd_minor
    now = utcnow()
    doc = {
        "_id": new_id("aud"), "project_id": body.project_id, "ref": body.ref, "commit_sha": None,
        "depth": body.depth, "request_signoff": body.request_signoff, "status": AuditStatus.QUEUED.value,
        "steps": [{"agent": a, "status": "waiting", "started_at": None, "finished_at": None, "summary": ""} for a in AGENTS],
        "counts": {"candidates": 0, "confirmed": 0, "verified_fixes": 0, "by_severity": {}},
        "cost": {"usd_minor": 0, "cap_usd_minor": cap}, "credits_reserved": cost,
        "error": None, "created_at": now, "finished_at": None, "created_by": p.user_id,
    }
    if idempotency_key:
        doc["idempotency_key"] = idempotency_key

    async def txn(s):
        await credits.reserve(db, s, p.tenant_id, cost, ref=doc["_id"])
        await a_repo.insert(doc, session=s)

    async with client().start_session() as s:
        try:
            # with_transaction retries TransientTransactionError (write conflicts under concurrency)
            await s.with_transaction(txn)
        except DuplicateKeyError:
            # Same Idempotency-Key raced in concurrently: return the audit that won.
            return public(await a_repo.col.find_one({"tenant_id": p.tenant_id, "idempotency_key": idempotency_key}))
        except credits.InsufficientCredits:
            raise AppError(402, "insufficient_credits", "not enough audit credits",
                           {"required": cost, "available": await credits.balance(db, p.tenant_id)}) from None

    await queue.enqueue_audit(doc["_id"], p.tenant_id, body.depth)
    return public(doc)


@router.get("")
async def list_audits(p: AnyMember, project_id: str | None = None, status: AuditStatus | None = None,
                      cursor: str | None = None, limit: int = Query(25, ge=1, le=100)):
    flt: dict = {}
    if project_id:
        flt["project_id"] = project_id
    if status:
        flt["status"] = status.value
    docs = await audits(p.tenant_id).find(flt, sort=[("_id", DESCENDING)], limit=limit + 1, after=cursor)
    return {"items": [public(d) for d in docs[:limit]], "next_cursor": docs[limit - 1]["_id"] if len(docs) > limit else None}


@router.get("/{audit_id}")
async def get_audit(audit_id: str, p: AnyMember):
    doc = await audits(p.tenant_id).get(audit_id)
    if doc is None:
        raise not_found("audit")
    return public(doc)


@router.post("/{audit_id}/cancel")
async def cancel_audit(audit_id: str, p: Engineer, queue: Annotated[JobQueue, Depends(get_queue)]):
    db, repo = get_db(), audits(p.tenant_id)
    doc = await repo.get(audit_id)
    if doc is None:
        raise not_found("audit")
    current = AuditStatus(doc["status"])
    if AuditStatus.CANCELLED not in AUDIT_TRANSITIONS[current]:
        raise AppError(409, "invalid_state", f"cannot cancel an audit that is {current.value}")

    async def txn(s):
        # Conditional update guards against a worker changing status concurrently.
        upd = await repo.update(audit_id, {"status": "cancelled", "finished_at": utcnow()},
                                session=s, extra_filter={"status": current.value})
        if upd is None:
            raise AppError(409, "invalid_state", "audit status changed, retry")
        if current == AuditStatus.QUEUED:   # nothing consumed yet: full refund
            await credits.refund(db, s, p.tenant_id, doc["credits_reserved"], ref=audit_id)
        return upd

    async with client().start_session() as s:
        updated = await s.with_transaction(txn)
    await queue.cancel_audit(audit_id)
    return public(updated)


@router.get("/{audit_id}/map")
async def get_repo_map(audit_id: str, p: AnyMember):
    """The Cartographer's repo map for this audit (routes, flows, frameworks, test command)."""
    if await audits(p.tenant_id).get(audit_id) is None:
        raise not_found("audit")
    doc = await TenantRepo(get_db(), "repo_maps", p.tenant_id).get(audit_id)
    if doc is None:
        raise AppError(409, "map_not_ready", "the Cartographer has not mapped this audit yet")
    return {"audit_id": audit_id, "commit_sha": doc["commit_sha"], "created_at": doc["created_at"], **doc["map"]}


@router.get("/{audit_id}/events")
async def list_events(audit_id: str, p: AnyMember, after: int = Query(0, ge=0), limit: int = Query(200, ge=1, le=500)):
    """Progress feed for the live timeline: events with seq > after, oldest first (poll with the last seq seen)."""
    if await audits(p.tenant_id).get(audit_id) is None:
        raise not_found("audit")
    cur = get_db().audit_events.find({"tenant_id": p.tenant_id, "audit_id": audit_id, "seq": {"$gt": after}},
                                     {"_id": 0, "tenant_id": 0}).sort("seq", 1).limit(limit)
    items = [e async for e in cur]
    return {"items": items, "last_seq": items[-1]["seq"] if items else after}
