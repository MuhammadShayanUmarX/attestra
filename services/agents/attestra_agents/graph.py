"""Audit graph wiring — see docs/architecture/04-agent-graph.md.

Agent implementations are injected through `Nodes`, so the control flow (loops,
retries, budgets, verification, human interrupt) is defined and tested here,
independently of tools, sandboxes and models.
"""
from __future__ import annotations

import time
from collections.abc import Callable
from typing import Protocol

from langgraph.graph import END, START, StateGraph
from langgraph.types import interrupt

from .state import LIMITS, AuditState, FindingDraft, is_verified, rank

NodeFn = Callable[[AuditState], dict]


class Nodes(Protocol):
    prepare: NodeFn        # create sandbox, clone, install deps
    cartographer: NodeFn   # -> code_map
    security: NodeFn       # -> candidates (category security/secret/dependency)
    reliability: NodeFn    # -> candidates (reliability)
    reproducer: NodeFn     # current -> current_repro (increments attempts)
    fixer: NodeFn          # current + repro -> current_fix (increments attempts)
    referee: NodeFn        # runs repro + suite on fix -> updates current_fix
    reporter: NodeFn       # findings -> report
    teardown: NodeFn       # destroy sandbox, purge code


# ----------------------------------------------------------------- built-in control nodes
def merge(state: AuditState) -> dict:
    limits = LIMITS[state["depth"]]
    return {"queue": rank(state.get("candidates", []))[: limits.max_reproductions]}


def next_candidate(state: AuditState) -> dict:
    queue = list(state.get("queue", []))
    current = queue.pop(0) if queue else None
    return {"queue": queue, "current": current, "current_repro": None, "current_fix": None}


def record(state: AuditState) -> dict:
    """Turn the current candidate's results into a finding with a deterministic verdict."""
    limits = LIMITS[state["depth"]]
    repro = state.get("current_repro") or {}
    fix = state.get("current_fix") or {}
    confirmed = repro.get("before") == "fail" and repro.get("failure_matches", False)
    if not confirmed:
        verdict = "unconfirmed"
    elif fix and is_verified(repro, fix, limits):
        verdict = "verified"
    else:
        verdict = "confirmed"
    draft: FindingDraft = {"candidate": state["current"], "verdict": verdict, "repro": repro}
    if fix:
        draft["fix"] = fix
    return {"findings": [draft]}


def human_review(state: AuditState) -> dict:
    """Pause until a reviewer submits decisions; the API resumes the graph (05-key-flows)."""
    pending = [f["candidate"]["id"] for f in state.get("findings", []) if f["verdict"] != "unconfirmed"]
    decisions = interrupt({"audit_id": state["audit_id"], "pending_findings": pending})
    return {"review_decisions": decisions}


# ----------------------------------------------------------------- routing
def budget_exhausted(state: AuditState) -> bool:
    b = state.get("budget")
    if not b:
        return False
    return (
        b["spent_usd_minor"] >= 0.9 * b["cap_usd_minor"]
        or time.time() >= b["deadline_epoch"]
    )


def route_next(state: AuditState) -> str:
    if state.get("current") is None or budget_exhausted(state):
        return "signoff_gate"
    return "reproducer"


def route_repro(state: AuditState) -> str:
    r = state.get("current_repro") or {}
    if r.get("before") == "fail" and r.get("failure_matches"):
        return "fixer"
    if r.get("attempts", 0) < LIMITS[state["depth"]].repro_retries and not budget_exhausted(state):
        return "reproducer"
    return "record"


def route_referee(state: AuditState) -> str:
    limits = LIMITS[state["depth"]]
    fix = state.get("current_fix") or {}
    if is_verified(state.get("current_repro") or {}, fix, limits):
        return "record"
    if fix.get("attempts", 0) < limits.fix_retries and not budget_exhausted(state):
        return "fixer"
    return "record"


def route_signoff(state: AuditState) -> str:
    has_confirmed = any(f["verdict"] != "unconfirmed" for f in state.get("findings", []))
    return "human_review" if state.get("request_signoff") and has_confirmed else "reporter"


# ----------------------------------------------------------------- builder
def build_graph(nodes: Nodes, checkpointer=None):
    g = StateGraph(AuditState)
    for name in ("prepare", "cartographer", "security", "reliability", "reproducer",
                 "fixer", "referee", "reporter", "teardown"):
        g.add_node(name, getattr(nodes, name))
    g.add_node("merge", merge)
    g.add_node("next_candidate", next_candidate)
    g.add_node("record", record)
    g.add_node("signoff_gate", lambda s: {})
    g.add_node("human_review", human_review)

    g.add_edge(START, "prepare")
    g.add_edge("prepare", "cartographer")
    g.add_edge("cartographer", "security")          # fan-out (parallel)
    g.add_edge("cartographer", "reliability")
    g.add_edge(["security", "reliability"], "merge")  # join
    g.add_edge("merge", "next_candidate")
    g.add_conditional_edges("next_candidate", route_next, ["reproducer", "signoff_gate"])
    g.add_conditional_edges("reproducer", route_repro, ["fixer", "reproducer", "record"])
    g.add_edge("fixer", "referee")
    g.add_conditional_edges("referee", route_referee, ["record", "fixer"])
    g.add_edge("record", "next_candidate")
    g.add_conditional_edges("signoff_gate", route_signoff, ["human_review", "reporter"])
    g.add_edge("human_review", "reporter")
    g.add_edge("reporter", "teardown")
    g.add_edge("teardown", END)
    return g.compile(checkpointer=checkpointer)
