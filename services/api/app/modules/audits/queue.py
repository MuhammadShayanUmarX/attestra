"""Job queue port. The API only enqueues; agent workers consume (docs/architecture/02-containers.md)."""
import json
from typing import Protocol

import redis.asyncio as redis

SITE_QUEUE = "sites:scan"  # short jobs: checked before audits
AUDIT_QUEUE = {"quick": "audits:low", "full": "audits:high"}


class JobQueue(Protocol):
    async def enqueue_audit(self, audit_id: str, tenant_id: str, depth: str) -> None: ...
    async def cancel_audit(self, audit_id: str) -> None: ...
    async def enqueue_site_scan(self, scan_id: str, tenant_id: str) -> None: ...


class RedisQueue:
    def __init__(self, url: str):
        self.r = redis.from_url(url)

    async def enqueue_audit(self, audit_id: str, tenant_id: str, depth: str) -> None:
        await self.r.lpush(AUDIT_QUEUE[depth], json.dumps({"audit_id": audit_id, "tenant_id": tenant_id}))

    async def enqueue_site_scan(self, scan_id: str, tenant_id: str) -> None:
        await self.r.lpush(SITE_QUEUE, json.dumps({"kind": "site_scan", "scan_id": scan_id, "tenant_id": tenant_id}))

    async def cancel_audit(self, audit_id: str) -> None:
        # Workers check this key between graph nodes.
        await self.r.set(f"audits:cancel:{audit_id}", "1", ex=3600)

    async def close(self) -> None:
        await self.r.aclose()


_queue: JobQueue | None = None


def set_queue(q: JobQueue) -> None:
    global _queue
    _queue = q


def has_queue() -> bool:
    return _queue is not None


def get_queue() -> JobQueue:
    if _queue is None:
        raise RuntimeError("queue not configured")
    return _queue
