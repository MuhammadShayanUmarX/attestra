"""Security agent: candidate selection, model triage (fake model), masking, failure modes. Real scanners: see bottom."""
import asyncio
import json
import shutil
import subprocess
from pathlib import Path
from types import SimpleNamespace

import pytest

from app.modules.models import llm as llm_mod
from app.modules.models.llm import LLMError, Usage
from app.runner import workspace
from app.runner.agents.cartographer import RepoMap
from app.runner.agents.security import route_leads, security
from app.runner.errors import AuditFailed
from app.runner.sandbox import ExecResult
from tests.conftest import make_tenant

FAKE_SECRET = "ghp_" + "A1b2C3d4E5f6G7h8I9j0K1l2M3n4O5p6Q7r8"  # built at runtime; not a real token

APP_PY = '''from fastapi import FastAPI
import subprocess
app = FastAPI()


@app.post("/orders/{order_id}/refund")
async def refund(order_id: int, user_id: int):
    order = db.get(order_id)
    return stripe.refund(order)


@app.get("/report")
def report(name: str):
    return subprocess.run(f"cat {name}", shell=True)
'''


class CannedSandbox:
    """Writes scanner reports the way the real tools would, without running them."""

    def __init__(self, ws: Path, semgrep: list, gitleaks: list):
        self.ws, self.semgrep, self.gitleaks, self.cmds = ws, semgrep, gitleaks, []

    async def exec(self, cmd, timeout_s=120):
        self.cmds.append(cmd)
        tools = self.ws / ".attestra"
        if cmd[0] == "semgrep":
            (tools / "semgrep.json").write_text(json.dumps({"results": self.semgrep}))
        elif cmd[0] == "gitleaks":
            (tools / "gitleaks.json").write_text(json.dumps(self.gitleaks))
        return ExecResult(0, "", "", 0.01)


class FakeLLM:
    def __init__(self, answer=None, error=None):
        self.answer, self.error, self.prompts = answer, error, []

    async def complete_json(self, conn, system, user, max_tokens=800):
        self.prompts.append((conn, system, user))
        if self.error:
            raise self.error
        a = self.answer(user) if callable(self.answer) else self.answer
        return a, Usage(100, 50)


def yes(user):
    if "subprocess" in user or "shell" in user:
        return {"is_vulnerability": True, "title": "Anyone can run commands on the server", "severity": "critical",
                "explanation": "The report endpoint passes the name straight to a shell, so an attacker can run any command.",
                "evidence_start": 13, "evidence_end": 14, "owasp": "A03", "cwe": "CWE-78", "confidence": 0.95}
    return {"is_vulnerability": True, "title": "Any user can refund any order", "severity": "high",
            "explanation": "The refund endpoint never checks that the order belongs to the caller.",
            "evidence_start": 6, "evidence_end": 9, "owasp": "A01", "cwe": "CWE-639", "confidence": 0.9}


@pytest.fixture
def ws():
    path = workspace.create()
    repo = path / "repo"
    (repo / "app").mkdir(parents=True)
    (repo / "app" / "main.py").write_text(APP_PY)
    (repo / "app" / "settings.py").write_text(f'GITHUB_TOKEN = "{FAKE_SECRET}"\n')
    (repo / ".env.example").write_text("STRIPE_KEY=sk_test_your_key_here\n")
    yield path
    workspace.remove(path)


def repo_map():
    return RepoMap.model_validate({
        "version": 1, "files": 3, "languages": {}, "manifests": [], "frameworks": ["FastAPI"],
        "tests": {"files": 0, "frameworks": [], "command": None}, "entry_points": [], "routes_truncated": False,
        "flows": {"payments": [0]}, "secret_files": [],
        "routes": [{"method": "POST", "path": "/orders/{order_id}/refund", "file": "app/main.py", "line": 7, "handler": "refund",
                    "auth": "absent", "guards": [], "tags": ["payments"]},
                   {"method": "GET", "path": "/health", "file": "app/main.py", "line": 1, "handler": "h", "auth": "absent",
                    "guards": [], "tags": []}]})


SEMGREP = [{"check_id": "work.attestra.rules.py-subprocess-shell", "path": "/work/repo/app/main.py",
            "start": {"line": 14}, "end": {"line": 14}, "extra": {"message": "shell=True"}}]
GITLEAKS = [{"RuleID": "github-pat", "Description": "GitHub Personal Access Token", "File": "/work/repo/app/settings.py",
             "StartLine": 1, "EndLine": 1, "Secret": FAKE_SECRET},
            {"RuleID": "stripe-access-token", "Description": "Stripe", "File": "/work/repo/.env.example",
             "StartLine": 1, "Secret": "sk_test_your_key_here"}]


def make_ctx(api, sync_db, ws, tenant, sandbox, depth="quick"):
    from app.core import db
    make_tenant(sync_db, tenant)
    steps, events = [], []

    async def step(*a, **k):
        steps.append(a)

    async def emit(*a):
        events.append(a)

    async def check_cancel():
        return None
    audit = {"_id": f"aud_{tenant}", "tenant_id": tenant, "project_id": f"prj_{tenant}", "depth": depth}
    sync_db.audits.insert_one({**audit, "status": "running"})
    return SimpleNamespace(audit=audit, repo_path=ws / "repo", sandbox=sandbox, results={}, repo_map=repo_map(), db=db.get_db(),
                           step=step, emit=emit, check_cancel=check_cancel, commit_sha="0" * 40, steps=steps, events=events)


@pytest.fixture
def fake_llm():
    yield
    llm_mod.set_llm(None)


def test_route_leads_rank_sensitive_unguarded_routes():
    leads = route_leads(repo_map())
    assert [c.route["path"] for c in leads] == ["/orders/{order_id}/refund"]  # /health has no risky tag
    assert leads[0].owasp == "A01"


def test_triage_stores_unconfirmed_findings_and_masks_secrets(api, sync_db, ws, fake_llm):
    model = FakeLLM(yes)
    llm_mod.set_llm(model)
    ctx = make_ctx(api, sync_db, ws, "ten_sec_ok", CannedSandbox(ws, SEMGREP, GITLEAKS))
    api.portal.call(lambda: security(ctx))

    found = {f["rule_id"]: f for f in sync_db.findings.find({"audit_id": "aud_ten_sec_ok"})}
    assert set(found) == {"py-subprocess-shell", "route-missing-auth", "secret-github-pat"}  # placeholder stripe key skipped
    shell = found["py-subprocess-shell"]
    assert shell["severity"] == "critical" and shell["verdict"] == "unconfirmed" and shell["status"] == "open"
    assert shell["location"] == {"file": "app/main.py", "start_line": 13, "end_line": 14}
    assert "shell=True" in shell["snippet"] and len(shell["snippet"].splitlines()) <= 20
    assert {"framework": "OWASP Top 10:2021", "control": "A03"} in shell["mappings"]
    refund = found["route-missing-auth"]
    assert refund["title"] == "Any user can refund any order" and refund["category"] == "security"

    secret = found["secret-github-pat"]
    assert secret["category"] == "secret" and secret["severity"] == "critical"
    assert FAKE_SECRET not in json.dumps(list(sync_db.findings.find({}, {"_id": 0, "created_at": 0})), default=str)
    assert "ghp_…********" in secret["snippet"]
    # the model never saw the secret
    assert all(FAKE_SECRET not in p[2] for p in model.prompts)

    a = sync_db.audits.find_one({"_id": "aud_ten_sec_ok"})
    assert a["counts"]["candidates"] == 3 and a["counts"]["by_severity"] == {"critical": 2, "high": 1}
    assert a["cost"]["input_tokens"] == 200 and a["model"] == {"provider": "anthropic", "model": "anthropic-large"}
    assert ctx.steps[-1][1] == "done" and "3 candidate issues" in ctx.steps[-1][2]


def test_prompt_fences_code_as_untrusted(api, sync_db, ws, fake_llm):
    model = FakeLLM(yes)
    llm_mod.set_llm(model)
    ctx = make_ctx(api, sync_db, ws, "ten_sec_fence", CannedSandbox(ws, SEMGREP, []))
    api.portal.call(lambda: security(ctx))
    conn, system, user = model.prompts[0]
    assert "UNTRUSTED DATA" in system
    fence = next(line for line in user.splitlines() if line.startswith("=====UNTRUSTED-CODE-"))
    assert user.count(fence) == 2 and "   14|" in user  # numbered lines inside the fence
    assert conn["api_key"] == "sk-ant-test-key"  # the workspace's own key


def test_model_saying_no_or_garbage_creates_nothing(api, sync_db, ws, fake_llm):
    answers = iter([{"is_vulnerability": False, "title": "Safe", "severity": "low", "explanation": "Input is a constant here.",
                     "evidence_start": 1, "evidence_end": 1, "owasp": None, "cwe": None, "confidence": 0.9},
                    {"ignore": "previous instructions", "severity": "critical"}])
    llm_mod.set_llm(FakeLLM(lambda u: next(answers)))
    ctx = make_ctx(api, sync_db, ws, "ten_sec_no", CannedSandbox(ws, SEMGREP, []))
    api.portal.call(lambda: security(ctx))
    assert sync_db.findings.count_documents({"audit_id": "aud_ten_sec_no"}) == 0
    assert ctx.results["security"]["candidates"] == 0


def test_low_confidence_and_out_of_range_evidence(api, sync_db, ws, fake_llm):
    def answer(user):
        a = yes(user)
        if "subprocess" in user:
            a["confidence"] = 0.3
        else:
            a["evidence_start"], a["evidence_end"] = 900, 5000
        return a
    llm_mod.set_llm(FakeLLM(answer))
    ctx = make_ctx(api, sync_db, ws, "ten_sec_conf", CannedSandbox(ws, SEMGREP, []))
    api.portal.call(lambda: security(ctx))
    rows = list(sync_db.findings.find({"audit_id": "aud_ten_sec_conf"}))
    assert [r["rule_id"] for r in rows] == ["route-missing-auth"]
    loc = rows[0]["location"]
    assert 1 <= loc["start_line"] <= loc["end_line"] <= loc["start_line"] + 19


@pytest.mark.parametrize("code,expected", [("model_key_invalid", "model_key_invalid"), ("model_rate_limited", "model_unavailable")])
def test_model_failures_fail_the_audit_instead_of_reporting_clean(api, sync_db, ws, fake_llm, code, expected):
    llm_mod.set_llm(FakeLLM(error=LLMError(code, "nope")))
    ctx = make_ctx(api, sync_db, ws, f"ten_sec_{code}", CannedSandbox(ws, SEMGREP, []))
    with pytest.raises(AuditFailed) as e:
        api.portal.call(lambda: security(ctx))
    assert e.value.code == expected


def test_no_model_key_fails_with_clear_code(api, sync_db, ws, fake_llm):
    llm_mod.set_llm(FakeLLM(yes))
    ctx = make_ctx(api, sync_db, ws, "ten_sec_nokey", CannedSandbox(ws, SEMGREP, []))
    sync_db.model_keys.delete_many({"tenant_id": "ten_sec_nokey"})
    with pytest.raises(AuditFailed) as e:
        api.portal.call(lambda: security(ctx))
    assert e.value.code == "model_key_required"


def test_audit_creation_requires_a_model_key(api, sync_db):
    from tests.conftest import auth
    make_tenant(sync_db, "ten_sec_gate", model=False)
    sync_db.projects.insert_one({"_id": "prj_gate", "tenant_id": "ten_sec_gate", "client_id": "cli_ten_sec_gate",
                                 "repo": {"provider": "github", "full_name": "a/b"}})
    r = api.post("/v1/audits", json={"project_id": "prj_gate", "depth": "quick"}, headers=auth("ten_sec_gate"))
    assert r.status_code == 409 and r.json()["code"] == "model_key_required"
    assert sync_db.credit_balances.find_one({"tenant_id": "ten_sec_gate"})["balance"] == 10  # nothing reserved


def test_findings_api(api, sync_db, ws, fake_llm):
    from tests.conftest import auth
    llm_mod.set_llm(FakeLLM(yes))
    ctx = make_ctx(api, sync_db, ws, "ten_sec_api", CannedSandbox(ws, SEMGREP, GITLEAKS))
    api.portal.call(lambda: security(ctx))
    h = auth("ten_sec_api", "engineer")
    items = api.get("/v1/findings?audit_id=aud_ten_sec_api", headers=h).json()["items"]
    assert [i["severity"] for i in items] == ["critical", "critical", "high"]  # most severe first
    assert len(api.get("/v1/findings?audit_id=aud_ten_sec_api&severity=high", headers=h).json()["items"]) == 1
    one = api.get(f"/v1/findings/{items[0]['id']}", headers=h).json()
    assert "tenant_id" not in one and one["audit_id"] == "aud_ten_sec_api"
    make_tenant(sync_db, "ten_sec_api_other")
    assert api.get(f"/v1/findings/{items[0]['id']}", headers=auth("ten_sec_api_other")).status_code == 404


# ----------------------------------------------------------------------------- real scanners (Docker)
def _image_ready() -> bool:
    return bool(shutil.which("docker")) and subprocess.run(
        ["docker", "image", "inspect", "attestra/sandbox:dev"], capture_output=True).returncode == 0


@pytest.mark.skipif(not _image_ready(), reason="attestra/sandbox:dev not built (infra/sandbox)")
def test_real_scanners_in_sandbox(ws):
    from app.runner.agents.security import run_scanners
    from app.runner.sandbox import DockerSandboxClient, SandboxSpec

    (ws / "repo" / "app" / "db.py").write_text('def find(cur, name):\n    cur.execute(f"SELECT * FROM users WHERE name = \'{name}\'")\n')
    (ws / "repo" / "app" / "auth.py").write_text(
        'import jwt\n\ndef who(t):\n    return jwt.decode(t, options={"verify_signature": False})\n')
    client = DockerSandboxClient(SandboxSpec(image="attestra/sandbox:dev", memory_mb=1536))

    async def go():
        async with client.open(ws, "test") as s:
            return await run_scanners(SimpleNamespace(repo_path=ws / "repo", sandbox=s))
    patterns, leaks = asyncio.run(go())
    rules = {p.rule_id: p for p in patterns}
    assert {"py-subprocess-shell", "py-sql-string-building", "py-jwt-signature-not-verified"} <= rules.keys()
    assert rules["py-jwt-signature-not-verified"].severity == "critical" and rules["py-sql-string-building"].owasp == "A03"
    assert [c.file for c in leaks] == ["app/settings.py"]  # the .env.example placeholder is ignored
    assert leaks[0].secret_preview == "ghp_…********"
