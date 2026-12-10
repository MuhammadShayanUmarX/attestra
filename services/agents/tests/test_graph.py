"""Control-flow tests for the audit graph using fake agents (no sandbox, no models)."""
import time
from types import SimpleNamespace

from langgraph.checkpoint.memory import MemorySaver
from langgraph.types import Command

from attestra_agents.graph import build_graph


def cand(i, sev="high", exposure=2):
    return {"id": f"c{i}", "source": "security", "rule_id": f"r{i}", "title": f"bug {i}",
            "category": "security", "severity": sev, "exposure": exposure,
            "file": f"f{i}.py", "start_line": 1, "end_line": 2, "evidence": ""}


def fake_nodes(candidates, reproducible: set[str], fixable: set[str], calls: list):
    def reproducer(s):
        calls.append(("repro", s["current"]["id"]))
        n = (s.get("current_repro") or {}).get("attempts", 0) + 1
        ok = s["current"]["id"] in reproducible
        return {"current_repro": {"test_path": "t.py", "before": "fail" if ok else "error",
                                  "failure_matches": ok, "attempts": n}}

    def fixer(s):
        calls.append(("fix", s["current"]["id"]))
        n = (s.get("current_fix") or {}).get("attempts", 0) + 1
        return {"current_fix": {"diff": "+x", "attempts": n}}

    def referee(s):
        good = s["current"]["id"] in fixable
        f = dict(s["current_fix"])
        f.update(after="pass" if good else "fail", new_failures=0, changed_lines=6)
        return {"current_fix": f}

    return SimpleNamespace(
        prepare=lambda s: {"sandbox_id": "sbx", "build_ok": True},
        cartographer=lambda s: {"code_map": {}},
        security=lambda s: {"candidates": candidates[:2]},
        reliability=lambda s: {"candidates": candidates[2:]},
        reproducer=reproducer, fixer=fixer, referee=referee,
        reporter=lambda s: {"report": {"n": len(s.get("findings", []))}},
        teardown=lambda s: {},
    )


def initial(signoff=False):
    return {"audit_id": "a1", "tenant_id": "t1", "repo_full_name": "x/y", "ref": "main",
            "depth": "full", "request_signoff": signoff,
            "budget": {"cap_usd_minor": 600, "spent_usd_minor": 0, "max_reproductions": 40,
                       "deadline_epoch": time.time() + 600}}


def test_verdicts_and_retries():
    calls = []
    cs = [cand(1, "critical"), cand(2), cand(3, "medium")]
    g = build_graph(fake_nodes(cs, reproducible={"c1", "c2"}, fixable={"c1"}, calls=calls))
    out = g.invoke(initial())
    verdicts = {f["candidate"]["id"]: f["verdict"] for f in out["findings"]}
    assert verdicts == {"c1": "verified", "c2": "confirmed", "c3": "unconfirmed"}
    assert calls.count(("repro", "c3")) == 3          # repro retries exhausted
    assert calls.count(("fix", "c2")) == 2            # fix retries exhausted
    assert out["report"]["n"] == 3
    # critical first
    assert calls[0] == ("repro", "c1")


def test_budget_exhausted_skips_to_report():
    calls = []
    g = build_graph(fake_nodes([cand(1), cand(2), cand(3)], set(), set(), calls))
    s = initial()
    s["budget"]["spent_usd_minor"] = 590               # > 90% of cap
    out = g.invoke(s)
    assert calls == [] and out["report"]["n"] == 0


def test_human_review_interrupt_and_resume():
    calls = []
    g = build_graph(fake_nodes([cand(1)], {"c1"}, {"c1"}, calls), checkpointer=MemorySaver())
    cfg = {"configurable": {"thread_id": "a1"}}
    g.invoke(initial(signoff=True), cfg)
    snap = g.get_state(cfg)
    assert snap.next == ("human_review",)              # paused, worker can be released
    out = g.invoke(Command(resume={"c1": "approved"}), cfg)
    assert out["review_decisions"] == {"c1": "approved"}
    assert "report" in out
