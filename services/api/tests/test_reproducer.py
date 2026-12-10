"""Reproducer: strict verdicts, rejected tests, dependency handling, stage outcomes. Real Docker run: see bottom."""
import contextlib
import shutil
import subprocess

import pytest

from app.domain.models import utcnow
from app.modules.models import llm as llm_mod
from app.runner.agents.reproducer import ProofDraft, check_draft, classify, reproducer, requirements
from app.runner.sandbox import ExecResult
from tests.test_security_agent import APP_PY, FakeLLM, make_ctx

GOOD_TEST = '''from fastapi.testclient import TestClient
from app.main import app


def test_other_user_cannot_refund():
    r = TestClient(app).post("/orders/1/refund?user_id=99")
    assert r.status_code in (401, 403, 404)
'''


def draft(code=GOOD_TEST):
    return {"test_file_name": "test_refund_ownership.py", "code": code, "explanation": "Another user can refund your order."}


# ----------------------------------------------------------------------------- pure
@pytest.mark.parametrize("code,out,expected", [
    (0, "1 passed", "pass"),
    (1, "FAILED test_x.py::test_a - assert 200 in (401, 403, 404)", "fail"),
    (1, "FAILED test_x.py::test_a - AssertionError: refund allowed", "fail"),
    (1, "FAILED repo/t.py::test_a - assert...", "fail"),
    (1, "FAILED t.py::test_a - assertion_helper_crashed()", "error"),
    (1, "FAILED test_x.py::test_a - ModuleNotFoundError: No module named 'stripe'", "error"),
    (1, "FAILED test_x.py::test_a - assert 1\nERROR test_x.py::test_b - fixture 'db' not found", "error"),
    (2, "ERROR test_x.py - ImportError", "error"),
    (5, "no tests ran", "error"),
    (1, "", "error"),
])
def test_classify_is_strict(code, out, expected):
    assert classify(code, out) == expected


def test_timeout_is_never_proof():
    assert classify(1, "FAILED t.py::t - assert 0", timed_out=True) == "error"


@pytest.mark.parametrize("code", [
    "def test_a():\n    assert False\n",
    "import pytest\ndef test_a():\n    pytest.fail('x')\n",
    "def test_a():\n    raise AssertionError\n",
    "import subprocess\ndef test_a():\n    subprocess.run(['curl', 'x'])\n    assert 1\n",
    "def helper():\n    assert 1\n",
    "def test_a(:\n    assert 1\n",
])
def test_trivial_or_unsafe_tests_are_rejected(code):
    assert check_draft(ProofDraft.model_validate(draft(code))) is not None


def test_good_test_is_accepted():
    assert check_draft(ProofDraft.model_validate(draft())) is None


def test_requirements_drop_pip_options_and_urls(tmp_path):
    (tmp_path / "requirements.txt").write_text(
        "fastapi==0.115.0  # web\n-e .\n--index-url https://evil.example/simple\nfoo @ https://x/y.whl\n\nstripe\n")
    assert requirements(tmp_path)[:2] == ["fastapi==0.115.0", "stripe"]
    assert "pytest>=8" in requirements(tmp_path)


def test_requirements_from_pyproject(tmp_path):
    (tmp_path / "pyproject.toml").write_text('[project]\nname="x"\ndependencies=["flask>=3", "pkg @ git+https://x/y"]\n')
    assert requirements(tmp_path)[0] == "flask>=3" and len(requirements(tmp_path)) == 3


# ----------------------------------------------------------------------------- stage
class ScriptedSandbox:
    """pip always succeeds; pytest answers from a script keyed by attempt number."""

    def __init__(self, pytest_results, pip_ok=True):
        self.pytest_results, self.pip_ok, self.cmds, self.seen_tests = list(pytest_results), pip_ok, [], []

    async def exec(self, cmd, timeout_s=120):
        self.cmds.append(cmd)
        if "pip" in cmd:
            return ExecResult(0 if self.pip_ok else 1, "", "ERROR: No matching distribution found for privatepkg", 0.1)
        self.seen_tests.append(cmd[-1])
        code, out = self.pytest_results.pop(0)
        return ExecResult(code, out, "", 0.1)


class NetSandboxes:
    def __init__(self, inner):
        self.inner, self.network = inner, []

    def __call__(self, network=False):
        self.network.append(network)

        @contextlib.asynccontextmanager
        async def cm():
            yield self.inner
        return cm()


@pytest.fixture
def ws(tmp_path):
    repo = tmp_path / "repo"
    (repo / "app").mkdir(parents=True)
    (repo / "app" / "__init__.py").write_text("")
    (repo / "app" / "main.py").write_text(APP_PY)
    (repo / "requirements.txt").write_text("fastapi\n")
    yield tmp_path
    llm_mod.set_llm(None)


def seed_findings(sync_db, tenant, n=2):
    for i in range(n):
        sync_db.findings.insert_one({
            "_id": f"fnd_{tenant}_{i}", "tenant_id": tenant, "audit_id": f"aud_{tenant}", "project_id": f"prj_{tenant}",
            "title": f"Finding {i}", "summary": "Any user can refund any order.", "category": "security",
            "severity": "high", "verdict": "unconfirmed", "status": "open", "rule_id": "route-missing-auth",
            "location": {"file": "app/main.py", "start_line": 6, "end_line": 9}, "repro": None, "created_at": utcnow()})
    sync_db.findings.insert_one({  # secrets are never sent to the Reproducer
        "_id": f"fnd_{tenant}_secret", "tenant_id": tenant, "audit_id": f"aud_{tenant}", "category": "secret",
        "severity": "critical", "verdict": "unconfirmed", "title": "Secret", "location": {"file": "x", "start_line": 1, "end_line": 1}})


def ctx_for(api, sync_db, ws, tenant, sandbox):
    ctx = make_ctx(api, sync_db, ws, tenant, sandbox)
    ctx.open_sandbox = NetSandboxes(sandbox)
    return ctx


def test_failing_assertion_confirms_finding(api, sync_db, ws):
    llm_mod.set_llm(FakeLLM(draft()))
    sbx = ScriptedSandbox([(1, "FAILED test_attestra.py::test_other_user_cannot_refund - assert 200 in (401, 403, 404)"),
                           (0, "1 passed")])
    seed_findings(sync_db, "ten_rp_ok")
    ctx = ctx_for(api, sync_db, ws, "ten_rp_ok", sbx)
    api.portal.call(lambda: reproducer(ctx))

    f0 = sync_db.findings.find_one({"_id": "fnd_ten_rp_ok_0"})
    assert f0["verdict"] == "confirmed" and f0["repro"]["before"] == "fail"
    assert "TestClient" in f0["repro"]["test_code"] and "assert 200" in f0["repro"]["output"]
    assert sync_db.findings.find_one({"_id": "fnd_ten_rp_ok_1"})["verdict"] == "unconfirmed"  # its test passed
    assert sync_db.findings.find_one({"_id": "fnd_ten_rp_ok_secret"})["verdict"] == "unconfirmed"
    assert sync_db.audits.find_one({"_id": "aud_ten_rp_ok"})["counts"]["confirmed"] == 1
    assert ctx.open_sandbox.network == [True]  # only the install step gets network
    assert all("pip" not in c for c in sbx.cmds[1:])
    assert ctx.steps[-1][1:] == ("done", "1 of 2 proven by a failing test")
    assert not list((ws / "repo").glob("test_attestra_*.py"))  # test files are removed after running


def test_error_gets_one_retry_then_stays_unconfirmed(api, sync_db, ws):
    model = FakeLLM(draft())
    llm_mod.set_llm(model)
    sbx = ScriptedSandbox([(2, "ERROR test_attestra.py - ModuleNotFoundError: No module named 'db'"),
                           (1, "FAILED test_attestra.py::t - NameError: name 'db' is not defined")])
    seed_findings(sync_db, "ten_rp_err", n=1)
    ctx = ctx_for(api, sync_db, ws, "ten_rp_err", sbx)
    api.portal.call(lambda: reproducer(ctx))
    assert len(model.prompts) == 2 and "No module named 'db'" in model.prompts[1][2]
    assert sync_db.findings.find_one({"_id": "fnd_ten_rp_err_0"})["verdict"] == "unconfirmed"
    assert ctx.results["reproducer"] == {"attempted": 1, "confirmed": 0, "not_reproduced": 0, "errors": 1}


def test_trivial_test_never_runs(api, sync_db, ws):
    llm_mod.set_llm(FakeLLM(draft("def test_a():\n    assert False\n")))
    sbx = ScriptedSandbox([])
    seed_findings(sync_db, "ten_rp_triv", n=1)
    ctx = ctx_for(api, sync_db, ws, "ten_rp_triv", sbx)
    api.portal.call(lambda: reproducer(ctx))
    assert sbx.seen_tests == []
    assert sync_db.findings.find_one({"_id": "fnd_ten_rp_triv_0"})["verdict"] == "unconfirmed"


def test_install_failure_skips_with_reason(api, sync_db, ws):
    llm_mod.set_llm(FakeLLM(draft()))
    seed_findings(sync_db, "ten_rp_pip", n=1)
    ctx = ctx_for(api, sync_db, ws, "ten_rp_pip", ScriptedSandbox([], pip_ok=False))
    api.portal.call(lambda: reproducer(ctx))
    assert ctx.steps[-1][1] == "skipped" and "No matching distribution" in ctx.steps[-1][2]


def test_non_python_project_is_skipped(api, sync_db, ws):
    shutil.rmtree(ws / "repo")
    (ws / "repo").mkdir()
    (ws / "repo" / "index.js").write_text("module.exports = 1\n")
    seed_findings(sync_db, "ten_rp_js", n=1)
    ctx = ctx_for(api, sync_db, ws, "ten_rp_js", ScriptedSandbox([]))
    api.portal.call(lambda: reproducer(ctx))
    assert ctx.steps[-1][1] == "skipped" and "Python projects" in ctx.steps[-1][2]


# ----------------------------------------------------------------------------- real Docker (needs network for pip)
def _docker_ready():
    if not shutil.which("docker"):
        return False
    r = subprocess.run(["docker", "image", "inspect", "attestra/sandbox:dev"], capture_output=True)
    return r.returncode == 0


@pytest.mark.skipif(not _docker_ready(), reason="docker or sandbox image missing")
def test_real_sandbox_proves_sample_app(api, sync_db, tmp_path):
    from app.runner import workspace
    from app.runner.sandbox import DockerSandboxClient
    path = workspace.create()
    try:
        api.portal.call(lambda: workspace.copy_fixture(path))
        seed_findings(sync_db, "ten_rp_real", n=1)
        llm_mod.set_llm(FakeLLM(draft(GOOD_TEST)))
        client = DockerSandboxClient()

        async def run():
            async with client.open(path, "test-repro") as sbx:
                ctx = make_ctx(api, sync_db, path, "ten_rp_real", sbx)
                ctx.open_sandbox = lambda network=False: client.open(path, "test-repro-net", network=network)
                await reproducer(ctx)
                return ctx
        ctx = api.portal.call(run)
        if ctx.steps[-1][1] == "skipped":
            pytest.skip(f"no network for pip: {ctx.steps[-1][2]}")
        f = sync_db.findings.find_one({"_id": "fnd_ten_rp_real_0"})
        assert f["verdict"] == "confirmed", ctx.events
    finally:
        llm_mod.set_llm(None)
        workspace.remove(path)
