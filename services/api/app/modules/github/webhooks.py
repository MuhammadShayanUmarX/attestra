"""GitHub webhooks: keep installation status and repository access in step with GitHub.

Signature check is constant-time HMAC-SHA256 over the raw body. Unknown events are acknowledged and ignored.
"""
import hashlib
import hmac

from pymongo.asynchronous.database import AsyncDatabase

from app.core.db import TenantRepo
from app.core.errors import AppError
from app.domain.models import utcnow

STATUS = {"deleted": "removed", "suspend": "suspended", "unsuspend": "active"}


def verify_signature(secret: str, raw: bytes, header: str | None) -> None:
    if not secret:
        raise AppError(503, "webhook_not_configured", "webhook secret is not set")
    expected = "sha256=" + hmac.new(secret.encode(), raw, hashlib.sha256).hexdigest()
    if not header or not hmac.compare_digest(expected, header):
        raise AppError(401, "invalid_signature", "webhook signature mismatch")


async def handle(db: AsyncDatabase, event: str, body: dict) -> None:
    inst_id = (body.get("installation") or {}).get("id")
    if not inst_id:
        return
    inst = await db.installations.find_one({"installation_id": inst_id})
    if inst is None:
        return  # installed but never claimed by a workspace
    tenant = inst["tenant_id"]
    projects = TenantRepo(db, "projects", tenant)
    action = body.get("action")

    if event == "installation" and action in STATUS:
        status = STATUS[action]
        await TenantRepo(db, "installations", tenant).update(inst["_id"], {"status": status, "updated_at": utcnow()})
        access = "active" if status == "active" else "revoked"
        await projects.update_many({"repo.installation_id": str(inst_id)}, {"repo_access": access})
    elif event == "installation_repositories":
        removed = [r["full_name"] for r in body.get("repositories_removed", [])]
        added = [r["full_name"] for r in body.get("repositories_added", [])]
        if removed:
            await projects.update_many({"repo.full_name": {"$in": removed}}, {"repo_access": "revoked"})
        if added:  # re-granted access to a repo we already track
            await projects.update_many({"repo.full_name": {"$in": added}}, {"repo_access": "active"})
