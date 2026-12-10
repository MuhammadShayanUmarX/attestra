"""Audit worker: Redis queue → claim → workspace → sandbox → pipeline → cleanup.

Guarantees
- An audit is claimed with a conditional update (queued → running), so a cancelled or doubly delivered job is skipped.
- The workspace and sandbox are destroyed in `finally`, on success, failure, cancel or timeout.
- Infrastructure failures refund the reserved credits; the customer never pays for our errors.
- Progress is appended to `audit_events` (seq-ordered) for the live progress stream.
- A lease is renewed while running; on start-up, audits whose lease expired (crashed worker) are failed and refunded.
"""
from __future__ import annotations

import asyncio
import json
import logging
import socket
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from datetime import timedelta
from pathlib import Path
from typing import Any, Protocol

from pymongo import ReturnDocument
from pymongo.asynchronous.database import AsyncDatabase
from redis.exceptions import ConnectionError as RedisConnectionError
from redis.exceptions import TimeoutError as RedisTimeoutError

from app.core.db import client, new_id
from app.domain.models import utcnow
from app.modules.audits import credits
from app.modules.github.client import GitHub
from app.runner import workspace
from app.runner.agents.cartographer import cartographer
from app.runner.agents.fixer import fixer
from app.runner.agents.referee import referee
from app.runner.agents.reporter import reporter
from app.runner.agents.reproducer import reproducer
from app.runner.agents.security import security
from app.runner.errors import AuditFailed
from app.runner.sandbox import Sandbox, SandboxClient, SandboxError
from app.runner.site_scan import run_site_scan

log = logging.getLogger("attestra.runner")
QUEUES = ["sites:scan", "audits:high", "audits:low"]  # BRPOP checks in order: short scans, then paid plans
LEASE = timedelta(minutes=2)


class Cancelled(Exception):
    pass


class CancelFlags(Protocol):
    async def is_cancelled(self, audit_id: str) -> bool: ...
    async def clear(self, audit_id: str) -> None: ...


class RedisCancelFlags:
    def __init__(self, r):
        self.r = r

    async def is_cancelled(self, audit_id: str) -> bool:
        return bool(await self.r.exists(f"audits:cancel:{audit_id}"))

    async def clear(self, audit_id: str) -> None:
        await self.r.delete(f"audits:cancel:{audit_id}")


@dataclass
class AuditContext:
    """What pipeline stages get. Stages never see credentials."""
    audit: dict
    project: dict
    repo_path: Path
    commit_sha: str
    sandbox: Sandbox
    emit: Callable[[str, str, dict | None], Awaitable[None]]
    check_cancel: Callable[[], Awaitable[None]]
    step: Callable[..., Awaitable[None]]
    db: AsyncDatabase
    results: dict[str, Any] = field(default_factory=dict)
    repo_map: Any = None
    # opens an extra sandbox on the same workspace; network=True is only for installing dependencies
    open_sandbox: Callable[..., Any] | None = None


Stage = Callable[[AuditContext], Awaitable[None]]


class Worker:
    def __init__(self, db: AsyncDatabase, github: GitHub, sandboxes: SandboxClient, flags: CancelFlags, *,
                 stages: list[Stage] | None = None, max_repo_mb: int = 500, timeouts: dict[str, int] | None = None,
                 workspace_root: Path | None = None, sites_allow_private: bool = False):
        self.db, self.github, self.sandboxes, self.flags = db, github, sandboxes, flags
        self.stages = stages if stages is not None else [cartographer, security, reproducer, fixer, referee, reporter]
        self.max_repo_mb = max_repo_mb
        self.timeouts = timeouts or {"quick": 15 * 60, "full": 45 * 60}
        self.workspace_root = workspace_root
        self.sites_allow_private = sites_allow_private
        self.worker_id = f"{socket.gethostname()}:{new_id('wrk')}"

    # ------------------------------------------------------------------ state
    async def _emit(self, audit: dict, kind: str, message: str, data: dict | None = None) -> None:
        seq = await self.db.counters.find_one_and_update({"_id": f"events:{audit['_id']}"}, {"$inc": {"seq": 1}},
                                                         upsert=True, return_document=ReturnDocument.AFTER)
        await self.db.audit_events.insert_one({"_id": new_id("evt"), "tenant_id": audit["tenant_id"], "audit_id": audit["_id"],
                                               "seq": seq["seq"], "type": kind, "message": message, "data": data or {},
                                               "at": utcnow()})

    async def _step(self, audit: dict, agent: str, status: str, summary: str = "") -> None:
        now = utcnow()
        changes: dict[str, Any] = {"steps.$.status": status}
        if status == "running":
            changes["steps.$.started_at"] = now
        else:
            changes["steps.$.finished_at"] = now
            changes["steps.$.summary"] = summary
        await self.db.audits.update_one({"_id": audit["_id"], "tenant_id": audit["tenant_id"], "steps.agent": agent},
                                        {"$set": changes})

    async def _claim(self, audit_id: str, tenant_id: str) -> dict | None:
        return await self.db.audits.find_one_and_update(
            {"_id": audit_id, "tenant_id": tenant_id, "status": "queued"},
            {"$set": {"status": "running", "started_at": utcnow(), "worker": self.worker_id,
                      "lease_until": utcnow() + LEASE}},
            return_document=ReturnDocument.AFTER)

    async def _finish(self, audit: dict, status: str, *, error: dict | None = None, refund: bool = False,
                      extra: dict | None = None) -> bool:
        """running → terminal, atomically with the refund. False if someone else (cancel) got there first."""
        async def txn(s):
            upd = await self.db.audits.update_one(
                {"_id": audit["_id"], "tenant_id": audit["tenant_id"], "status": "running"},
                {"$set": {"status": status, "finished_at": utcnow(), "error": error, **(extra or {})},
                 "$unset": {"lease_until": "", "worker": ""}}, session=s)
            if upd.modified_count != 1:
                return False
            if refund:
                await credits.refund(self.db, s, audit["tenant_id"], audit.get("credits_reserved", 0), ref=audit["_id"])
            return True
        async with client().start_session() as s:
            return await s.with_transaction(txn)

    async def _lease(self, audit: dict) -> None:
        while True:
            await asyncio.sleep(LEASE.total_seconds() / 3)
            await self.db.audits.update_one({"_id": audit["_id"], "status": "running", "worker": self.worker_id},
                                            {"$set": {"lease_until": utcnow() + LEASE}})

    async def recover(self) -> int:
        """Fail and refund audits whose worker died (lease expired)."""
        n = 0
        async for a in self.db.audits.find({"status": "running", "lease_until": {"$lt": utcnow()}}):
            if await self._finish(a, "failed", refund=True,
                                  error={"code": "worker_lost", "message": "the audit worker stopped unexpectedly; credits refunded"}):
                n += 1
        return n

    # ------------------------------------------------------------------ one audit
    async def process(self, job: dict) -> str:
        audit = await self._claim(job["audit_id"], job["tenant_id"])
        if audit is None:
            log.info("skip %s: not queued (cancelled or already taken)", job["audit_id"])
            return "skipped"
        lease = asyncio.create_task(self._lease(audit))
        ws: Path | None = None
        emit = lambda kind, msg, data=None: self._emit(audit, kind, msg, data)  # noqa: E731

        async def check_cancel():
            if await self.flags.is_cancelled(audit["_id"]):
                raise Cancelled()

        try:
            async with asyncio.timeout(self.timeouts.get(audit["depth"], 15 * 60)):
                await self._step(audit, "prepare", "running")
                project = await self.db.projects.find_one({"_id": audit["project_id"], "tenant_id": audit["tenant_id"]})
                if project is None:
                    raise AuditFailed("project_missing", "the project was deleted")
                if project.get("repo_access", "active") != "active":
                    raise AuditFailed("repo_access_revoked", "Attestra no longer has access to this repository on GitHub")
                repo = project["repo"]
                await emit("prepare", f"Cloning {repo['full_name']}@{repo['default_branch']}")
                ws = workspace.create(self.workspace_root)
                token = await self.github.clone_token(int(repo["installation_id"])) if repo.get("installation_id") else None
                if token is None:
                    sha = await workspace.copy_fixture(ws, repo["full_name"])
                else:
                    sha = await workspace.clone(repo["full_name"], repo["default_branch"], token, ws, max_mb=self.max_repo_mb)
                del token
                await self.db.audits.update_one({"_id": audit["_id"]}, {"$set": {"commit_sha": sha}})
                await check_cancel()

                await emit("prepare", "Starting isolated sandbox (no network)")
                async with self.sandboxes.open(ws, audit["_id"]) as sbx:
                    await self._step(audit, "prepare", "done", "Isolated sandbox ready")
                    ctx = AuditContext(audit, project, ws / "repo", sha, sbx, emit, check_cancel,
                                       step=lambda agent, status, summary="": self._step(audit, agent, status, summary),
                                       db=self.db,
                                       open_sandbox=lambda network=False: self.sandboxes.open(ws, audit["_id"], network=network))
                    for stage in self.stages:
                        await check_cancel()
                        await stage(ctx)
                # Agents (Cartographer onward) are not wired yet: mark them skipped rather than pretending.
                await self.db.audits.update_one({"_id": audit["_id"]},
                                                {"$set": {"steps.$[s].status": "skipped"}},
                                                array_filters=[{"s.status": "waiting"}])
                await self._finish(audit, "completed", extra={"results": ctx.results})
                await emit("completed", "Audit finished")
                return "completed"
        except Cancelled:
            await self._fail_running_step(audit, "", status="cancelled")
            # The API already moved status to cancelled; nothing to refund once running.
            await emit("cancelled", "Audit cancelled")
            return "cancelled"
        except AuditFailed as e:
            await self._fail(audit, e.code, e.message, e.refund)
            return "failed"
        except TimeoutError:
            await self._fail(audit, "timeout", "the audit exceeded its time limit; credits refunded", True)
            return "failed"
        except (workspace.CloneError, SandboxError) as e:
            await self._fail(audit, "infrastructure", str(e), True)
            return "failed"
        except Exception:
            log.exception("audit %s crashed", audit["_id"])
            await self._fail(audit, "internal", "an internal error stopped the audit; credits refunded", True)
            return "failed"
        finally:
            lease.cancel()
            if ws is not None:
                workspace.remove(ws)
            await self.flags.clear(audit["_id"])

    async def _fail(self, audit: dict, code: str, message: str, refund: bool) -> None:
        await self._fail_running_step(audit, message)
        if await self._finish(audit, "failed", error={"code": code, "message": message}, refund=refund):
            await self._emit(audit, "failed", message, {"code": code})

    async def _fail_running_step(self, audit: dict, message: str, status: str = "failed") -> None:
        cur = await self.db.audits.find_one({"_id": audit["_id"]}, {"steps": 1})
        steps = (cur or {}).get("steps", [])
        running = next((s["agent"] for s in steps if s.get("status") == "running"), None)
        if running is None:  # failed before any step started
            running = "prepare" if steps and steps[0].get("status") == "waiting" else None
        if running:
            await self._step(audit, running, status, message)

    # ------------------------------------------------------------------ loop
    async def run_forever(self, r, stop: asyncio.Event) -> None:
        recovered = await self.recover()
        if recovered:
            log.warning("recovered %d audits from a lost worker", recovered)
        while not stop.is_set():
            try:
                item = await r.brpop(QUEUES, timeout=5)
            except (RedisConnectionError, RedisTimeoutError) as e:
                log.warning("redis unavailable (%s); retrying in 2 s", e)
                await asyncio.sleep(2)
                continue
            if item is None:
                continue
            try:
                job = json.loads(item[1])
            except (ValueError, TypeError):
                log.error("dropping malformed job %r", item[1][:200])
                continue
            if job.get("kind") == "site_scan":
                log.info("site scan %s → %s", job.get("scan_id"), await run_site_scan(self.db, job, self.sites_allow_private))
                continue
            log.info("audit %s → %s", job.get("audit_id"), await self.process(job))
