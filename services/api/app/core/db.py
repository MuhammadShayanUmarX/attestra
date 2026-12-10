"""MongoDB access. One client per process; every collection access goes through TenantRepo."""
from __future__ import annotations

import secrets
import time
from typing import Any

from pymongo import ASCENDING, DESCENDING, AsyncMongoClient
from pymongo.asynchronous.client_session import AsyncClientSession
from pymongo.asynchronous.database import AsyncDatabase

_client: AsyncMongoClient | None = None
_db: AsyncDatabase | None = None


async def connect(uri: str, db_name: str) -> AsyncDatabase:
    global _client, _db
    _client = AsyncMongoClient(uri, tz_aware=True, uuidRepresentation="standard")
    _db = _client[db_name]
    await ensure_indexes(_db)
    return _db


async def disconnect() -> None:
    global _client, _db
    if _client is not None:
        await _client.close()
    _client, _db = None, None


def get_db() -> AsyncDatabase:
    if _db is None:
        raise RuntimeError("database not connected")
    return _db


def client() -> AsyncMongoClient:
    if _client is None:
        raise RuntimeError("database not connected")
    return _client


def new_id(prefix: str) -> str:
    """Readable, time-ordered, unguessable ids: aud_<11 hex ms><16 hex random>.

    Sorting or paging by _id is creation order (lists rely on this); 64 random bits keep ids unguessable.
    """
    return f"{prefix}_{time.time_ns() // 1_000_000:011x}{secrets.token_hex(8)}"


async def ensure_indexes(db: AsyncDatabase) -> None:
    await db.users.create_index([("tenant_id", ASCENDING), ("email", ASCENDING)], unique=True)
    await db.clients.create_index([("tenant_id", ASCENDING), ("name", ASCENDING)])
    await db.projects.create_index([("tenant_id", ASCENDING), ("client_id", ASCENDING)])
    await db.projects.create_index([("tenant_id", ASCENDING), ("repo.provider", ASCENDING), ("repo.full_name", ASCENDING)], unique=True)
    await db.audits.create_index([("tenant_id", ASCENDING), ("project_id", ASCENDING), ("created_at", DESCENDING)])
    await db.audits.create_index([("tenant_id", ASCENDING), ("idempotency_key", ASCENDING)], unique=True,
                                 partialFilterExpression={"idempotency_key": {"$type": "string"}})
    await db.findings.create_index([("tenant_id", ASCENDING), ("audit_id", ASCENDING), ("severity", ASCENDING)])
    await db.ledger.create_index([("tenant_id", ASCENDING), ("created_at", ASCENDING)])
    await db.credit_balances.create_index("tenant_id", unique=True)
    # A GitHub installation belongs to exactly one tenant.
    await db.installations.create_index("installation_id", unique=True)
    await db.installations.create_index([("tenant_id", ASCENDING), ("created_at", DESCENDING)])
    await db.audit_events.create_index([("tenant_id", ASCENDING), ("audit_id", ASCENDING), ("seq", ASCENDING)], unique=True)
    await db.audits.create_index([("status", ASCENDING), ("lease_until", ASCENDING)])
    await db.model_keys.create_index([("tenant_id", ASCENDING), ("provider", ASCENDING)], unique=True)
    await db.repo_maps.create_index([("tenant_id", ASCENDING), ("project_id", ASCENDING), ("created_at", DESCENDING)])
    await db.sites.create_index([("tenant_id", ASCENDING), ("origin", ASCENDING)], unique=True)
    await db.site_scans.create_index([("tenant_id", ASCENDING), ("site_id", ASCENDING), ("created_at", DESCENDING)])
    await db.site_scans.create_index([("status", ASCENDING)])
    await db.certificates.create_index("slug", unique=True)
    await db.certificates.create_index([("tenant_id", ASCENDING), ("project_id", ASCENDING), ("issued_at", DESCENDING)])
    await db.reviews.create_index([("tenant_id", ASCENDING), ("finding_id", ASCENDING)], unique=True)


class TenantRepo:
    """Collection wrapper that injects tenant_id into every filter and insert.

    Routers never touch raw collections (docs/architecture/06-data-model.md, threat T5).
    """

    def __init__(self, db: AsyncDatabase, name: str, tenant_id: str):
        if not tenant_id:
            raise ValueError("tenant_id required")
        self.col = db[name]
        self.tenant_id = tenant_id

    def _f(self, flt: dict[str, Any] | None) -> dict[str, Any]:
        f = dict(flt or {})
        if "tenant_id" in f and f["tenant_id"] != self.tenant_id:
            raise PermissionError("cross-tenant query")
        f["tenant_id"] = self.tenant_id
        return f

    async def get(self, _id: str, session: AsyncClientSession | None = None) -> dict | None:
        return await self.col.find_one(self._f({"_id": _id}), session=session)

    async def find(self, flt: dict | None = None, *, sort: list | None = None,
                   limit: int = 25, after: str | None = None) -> list[dict]:
        f = self._f(flt)
        if after:
            f["_id"] = {"$lt": after} if sort and sort[0][1] == DESCENDING else {"$gt": after}
        cur = self.col.find(f).sort(sort or [("_id", ASCENDING)]).limit(limit)
        return [d async for d in cur]

    async def insert(self, doc: dict, session: AsyncClientSession | None = None) -> dict:
        doc = {**doc, "tenant_id": self.tenant_id}
        await self.col.insert_one(doc, session=session)
        return doc

    async def update(self, _id: str, changes: dict, session: AsyncClientSession | None = None,
                     extra_filter: dict | None = None) -> dict | None:
        flt = self._f({"_id": _id, **(extra_filter or {})})
        return await self.col.find_one_and_update(flt, {"$set": changes}, return_document=True, session=session)


    async def update_many(self, flt: dict, changes: dict) -> int:
        res = await self.col.update_many(self._f(flt), {"$set": changes})
        return res.modified_count


def public(doc: dict | None) -> dict | None:
    """Mongo document -> API shape (`_id` -> `id`, internal fields removed)."""
    if doc is None:
        return None
    out = {k: v for k, v in doc.items() if k not in ("_id", "tenant_id", "idempotency_key")}
    out["id"] = doc["_id"]
    return out
