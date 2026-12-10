"""Reporter (agent 08): the client-facing summary of the audit.

The numbers and the risk level are computed here, never by the model. The model only turns them into a few plain
sentences for a non-technical client, and sees finding titles and verdicts, never code. If the model fails, a
written fallback is used: the report never blocks the audit.
"""
from __future__ import annotations

import json

from pydantic import BaseModel, Field, ValidationError

from app.domain.models import utcnow
from app.modules.models.llm import LLMError, Usage, get_llm
from app.modules.models.resolve import default_model

PROMPT_VERSION = "reporter/1"
SEV_RANK = {"critical": 4, "high": 3, "medium": 2, "low": 1, "info": 0}


class Narrative(BaseModel):
    summary: str = Field(min_length=40, max_length=1500)
    next_steps: list[str] = Field(min_length=1, max_length=5)


SYSTEM = """You write the summary of a security audit for the CLIENT of a software agency: a business owner, not an
engineer. Use only the facts given. Do not invent issues, numbers or fixes. Do not use jargon (no CWE, OWASP, CVE).

- summary: 3 to 5 sentences. Say what was checked, what was proven, how serious it is, and what was fixed.
  Only "proven" issues are certain; mention unproven ones as "worth a closer look", never as confirmed.
- next_steps: 1 to 5 short, concrete actions in priority order.

Reply with one JSON object only: {"summary": str, "next_steps": [str, ...]}"""


def risk_level(findings: list[dict]) -> str:
    proven = [f for f in findings if f["verdict"] in ("confirmed", "verified")]
    open_proven = [f for f in proven if f["verdict"] == "confirmed"]  # proven and not yet fixed
    worst = max((SEV_RANK.get(f["severity"], 0) for f in open_proven), default=-1)
    if worst >= 4:
        return "critical"
    if worst == 3:
        return "high"
    if worst >= 1 or any(SEV_RANK.get(f["severity"], 0) >= 3 for f in proven):
        return "elevated"  # issues remain, or serious ones were fixed but the fix is not merged yet
    return "low"


def facts(audit: dict, project: dict, findings: list[dict]) -> dict:
    def row(f):
        return {"title": f["title"], "severity": f["severity"], "status": {
            "verified": "proven and a fix is ready (tested)", "confirmed": "proven by a failing test, no fix yet",
            "unconfirmed": "flagged, not proven"}.get(f["verdict"], f["verdict"]), "category": f.get("category")}
    ordered = sorted(findings, key=lambda f: (-SEV_RANK.get(f["severity"], 0), f["verdict"] != "verified"))
    return {"repository": (project or {}).get("repo", {}).get("full_name"), "depth": audit.get("depth"),
            "proven": sum(f["verdict"] in ("confirmed", "verified") for f in findings),
            "fixes_ready": sum(f["verdict"] == "verified" for f in findings),
            "unproven": sum(f["verdict"] == "unconfirmed" for f in findings),
            "secrets_found": sum(f.get("category") == "secret" for f in findings),
            "issues": [row(f) for f in ordered[:15]]}


def fallback(fx: dict) -> Narrative:
    if not fx["issues"]:
        return Narrative(summary=f"We checked {fx['repository'] or 'the repository'} and found no security problems "
                                 "that we could flag. This covers the checks in this audit, not every possible risk.",
                         next_steps=["Run a full-depth audit before the next major release."])
    parts = [f"We checked {fx['repository'] or 'the repository'}."]
    if fx["proven"]:
        parts.append(f"{fx['proven']} issue{'s were' if fx['proven'] != 1 else ' was'} proven with a test that fails "
                     f"on today's code, and {fx['fixes_ready']} of them {'have' if fx['fixes_ready'] != 1 else 'has'} a tested fix ready.")
    if fx["unproven"]:
        parts.append(f"{fx['unproven']} other point{'s are' if fx['unproven'] != 1 else ' is'} worth a closer look but not proven.")
    steps = []
    if fx["fixes_ready"]:
        steps.append("Review and merge the tested fixes.")
    if fx["proven"] > fx["fixes_ready"]:
        steps.append("Fix the proven issues that have no fix yet, starting with the most severe.")
    if fx["secrets_found"]:
        steps.append("Rotate the exposed credentials and move them to a secrets manager.")
    if fx["unproven"]:
        steps.append("Have an engineer look at the unproven points.")
    return Narrative(summary=" ".join(parts), next_steps=steps or ["No action needed."])


async def reporter(ctx) -> None:
    await ctx.step("reporter", "running")
    findings = await ctx.db.findings.find({"tenant_id": ctx.audit["tenant_id"], "audit_id": ctx.audit["_id"]}).to_list(None)
    fx = facts(ctx.audit, getattr(ctx, "project", None), findings)
    usage, source = Usage(), "model"
    narrative: Narrative | None = None
    try:
        conn = await default_model(ctx.db, ctx.audit["tenant_id"])
        raw, u = await get_llm().complete_json(conn, SYSTEM, f"Audit facts:\n{json.dumps(fx)}", max_tokens=700)
        usage.add(u)
        narrative = Narrative.model_validate(raw)
    except (LLMError, ValidationError, Exception):  # noqa: BLE001 - the report must never fail the audit
        narrative = None
    if narrative is None:
        narrative, source = fallback(fx), "template"

    report = {"risk": risk_level(findings), "summary": narrative.summary, "next_steps": narrative.next_steps,
              "proven": fx["proven"], "fixes_ready": fx["fixes_ready"], "unproven": fx["unproven"],
              "source": source, "prompt_version": PROMPT_VERSION, "generated_at": utcnow()}
    await ctx.db.audits.update_one({"_id": ctx.audit["_id"]}, {
        "$set": {"report": report},
        "$inc": {"cost.input_tokens": usage.input_tokens, "cost.output_tokens": usage.output_tokens}})
    ctx.results["reporter"] = {"risk": report["risk"], "source": source}
    summary = f"Risk {report['risk']} · summary written" + (" (template)" if source == "template" else "")
    await ctx.emit("reporter", summary, None)
    await ctx.step("reporter", "done", summary)
