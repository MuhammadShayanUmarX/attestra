"""Worker job: run one website scan. Claimed with a conditional update so a duplicate delivery is a no-op."""
from __future__ import annotations

import asyncio
import logging

from app.domain.models import utcnow
from app.modules.sites.safe_http import FetchError, SafeFetcher
from app.modules.sites.scan import SEV_RANK, scan_site

log = logging.getLogger("attestra.runner")
SCAN_TIMEOUT_S = 120


async def run_site_scan(db, job: dict, allow_private: bool = False) -> str:
    scan = await db.site_scans.find_one_and_update(
        {"_id": job["scan_id"], "tenant_id": job["tenant_id"], "status": "queued"},
        {"$set": {"status": "running", "started_at": utcnow()}})
    if scan is None:
        return "skipped"
    status, update = "completed", {}
    try:
        full = scan.get("depth", "full") == "full"
        res = await asyncio.wait_for(scan_site(scan["origin"], SafeFetcher(allow_private=allow_private), full=full), SCAN_TIMEOUT_S)
        counts: dict[str, int] = {}
        for f in res.findings:
            counts[f.severity] = counts.get(f.severity, 0) + 1
        worst = max(res.findings, key=lambda f: SEV_RANK[f.severity], default=None)
        update = {"findings": [f.as_dict() for f in res.findings], "counts": counts, "worst": worst.severity if worst else None,
                  "checks_run": res.checks_run, "pages": res.pages, "scripts": res.scripts, "warnings": res.errors}
    except FetchError as e:
        status, update = "failed", {"error": {"code": "site_unreachable", "message": str(e)}}
    except TimeoutError:
        status, update = "failed", {"error": {"code": "scan_timeout", "message": "the website took too long to respond"}}
    except Exception:
        log.exception("site scan %s crashed", scan["_id"])
        status, update = "failed", {"error": {"code": "internal", "message": "the scan failed on our side; try again"}}
    now = utcnow()
    await db.site_scans.update_one({"_id": scan["_id"]}, {"$set": {"status": status, "finished_at": now, **update}})
    await db.sites.update_one({"_id": scan["site_id"], "tenant_id": scan["tenant_id"]},
                              {"$set": {"last_scan": {"id": scan["_id"], "status": status, "at": now,
                                                      "counts": update.get("counts", {}), "worst": update.get("worst")}}})
    return status
