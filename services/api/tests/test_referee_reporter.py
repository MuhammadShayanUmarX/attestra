"""Referee (real pytest runs on the host, tests only) and Reporter (facts computed, model only narrates)."""
import pytest

from app.domain.models import utcnow
from app.modules.models import llm as llm_mod
from app.modules.models.llm import LLMError
from app.runner.agents.referee import referee
from app.runner.agents.reporter import facts, fallback, reporter, risk_level
from tests.test_fixer import GOOD_FIX, PROOF, HostSandbox, ws  # noqa: F401 - ws is a fixture
from tests.test_security_agent import FakeLLM, make_ctx

UPHOLD = {"test_proves_finding": True, "fix_removes_cause": True, "notes": "The test calls the real refund route.", "confidence": 0.9}


def seed(sync_db, tenant, fix=True, test_code=PROOF):
    sync_db.findings.insert_one({
        "_id": f"fnd_{tenant}_0", "tenant_id": tenant, "audit_id": f"aud_{tenant}", "project_id": f"prj_{tenant}",
        "title": "Any user can refund any order", "summary": "No ownership check.", "category": "security", "severity": "high",
        "verdict": "confirmed", "status": "open", "location": {"file": "app/main.py", "start_line": 8, "end_line": 11},
        "snippet": "order = ORDERS[order_id]",
        "repro": {"test_path": "t.py", "before": "fail", "after": "pass" if fix else None, "test_code": test_code},
        "fix": {"diff": "--- a/app/main.py\n+++ b/app/main.py\n", "reason": "Checks ownership.",
                "edits": GOOD_FIX["edits"]} if fix else None,
        "created_at": utcnow()})


def run(api, sync_db, ws, tenant, answer, **kw):  # noqa: F811
    model = FakeLLM(answer)
    llm_mod.set_llm(model)
    seed(sync_db, tenant, **kw)
    ctx = make_ctx(api, sync_db, ws, tenant, HostSandbox(ws))
    api.portal.call(lambda: referee(ctx))
    return ctx, model, sync_db.findings.find_one({"_id": f"fnd_{tenant}_0"})


# ----------------------------------------------------------------------------- referee
def test_upheld_proof_and_fix_become_verified(api, sync_db, ws):  # noqa: F811
    _, model, f = run(api, sync_db, ws, "ten_rf_ok", UPHOLD)
    assert f["verdict"] == "verified"
    assert f["referee"]["proof"] == "upheld" and f["referee"]["fix"] == "upheld"
    assert f["referee"]["runs"] == {"before": ["fail", "fail"], "after": ["pass", "pass"]}
    assert "UNTRUSTED DATA" in model.prompts[0][1] and "Fix (unified diff)" in model.prompts[0][2]
    a = sync_db.audits.find_one({"_id": "aud_ten_rf_ok"})
    assert a["counts"]["confirmed"] == 1 and a["counts"]["verified_fixes"] == 1
    assert (ws / "repo" / "app" / "main.py").read_text().count("ORDERS[order_id]") == 1  # restored


def test_judge_rejecting_the_test_overturns_the_proof(api, sync_db, ws):  # noqa: F811
    _, _, f = run(api, sync_db, ws, "ten_rf_judge", {**UPHOLD, "test_proves_finding": False,
                                                       "notes": "The test checks the wrong route."})
    assert f["verdict"] == "unconfirmed" and f["fix"] is None and f["repro"]["after"] is None
    assert f["referee"]["proof"] == "overturned" and "wrong route" in f["referee"]["notes"]


def test_test_that_does_not_fail_is_overturned(api, sync_db, ws):  # noqa: F811
    passing = PROOF.replace("in (401, 403, 404)", "== 200")
    _, _, f = run(api, sync_db, ws, "ten_rf_flaky", UPHOLD, fix=False, test_code=passing)
    assert f["verdict"] == "unconfirmed" and "did not fail consistently" in f["referee"]["notes"]


def test_fix_judged_as_special_case_is_dropped_but_proof_stands(api, sync_db, ws):  # noqa: F811
    _, _, f = run(api, sync_db, ws, "ten_rf_fix", {**UPHOLD, "fix_removes_cause": False, "notes": "Only blocks user 99."})
    assert f["verdict"] == "confirmed" and f["fix"] is None and f["referee"]["fix"] == "overturned"


def test_model_failure_never_upholds(api, sync_db, ws):  # noqa: F811
    model = FakeLLM(error=LLMError("model_unavailable", "down"))
    llm_mod.set_llm(model)
    seed(sync_db, "ten_rf_down")
    ctx = make_ctx(api, sync_db, ws, "ten_rf_down", HostSandbox(ws))
    api.portal.call(lambda: referee(ctx))
    f = sync_db.findings.find_one({"_id": "fnd_ten_rf_down_0"})
    assert f["verdict"] == "unconfirmed" and "could not be completed" in f["referee"]["notes"]


# ----------------------------------------------------------------------------- reporter
def F(sev, verdict, cat="security"):
    return {"title": f"{sev} {verdict}", "severity": sev, "verdict": verdict, "category": cat}


@pytest.mark.parametrize("findings,risk", [
    ([], "low"),
    ([F("critical", "unconfirmed")], "low"),
    ([F("critical", "confirmed")], "critical"),
    ([F("high", "confirmed"), F("critical", "verified")], "high"),
    ([F("high", "verified")], "elevated"),
    ([F("low", "confirmed")], "elevated"),
])
def test_risk_comes_from_proven_issues_only(findings, risk):
    assert risk_level(findings) == risk


def test_fallback_states_only_facts():
    fx = facts({"depth": "quick"}, {"repo": {"full_name": "acme/shop"}}, [F("high", "verified"), F("medium", "unconfirmed"),
                                                                          F("critical", "unconfirmed", "secret")])
    n = fallback(fx)
    assert "acme/shop" in n.summary and "1 issue was proven" in n.summary and "2 other points" in n.summary
    assert n.next_steps[0] == "Review and merge the tested fixes." and any("Rotate" in s for s in n.next_steps)


def _reporter(api, sync_db, ws, tenant, answer):  # noqa: F811
    model = FakeLLM(answer)
    llm_mod.set_llm(model)
    seed(sync_db, tenant)
    sync_db.findings.update_one({"_id": f"fnd_{tenant}_0"}, {"$set": {"verdict": "verified"}})
    ctx = make_ctx(api, sync_db, ws, tenant, HostSandbox(ws))
    api.portal.call(lambda: reporter(ctx))
    return model, sync_db.audits.find_one({"_id": f"aud_{tenant}"})["report"]


def test_reporter_uses_model_narrative_without_code(api, sync_db, ws):  # noqa: F811
    model, rep = _reporter(api, sync_db, ws, "ten_rp_model", {
        "summary": "We checked the payments app and proved one serious problem: any customer could refund other people's orders. "
                   "A tested fix is ready.", "next_steps": ["Merge the refund fix."]})
    assert rep["source"] == "model" and rep["risk"] == "elevated" and rep["proven"] == 1 and rep["fixes_ready"] == 1
    assert "ORDERS" not in model.prompts[0][2] and "diff" not in model.prompts[0][2]  # facts only, never code


def test_reporter_falls_back_when_model_fails(api, sync_db, ws):  # noqa: F811
    _, rep = _reporter(api, sync_db, ws, "ten_rp_fb", {"summary": "too short"})
    assert rep["source"] == "template" and "proven" in rep["summary"]
