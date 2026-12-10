"""Fixer: edit safety, verification by real pytest runs (on the host, tests only), restore, failure modes."""
import asyncio
import os
import shutil
import sys
from pathlib import Path

import pytest

from app.domain.models import utcnow
from app.modules.models import llm as llm_mod
from app.runner.agents.fixer import FixDraft, fixer, plan_edits, regressed, suite_counts
from app.runner.sandbox import ExecResult
from tests.test_security_agent import FakeLLM, make_ctx

FIXTURE = Path(__file__).resolve().parents[1] / "app" / "runner" / "fixtures" / "sample-app"
PROOF = '''from fastapi.testclient import TestClient

from app.main import app


def test_other_customer_cannot_refund_order():
    r = TestClient(app).post("/orders/1/refund?user_id=99")
    assert r.status_code in (401, 403, 404)
'''
GOOD_FIX = {"edits": [{"file": "app/main.py", "search": '    order = ORDERS[order_id]\n',
                       "replace": '    order = ORDERS.get(order_id)\n    if order is None or order["owner_id"] != user_id:\n'
                                  '        raise HTTPException(status_code=404, detail="Order not found")\n'},
                      {"file": "app/main.py", "search": "from fastapi import FastAPI\n",
                       "replace": "from fastapi import FastAPI, HTTPException\n"}],
            "reason": "Refunds now check that the order belongs to the person asking."}


class HostSandbox:
    """Runs `env K=V python -m pytest ...` on the host with /work mapped to the workspace (tests only)."""

    def __init__(self, ws: Path):
        self.ws, self.cmds = ws, []

    async def exec(self, cmd, timeout_s=120):
        self.cmds.append(cmd)
        env = dict(os.environ)
        if cmd[0] == "env":
            cmd = list(cmd[1:])
            while "=" in cmd[0]:
                k, v = cmd.pop(0).split("=", 1)
                env[k] = os.pathsep.join(p.replace("/work", str(self.ws)) for p in v.split(":")) if k == "PYTHONPATH" else v
        mapped = [sys.executable if c == "python" else c.replace("/work", str(self.ws)) for c in cmd]
        proc = await asyncio.create_subprocess_exec(*mapped, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE,
                                                    env=env, cwd=str(self.ws))
        out, err = await proc.communicate()
        return ExecResult(proc.returncode, out.decode(), err.decode(), 0.1)


@pytest.fixture
def ws(tmp_path):
    shutil.copytree(FIXTURE, tmp_path / "repo", ignore=shutil.ignore_patterns("__pycache__"))
    (tmp_path / ".deps").mkdir()
    yield tmp_path
    llm_mod.set_llm(None)


def seed(sync_db, tenant):
    sync_db.findings.insert_one({
        "_id": f"fnd_{tenant}_0", "tenant_id": tenant, "audit_id": f"aud_{tenant}", "project_id": f"prj_{tenant}",
        "title": "Any user can refund any order", "summary": "No ownership check.", "category": "security", "severity": "high",
        "verdict": "confirmed", "status": "open", "location": {"file": "app/main.py", "start_line": 8, "end_line": 11},
        "repro": {"test_path": "test_refund.py", "before": "fail", "after": None, "test_code": PROOF}, "fix": None,
        "created_at": utcnow()})


def run(api, sync_db, ws, tenant, answer):
    model = FakeLLM(answer)
    llm_mod.set_llm(model)
    seed(sync_db, tenant)
    ctx = make_ctx(api, sync_db, ws, tenant, HostSandbox(ws))
    api.portal.call(lambda: fixer(ctx))
    return ctx, model, sync_db.findings.find_one({"_id": f"fnd_{tenant}_0"})


# ----------------------------------------------------------------------------- pure
def test_suite_counts_and_regression():
    assert suite_counts("3 passed, 1 failed, 2 errors in 0.4s") == {"passed": 3, "failed": 1, "errors": 2}
    base = {"passed": 3, "failed": 1, "errors": 0}
    assert not regressed(base, {"passed": 3, "failed": 1, "errors": 0})
    assert regressed(base, {"passed": 2, "failed": 1, "errors": 0})
    assert regressed(base, {"passed": 3, "failed": 1, "errors": 1})
    assert regressed(base, None) and not regressed(None, None)


@pytest.mark.parametrize("edit,problem", [
    ({"file": "../outside.py", "search": "x", "replace": "y"}, "not an editable"),
    ({"file": "tests/test_orders.py", "search": "def", "replace": "y"}, "not an editable"),
    ({"file": "app/main.py", "search": "nowhere to be found", "replace": "y"}, "found 0 times"),
    ({"file": "app/main.py", "search": "order", "replace": "y"}, "times"),
])
def test_unsafe_or_ambiguous_edits_are_rejected(ws, edit, problem):
    plan, err = plan_edits(ws / "repo", FixDraft.model_validate({"edits": [edit], "reason": "because reasons"}))
    assert not plan and problem in err


# ----------------------------------------------------------------------------- stage (real pytest on the host)
def test_verified_fix_is_stored_and_repo_restored(api, sync_db, ws):
    before = (ws / "repo" / "app" / "main.py").read_text()
    ctx, _, f = run(api, sync_db, ws, "ten_fx_ok", GOOD_FIX)
    assert f["fix"]["reason"].startswith("Refunds now check")
    assert "+    if order is None or order[\"owner_id\"] != user_id:" in f["fix"]["diff"]
    assert f["fix"]["diff"].startswith("--- a/app/main.py")
    assert f["repro"]["after"] == "pass" and f["repro"]["suite_passed"] >= 1
    assert (ws / "repo" / "app" / "main.py").read_text() == before  # original code restored
    assert not list((ws / "repo").glob("test_attestra_*.py"))
    assert sync_db.audits.find_one({"_id": "aud_ten_fx_ok"})["counts"]["verified_fixes"] == 1
    assert ctx.steps[-1][1] == "done"


def test_fix_that_does_not_make_proof_pass_is_retried_then_dropped(api, sync_db, ws):
    noop = {"edits": [{"file": "app/main.py", "search": "    # BUG (sample)", "replace": "    # still a bug (sample)"}],
            "reason": "Only changes a comment, which fixes nothing."}
    _, model, f = run(api, sync_db, ws, "ten_fx_bad", noop)
    assert len(model.prompts) == 2 and "still does not pass" in model.prompts[1][2]
    assert f["fix"] is None and f["repro"]["after"] is None


def test_fix_that_breaks_existing_tests_is_rejected(api, sync_db, ws):
    head = "@app.post(\"/orders/{order_id}/refund\")\nasync def refund(order_id: int, user_id: int):\n"
    breaking = {"edits": [{"file": "app/main.py", "search": head,
                           "replace": head + "    raise HTTPException(status_code=403)\n"},
                          {"file": "app/main.py", "search": "from fastapi import FastAPI\n",
                           "replace": "from fastapi import FastAPI, HTTPException\n"}],
                "reason": "Disables refunds for everyone, which breaks legitimate refunds."}
    _, model, f = run(api, sync_db, ws, "ten_fx_break", breaking)
    assert f["fix"] is None
    assert any("broke the project's other tests" in p[2] for p in model.prompts)


def test_nothing_to_fix_is_skipped(api, sync_db, ws):
    llm_mod.set_llm(FakeLLM(GOOD_FIX))
    ctx = make_ctx(api, sync_db, ws, "ten_fx_none", HostSandbox(ws))
    api.portal.call(lambda: fixer(ctx))
    assert ctx.steps[-1][1:] == ("skipped", "No proven issues to fix")
