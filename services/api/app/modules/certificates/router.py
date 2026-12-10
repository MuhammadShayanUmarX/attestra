"""Certificates: a signed statement that a named person reviewed an audit of one exact commit.

Issuing is refused while any finding of the audit is unsigned, or while a proven critical/high issue is still in the
audited code (a ready but unmerged fix does not count: the certificate describes the commit as it is).
The public verify endpoint needs no login; anyone can check the signature against our published keys.
"""
from __future__ import annotations

import base64
import secrets
from datetime import timedelta
from typing import Annotated
from xml.sax.saxutils import escape

from fastapi import APIRouter, Depends, Response
from pydantic import BaseModel, ConfigDict, Field
from pymongo import DESCENDING

from app.core.auth import AnyMember, Signer
from app.core.config import Settings, get_settings
from app.core.db import TenantRepo, get_db, new_id, public
from app.core.errors import AppError, not_found
from app.domain.models import utcnow
from app.modules.certificates.signing import get_signer

router = APIRouter(prefix="/certificates", tags=["certificates"])
public_router = APIRouter(tags=["public"])
Cfg = Annotated[Settings, Depends(get_settings)]
BLOCKING = ("critical", "high")
EXPIRING_DAYS = 14


def certs(tenant_id: str) -> TenantRepo:
    return TenantRepo(get_db(), "certificates", tenant_id)


def status_of(c: dict) -> str:
    if c.get("revoked_at"):
        return "revoked"
    exp = c["expires_at"]
    exp = exp if exp.tzinfo else exp.replace(tzinfo=utcnow().tzinfo)
    if exp <= utcnow():
        return "expired"
    return "expiring" if exp - utcnow() < timedelta(days=EXPIRING_DAYS) else "valid"


def out(c: dict, s: Settings) -> dict:
    d = public(c)
    d["status"] = status_of(c)
    d["verify_url"] = f"{s.app_url}/verify/{c['slug']}"
    d["badge_url"] = f"{s.api_url}/v1/verify/{c['slug']}/badge.svg"
    return d


class IssueIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    project_id: str
    audit_id: str
    valid_days: int = Field(90, ge=30, le=365)


class RevokeIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    reason: str = Field(min_length=5, max_length=500)


async def _sync_project(db, tenant_id: str, project_id: str) -> None:
    latest = await db.certificates.find_one({"tenant_id": tenant_id, "project_id": project_id}, sort=[("issued_at", DESCENDING)])
    await db.projects.update_one({"_id": project_id, "tenant_id": tenant_id},
                                 {"$set": {"certificate_status": status_of(latest) if latest else None}})


@router.post("", status_code=201)
async def issue(body: IssueIn, p: Signer, s: Cfg):
    db = get_db()
    audit = await TenantRepo(db, "audits", p.tenant_id).get(body.audit_id)
    if audit is None or audit["project_id"] != body.project_id:
        raise not_found("audit")
    if audit.get("status") != "completed" or not audit.get("commit_sha"):
        raise AppError(409, "audit_not_finished", "certificates can be issued for completed audits only")
    project = await TenantRepo(db, "projects", p.tenant_id).get(body.project_id)
    if project is None:
        raise not_found("project")
    findings = await db.findings.find({"tenant_id": p.tenant_id, "audit_id": body.audit_id}).to_list(None)
    unsigned = [f["_id"] for f in findings if f.get("review_state", "pending") == "pending"]
    if unsigned:
        raise AppError(409, "unsigned_reviews", f"{len(unsigned)} finding{'s' * (len(unsigned) != 1)} still need a signed review",
                       {"finding_ids": unsigned[:50]})
    open_blocking = [f for f in findings if f.get("review_state") == "signed" and f["verdict"] in ("confirmed", "verified")
                     and f["severity"] in BLOCKING]
    if open_blocking:
        raise AppError(409, "open_high_findings",
                       "proven critical or high issues are still in this code. Merge the fixes, run a new audit, then certify that one.",
                       {"finding_ids": [f["_id"] for f in open_blocking][:50]})

    tenant = await db.tenants.find_one({"_id": p.tenant_id}) or {}
    client = await TenantRepo(db, "clients", p.tenant_id).get(project.get("client_id", "")) if project.get("client_id") else None
    reviewers = sorted({(f.get("review") or {}).get("reviewer_id") for f in findings if f.get("review")} - {None})
    signed = [f for f in findings if f.get("review_state") == "signed"]
    by_sev: dict[str, int] = {}
    for f in signed:
        by_sev[f["severity"]] = by_sev.get(f["severity"], 0) + 1
    now = utcnow().replace(microsecond=0)
    expires = now + timedelta(days=body.valid_days)
    cert_id, slug = new_id("crt"), base64.b32encode(secrets.token_bytes(10)).decode().lower()
    signer = get_signer(s)
    repo = project["repo"]["full_name"]
    payload = {
        "v": 1, "id": cert_id, "slug": slug, "region": s.attestra_region, "key_id": signer.key_id,
        "subject": f"{client['name']} · {repo.split('/')[-1]}" if client else repo,
        "issuer": tenant.get("name") or p.tenant_id, "repository": repo, "commit_sha": audit["commit_sha"],
        "audit_id": audit["_id"], "depth": audit.get("depth", "quick"), "reviewers": reviewers or [p.user_id],
        "signed_by": p.user_id,
        "counts": {"reviewed": len(findings), "accepted_issues": len(signed), "rejected": len(findings) - len(signed),
                   "by_severity": by_sev},
        "issued_at": now.isoformat().replace("+00:00", "Z"), "expires_at": expires.isoformat().replace("+00:00", "Z"),
    }
    cert = {"_id": cert_id, "tenant_id": p.tenant_id, "project_id": project["_id"], "audit_id": audit["_id"], "slug": slug,
            "issued_at": now, "expires_at": expires, "revoked_at": None, "revoked_reason": None, "payload": payload,
            "signature": signer.sign(payload), "key_id": signer.key_id, "issued_by": p.user_id, "created_at": now}
    await db.certificates.insert_one(cert)
    await _sync_project(db, p.tenant_id, project["_id"])
    return out(cert, s)


@router.get("")
async def list_certs(p: AnyMember, s: Cfg, project_id: str | None = None):
    docs = await certs(p.tenant_id).find({"project_id": project_id} if project_id else {}, sort=[("_id", DESCENDING)], limit=200)
    return {"items": [out(d, s) for d in docs], "next_cursor": None}


@router.get("/{cert_id}")
async def get_cert(cert_id: str, p: AnyMember, s: Cfg):
    c = await certs(p.tenant_id).get(cert_id)
    if c is None:
        raise not_found("certificate")
    return out(c, s)


@router.post("/{cert_id}/revoke")
async def revoke(cert_id: str, body: RevokeIn, p: Signer, s: Cfg):
    db = get_db()
    res = await db.certificates.update_one({"_id": cert_id, "tenant_id": p.tenant_id, "revoked_at": None},
                                           {"$set": {"revoked_at": utcnow(), "revoked_reason": body.reason.strip(),
                                                     "revoked_by": p.user_id}})
    c = await certs(p.tenant_id).get(cert_id)
    if c is None:
        raise not_found("certificate")
    if res.modified_count == 0:
        raise AppError(409, "already_revoked", "this certificate is already revoked")
    await _sync_project(db, p.tenant_id, c["project_id"])
    return out(c, s)


# ----------------------------------------------------------------------------- public (no login)
async def _by_slug(slug: str) -> dict:
    if not (8 <= len(slug) <= 40) or not slug.replace("-", "").isalnum():
        raise not_found("certificate")
    c = await get_db().certificates.find_one({"slug": slug})
    if c is None:
        raise not_found("certificate")
    return c


@public_router.get("/v1/verify/{slug}")
async def verify_public(slug: str):
    c = await _by_slug(slug)
    pl = c["payload"]
    return {"status": status_of(c), "subject": pl["subject"], "issuer": pl["issuer"], "reviewer": ", ".join(pl["reviewers"]),
            "repository": pl["repository"], "commit_sha": pl["commit_sha"], "counts": pl["counts"],
            "issued_at": pl["issued_at"], "expires_at": pl["expires_at"], "monitoring_active": False,
            "revoked_at": c.get("revoked_at"), "revoked_reason": c.get("revoked_reason"),
            "payload": pl, "signature": c["signature"], "key_id": c["key_id"]}


BADGE = {"valid": ("verified", "#1f9d6b"), "expiring": ("expiring", "#c98a12"), "revoked": ("revoked", "#c4392f"),
         "expired": ("expired", "#6b7280")}


@public_router.get("/v1/verify/{slug}/badge.svg")
async def badge(slug: str):
    try:
        label, color = BADGE[status_of(await _by_slug(slug))]
    except AppError:
        label, color = "unknown", "#6b7280"
    left, right = 62, 8 + 7 * len(label)
    svg = (f'<svg xmlns="http://www.w3.org/2000/svg" width="{left + right}" height="20" role="img" aria-label="Attestra: {label}">'
           f'<rect width="{left}" height="20" fill="#16191b"/><rect x="{left}" width="{right}" height="20" fill="{color}"/>'
           f'<g fill="#fff" font-family="Verdana,DejaVu Sans,sans-serif" font-size="11">'
           f'<text x="8" y="14">Attestra</text><text x="{left + 4}" y="14">{escape(label)}</text></g></svg>')
    return Response(svg, media_type="image/svg+xml", headers={"Cache-Control": "max-age=300"})


@public_router.get("/.well-known/attestra-keys.json")
async def public_keys(s: Cfg):
    return {"keys": [get_signer(s).jwk()]}
