from typing import Literal

from fastapi import APIRouter, Query
from pydantic import BaseModel, ConfigDict, Field
from pymongo import DESCENDING
from pymongo.errors import DuplicateKeyError

from app.core.auth import AnyMember, Signer
from app.core.db import TenantRepo, client, get_db, new_id, public
from app.core.errors import AppError, not_found
from app.domain.models import FindingStatus, ReviewChecklist, Severity, utcnow

router = APIRouter(prefix="/findings", tags=["findings"])
RANK = {"critical": 0, "high": 1, "medium": 2, "low": 3, "info": 4}


def repo(tenant_id: str) -> TenantRepo:
    return TenantRepo(get_db(), "findings", tenant_id)


@router.get("")
async def list_findings(p: AnyMember, audit_id: str | None = None, project_id: str | None = None,
                        severity: str | None = Query(None, description="comma-separated"),
                        status: FindingStatus | None = None,
                        review_state: Literal["pending", "signed", "rejected"] | None = None,
                        cursor: str | None = None, limit: int = Query(50, ge=1, le=200)):
    flt: dict = {}
    if audit_id:
        flt["audit_id"] = audit_id
    if project_id:
        flt["project_id"] = project_id
    if severity:
        sev = [Severity(s.strip()).value for s in severity.split(",") if s.strip()]
        flt["severity"] = {"$in": sev}
    if status:
        flt["status"] = status.value
    if review_state:
        flt["review_state"] = review_state
    docs = await repo(p.tenant_id).find(flt, sort=[("_id", DESCENDING)], limit=limit + 1, after=cursor)
    page = docs[:limit]
    items = sorted((public(d) for d in page), key=lambda f: RANK.get(f["severity"], 9))
    return {"items": items, "next_cursor": page[-1]["_id"] if len(docs) > limit else None}


@router.get("/{finding_id}")
async def get_finding(finding_id: str, p: AnyMember):
    doc = await repo(p.tenant_id).get(finding_id)
    if doc is None:
        raise not_found("finding")
    return public(doc)


# ----------------------------------------------------------------------------- human review (immutable once signed)
class ReviewEdits(BaseModel):
    model_config = ConfigDict(extra="forbid")
    title: str | None = Field(None, min_length=3, max_length=120)
    summary: str | None = Field(None, min_length=10, max_length=1500)
    severity: Severity | None = None


class ReviewIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    decision: Literal["approved", "rejected", "edited"]
    checklist: ReviewChecklist
    note: str = Field("", max_length=2000)
    edits: ReviewEdits | None = None


def required_checks(f: dict) -> list[str]:
    need = ["severity_correct", "summary_accurate"]
    if f.get("verdict") in ("confirmed", "verified"):
        need.append("proof_meaningful")
    if f.get("fix"):
        need.append("fix_safe")
    return need


@router.post("/{finding_id}/review", status_code=201)
async def review_finding(finding_id: str, body: ReviewIn, p: Signer):
    db = get_db()
    f = await repo(p.tenant_id).get(finding_id)
    if f is None:
        raise not_found("finding")
    audit = await TenantRepo(db, "audits", p.tenant_id).get(f["audit_id"])
    if not audit or audit.get("status") != "completed":
        raise AppError(409, "audit_not_finished", "results can be reviewed once the audit has completed")
    if f.get("review_state") in ("signed", "rejected"):
        raise AppError(409, "already_reviewed", "this finding was already reviewed; reviews cannot be changed")

    note = body.note.strip()
    update: dict = {"review_state": "signed"}
    if body.decision == "rejected":
        if len(note) < 10:
            raise AppError(422, "note_required", "say why this finding is rejected (at least 10 characters)")
        update = {"review_state": "rejected", "status": FindingStatus.FALSE_POSITIVE.value}
    else:
        missing = [c for c in required_checks(f) if not getattr(body.checklist, c)]
        if missing:
            raise AppError(422, "checklist_incomplete", "confirm every check before approving", {"missing": missing})
        if body.decision == "edited":
            edits = body.edits.model_dump(exclude_none=True) if body.edits else {}
            if not edits:
                raise AppError(422, "edits_required", "an edited review must change the title, summary or severity")
            update.update({**{k: (v.value if isinstance(v, Severity) else v) for k, v in edits.items()},
                           "original": {k: f.get(k) for k in edits}})

    now = utcnow()
    review = {"_id": new_id("rev"), "tenant_id": p.tenant_id, "finding_id": finding_id, "audit_id": f["audit_id"],
              "reviewer_id": p.user_id, "decision": body.decision, "checklist": body.checklist.model_dump(), "note": note,
              "edits": body.edits.model_dump(exclude_none=True) if body.edits else None, "signed_at": now, "created_at": now}
    update["review"] = {"id": review["_id"], "decision": body.decision, "reviewer_id": p.user_id, "note": note, "signed_at": now}

    async def txn(s):
        await db.reviews.insert_one(review, session=s)
        res = await db.findings.update_one(
            {"_id": finding_id, "tenant_id": p.tenant_id, "review_state": {"$nin": ["signed", "rejected"]}},
            {"$set": update}, session=s)
        if res.modified_count != 1:  # a concurrent review won
            raise AppError(409, "already_reviewed", "this finding was already reviewed; reviews cannot be changed")

    try:
        async with client().start_session() as s:
            await s.with_transaction(txn)
    except DuplicateKeyError:
        raise AppError(409, "already_reviewed", "this finding was already reviewed; reviews cannot be changed") from None
    return public(review)
