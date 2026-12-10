"""LangGraph audit state — see docs/architecture/04-agent-graph.md."""
from __future__ import annotations

import operator
from dataclasses import dataclass
from typing import Annotated, Literal, TypedDict

Severity = Literal["critical", "high", "medium", "low", "info"]
Verdict = Literal["unconfirmed", "confirmed", "verified", "rejected"]

SEVERITY_RANK: dict[str, int] = {"critical": 4, "high": 3, "medium": 2, "low": 1, "info": 0}


class Budget(TypedDict):
    cap_usd_minor: int
    spent_usd_minor: int
    max_reproductions: int
    deadline_epoch: float


class Candidate(TypedDict):
    id: str
    source: Literal["security", "reliability"]
    rule_id: str
    title: str
    category: str
    severity: Severity
    exposure: int                 # 0..3: internal .. internet-facing
    file: str
    start_line: int
    end_line: int
    evidence: str                 # tool output / model rationale (untrusted text)


class ReproResult(TypedDict, total=False):
    test_path: str
    before: Literal["fail", "pass", "error"]
    failure_matches: bool         # failed for the right reason, not an import error
    attempts: int


class FixResult(TypedDict, total=False):
    diff: str
    after: Literal["fail", "pass", "error"]
    suite_passed: int
    suite_total: int
    new_failures: int
    changed_lines: int
    attempts: int
    referee_reason: str


class FindingDraft(TypedDict, total=False):
    candidate: Candidate
    verdict: Verdict
    repro: ReproResult
    fix: FixResult


class AuditState(TypedDict, total=False):
    # inputs
    audit_id: str
    tenant_id: str
    repo_full_name: str
    ref: str
    depth: Literal["quick", "full"]
    request_signoff: bool
    budget: Budget
    # produced
    sandbox_id: str
    commit_sha: str
    build_ok: bool
    code_map: dict
    # fan-out branches append in parallel -> reducer concatenates
    candidates: Annotated[list[Candidate], operator.add]
    queue: list[Candidate]               # ranked work list for reproduction loop
    current: Candidate | None
    current_repro: ReproResult | None
    current_fix: FixResult | None
    findings: Annotated[list[FindingDraft], operator.add]
    review_decisions: dict[str, str]     # finding id -> approved/rejected (after interrupt)
    report: dict
    errors: Annotated[list[str], operator.add]


@dataclass(frozen=True)
class Limits:
    """Plan limits per depth (04-agent-graph.md, 'Budgets and limits')."""
    wall_clock_s: int
    cap_usd_minor: int
    max_reproductions: int
    repro_retries: int = 3
    fix_retries: int = 2
    max_changed_lines: int = 80


LIMITS = {
    "quick": Limits(wall_clock_s=600, cap_usd_minor=150, max_reproductions=10),
    "full": Limits(wall_clock_s=1800, cap_usd_minor=600, max_reproductions=40),
}


def rank(candidates: list[Candidate]) -> list[Candidate]:
    """Dedupe by (rule, file, line) and order by severity x exposure."""
    seen: set[tuple[str, str, int]] = set()
    out: list[Candidate] = []
    for c in candidates:
        key = (c["rule_id"], c["file"], c["start_line"])
        if key in seen:
            continue
        seen.add(key)
        out.append(c)
    return sorted(out, key=lambda c: (SEVERITY_RANK[c["severity"]], c["exposure"]), reverse=True)


def is_verified(repro: ReproResult, fix: FixResult, limits: Limits) -> bool:
    """The core promise (04-agent-graph.md, 'Verification rule'), deterministic part."""
    return (
        repro.get("before") == "fail"
        and repro.get("failure_matches", False)
        and fix.get("after") == "pass"
        and fix.get("new_failures", 1) == 0
        and fix.get("changed_lines", limits.max_changed_lines + 1) <= limits.max_changed_lines
    )
