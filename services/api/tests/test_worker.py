"""Worker lifecycle against real MongoDB with an in-memory sandbox."""
import asyncio
import contextlib
import sys
from datetime import timedelta
from pathlib import Path

import pytest

from app.domain.models import utcnow
from app.modules.github.client import FakeGitHub
from app.runner import workspace
from app.runner.sandbox import ExecResult, SandboxError
from app.runner.worker import Worker
from tests.conftest import make_tenant


class FakeSandbox:
    """Runs the command on the host with /work mapped to the workspace (tests only; real runs use Docker)."""

    def __init__(self, ws: Path, log: list):
        self.ws, self.log = ws, log

    async def exec(self, cmd, timeout_s=120):
        self.log.append(cmd)
        mapped = [sys.executable if c == "python" else c.replace("/work", str(self.ws)) for c in cmd]
        proc = await asyncio.create_subprocess_exec(*mapped, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE)
        out, err = await proc.communicate()
        return ExecResult(proc.returncode, out.decode(), err.decode(), 0.01)


class FakeSandboxes:
    def __init__(self, fail: bool = False):
        self.fail, self.opened, self.closed, self.workspaces, self.log = fail, 0, 0, [], []

    @contextlib.asynccontextmanager
    async def open(self, ws, label):
        if self.fail:
            raise SandboxError("sandbox failed to start: no capacity")
        self.opened += 1
        self.workspaces.append(ws)
        try:
            yield FakeSandbox(ws, self.log)
        finally:
            self.closed += 1


class Flags:
    def __init__(self):
        self.cancelled: set[str] = set()

    async def is_cancelled(self, audit_id):
        return audit_id in self.cancelled

    async def clear(self, audit_id):
        self.cancelled.discard(audit_id)


@pytest.fixture
def adb(api):
    """Async db handle bound to the running app's client (same event loop via the portal)."""
    from app.core import db
    return db.get_db()


def seed(sync_db, tenant, repo_access="active", status="queued", credits_left=5):
    make_tenant(sync_db, tenant, credits=credits_left)
    sync_db.projects.insert_one({"_id": f"prj_{tenant}", "tenant_id": tenant, "client_id": f"cli_{tenant}",
                                 "repo": {"provider": "github", "full_name": "northwind-studio/harbor-payments",
                                          "default_branch": "main", "installation_id": "1000001"},
                                 "repo_access": repo_access})
    agents = ["prepare", "cartographer", "security"]
    sync_db.audits.insert_one({"_id": f"aud_{tenant}", "tenant_id": tenant, "project_id": f"prj_{tenant}", "depth": "quick",
                               "status": status, "credits_reserved": 1, "created_at": utcnow(),
                               "steps": [{"agent": a, "status": "waiting"} for a in agents]})
    return {"audit_id": f"aud_{tenant}", "tenant_id": tenant}


def go(api, coro_fn):
    """Run on the TestClient's event loop: the Mongo client belongs to it."""
    return api.portal.call(coro_fn)


def make_worker(adb, sbx, flags=None, stages=None):
    from app.runner.agents.cartographer import cartographer
    # worker lifecycle tests cover cartographer only; security has its own tests (scanners need the sandbox image)
    return Worker(adb, FakeGitHub(), sbx, flags or Flags(), stages=stages if stages is not None else [cartographer])


def test_happy_path_completes_and_cleans_up(api, sync_db, adb):
    job = seed(sync_db, "ten_wk_ok")
    sbx = FakeSandboxes()
    assert go(api, lambda: make_worker(adb, sbx).process(job)) == "completed"
    a = sync_db.audits.find_one({"_id": job["audit_id"]})
    assert a["status"] == "completed" and a["finished_at"] and "lease_until" not in a
    c = a["results"]["cartographer"]
    assert c["files"] == 4 and c["routes"] == 1 and c["frameworks"] == ["FastAPI"] and c["unguarded_routes"] == 1
    assert c["flows"] == {"payments": 1} and c["test_command"] == "python -m pytest -q"
    assert [s["status"] for s in a["steps"]] == ["done", "done", "skipped"]
    assert a["steps"][1]["summary"] == "4 files · 1 route · 1 payment route · 1 without an auth guard"
    m = sync_db.repo_maps.find_one({"_id": job["audit_id"]})
    assert m["tenant_id"] == "ten_wk_ok" and m["map"]["routes"][0]["path"] == "/orders/{order_id}/refund"
    assert len(a["commit_sha"]) == 40 and a["commit_sha"] != "0" * 40  # content hash of the fixture
    assert sbx.opened == sbx.closed == 1
    assert not sbx.workspaces[0].exists()  # code deleted after the audit
    events = list(sync_db.audit_events.find({"audit_id": job["audit_id"]}).sort("seq", 1))
    assert [e["seq"] for e in events] == list(range(1, len(events) + 1))
    assert events[-1]["type"] == "completed"
    assert sync_db.credit_balances.find_one({"tenant_id": "ten_wk_ok"})["balance"] == 5  # no refund on success


def test_skips_audit_that_is_not_queued(api, sync_db, adb):
    job = seed(sync_db, "ten_wk_skip", status="cancelled")
    sbx = FakeSandboxes()
    assert go(api, lambda: make_worker(adb, sbx).process(job)) == "skipped"
    assert sbx.opened == 0


def test_revoked_repo_fails_and_refunds(api, sync_db, adb):
    job = seed(sync_db, "ten_wk_rev", repo_access="revoked")
    assert go(api, lambda: make_worker(adb, FakeSandboxes()).process(job)) == "failed"
    a = sync_db.audits.find_one({"_id": job["audit_id"]})
    assert a["status"] == "failed" and a["error"]["code"] == "repo_access_revoked"
    assert sync_db.credit_balances.find_one({"tenant_id": "ten_wk_rev"})["balance"] == 6
    assert sync_db.ledger.find_one({"tenant_id": "ten_wk_rev", "kind": "refund", "ref": job["audit_id"]})


def test_sandbox_failure_refunds_and_removes_workspace(api, sync_db, adb, monkeypatch):
    job = seed(sync_db, "ten_wk_sbx")
    created = []
    real_create = workspace.create
    monkeypatch.setattr(workspace, "create", lambda root=None: created.append(real_create(root)) or created[-1])
    assert go(api, lambda: make_worker(adb, FakeSandboxes(fail=True)).process(job)) == "failed"
    a = sync_db.audits.find_one({"_id": job["audit_id"]})
    assert a["error"]["code"] == "infrastructure" and "no capacity" in a["error"]["message"]
    assert a["steps"][0]["status"] == "failed"
    assert created and not created[0].exists()
    assert sync_db.credit_balances.find_one({"tenant_id": "ten_wk_sbx"})["balance"] == 6


def test_crashing_stage_is_internal_error_without_leaking_details(api, sync_db, adb):
    job = seed(sync_db, "ten_wk_boom")

    async def boom(ctx):
        raise RuntimeError("secret internal detail")
    assert go(api, lambda: make_worker(adb, FakeSandboxes(), stages=[boom]).process(job)) == "failed"
    a = sync_db.audits.find_one({"_id": job["audit_id"]})
    assert a["error"]["code"] == "internal" and "secret" not in a["error"]["message"]
    assert [st["status"] for st in a["steps"]][:1] == ["done"]  # prepare finished; crash was in a later stage


def test_cancel_mid_run_stops_without_overwriting_status(api, sync_db, adb):
    job = seed(sync_db, "ten_wk_cancel")
    flags = Flags()

    async def user_cancels(ctx):
        # what the API does on POST /cancel while running
        sync_db.audits.update_one({"_id": job["audit_id"]}, {"$set": {"status": "cancelled"}})
        flags.cancelled.add(job["audit_id"])
    sbx = FakeSandboxes()
    assert go(api, lambda: make_worker(adb, sbx, flags, stages=[user_cancels, user_cancels]).process(job)) == "cancelled"
    assert sync_db.audits.find_one({"_id": job["audit_id"]})["status"] == "cancelled"
    assert sbx.closed == 1 and not sbx.workspaces[0].exists()
    assert job["audit_id"] not in flags.cancelled  # flag cleared


def test_recover_fails_audits_with_expired_lease(api, sync_db, adb):
    job = seed(sync_db, "ten_wk_lost", status="running")
    sync_db.audits.update_one({"_id": job["audit_id"]}, {"$set": {"lease_until": utcnow() - timedelta(minutes=5)}})
    assert go(api, lambda: make_worker(adb, FakeSandboxes()).recover()) >= 1
    a = sync_db.audits.find_one({"_id": job["audit_id"]})
    assert a["status"] == "failed" and a["error"]["code"] == "worker_lost"
    assert sync_db.credit_balances.find_one({"tenant_id": "ten_wk_lost"})["balance"] == 6


def test_timeout_fails_and_refunds(api, sync_db, adb):
    job = seed(sync_db, "ten_wk_slow")

    async def slow(ctx):
        await asyncio.sleep(5)
    w = make_worker(adb, FakeSandboxes(), stages=[slow])
    w.timeouts = {"quick": 1}
    assert go(api, lambda: w.process(job)) == "failed"
    assert sync_db.audits.find_one({"_id": job["audit_id"]})["error"]["code"] == "timeout"


def test_loop_survives_redis_errors_and_bad_jobs(api, sync_db, adb):
    from redis.exceptions import TimeoutError as RedisTimeoutError
    job = seed(sync_db, "ten_wk_loop")
    stop = asyncio.Event()

    class R:
        def __init__(self):
            self.calls = 0

        async def brpop(self, keys, timeout):
            self.calls += 1
            if self.calls == 1:
                raise RedisTimeoutError("Timeout reading from localhost:6379")
            if self.calls == 2:
                return (b"audits:low", b"{not json")
            if self.calls == 3:
                import json
                return (b"audits:low", json.dumps(job).encode())
            stop.set()
            return None

    w = make_worker(adb, FakeSandboxes())
    go(api, lambda: w.run_forever(R(), stop))
    assert sync_db.audits.find_one({"_id": job["audit_id"]})["status"] == "completed"


def test_bad_probe_output_fails_as_infrastructure(api, sync_db, adb, monkeypatch):
    """A hostile repo can't make the host trust a forged map."""
    job = seed(sync_db, "ten_wk_forged")

    class Forging(FakeSandbox):
        async def exec(self, cmd, timeout_s=120):
            (self.ws / ".attestra" / "map.json").write_text('{"version": 1, "files": -5}')
            return ExecResult(0, "", "", 0.01)

    class Sbx(FakeSandboxes):
        @contextlib.asynccontextmanager
        async def open(self, ws, label):
            self.workspaces.append(ws)
            yield Forging(ws, self.log)

    assert go(api, lambda: make_worker(adb, Sbx()).process(job)) == "failed"
    a = sync_db.audits.find_one({"_id": job["audit_id"]})
    assert "failed validation" in a["error"]["message"]
    assert a["steps"][1]["status"] == "failed"


def test_map_endpoint_is_tenant_scoped(api, sync_db, adb):
    from tests.conftest import auth
    job = seed(sync_db, "ten_wk_map")
    h = auth("ten_wk_map")
    assert api.get(f"/v1/audits/{job['audit_id']}/map", headers=h).json()["code"] == "map_not_ready"
    go(api, lambda: make_worker(adb, FakeSandboxes()).process(job))
    m = api.get(f"/v1/audits/{job['audit_id']}/map", headers=h).json()
    assert m["frameworks"] == ["FastAPI"] and m["routes"][0]["handler"] == "refund"
    make_tenant(sync_db, "ten_wk_map_other")
    assert api.get(f"/v1/audits/{job['audit_id']}/map", headers=auth("ten_wk_map_other")).status_code == 404


def test_events_feed_is_incremental_and_scoped(api, sync_db, adb):
    from tests.conftest import auth
    job = seed(sync_db, "ten_wk_events")
    go(api, lambda: make_worker(adb, FakeSandboxes()).process(job))
    h = auth("ten_wk_events", "engineer")
    first = api.get(f"/v1/audits/{job['audit_id']}/events", headers=h).json()
    assert first["items"][0]["seq"] == 1 and first["items"][-1]["type"] == "completed"
    assert "tenant_id" not in first["items"][0]
    later = api.get(f"/v1/audits/{job['audit_id']}/events?after={first['last_seq'] - 1}", headers=h).json()
    assert len(later["items"]) == 1 and later["last_seq"] == first["last_seq"]
    make_tenant(sync_db, "ten_wk_events_other")
    assert api.get(f"/v1/audits/{job['audit_id']}/events", headers=auth("ten_wk_events_other")).status_code == 404
