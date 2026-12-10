"""Seed a local tenant with demo data and print a dev token.

    python scripts/seed.py            # from services/api, with docker compose running
"""
import asyncio
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.core import db
from app.core.auth import issue_token
from app.core.config import get_settings
from app.domain.models import Role, utcnow

TENANT = "ten_northwind"
CLIENTS = [("cli_helio", "Helio Pay"), ("cli_oakline", "Oakline CRM"), ("cli_medly", "Medly"),
           ("cli_kitebase", "Kitebase"), ("cli_tannery", "Tannery")]
PROJECTS = [("prj_helio_api", "cli_helio", "helio/checkout-api", 87, None),
            ("prj_oakline_web", "cli_oakline", "oakline/web", 64, None),
            ("prj_medly_portal", "cli_medly", "medly/patient-portal", 38, "expiring"),
            ("prj_kitebase_admin", "cli_kitebase", "kitebase/admin", 9, "valid"),
            ("prj_tannery_shop", "cli_tannery", "tannery/shop", 12, "valid")]


async def main() -> None:
    s = get_settings()
    d = await db.connect(s.mongo_uri, s.mongo_db)
    now = utcnow()
    await d.tenants.replace_one({"_id": TENANT}, {"_id": TENANT, "slug": "northwind", "name": "Northwind Studio",
                                                  "kind": "agency", "region": s.attestra_region, "plan": "agency",
                                                  "created_at": now}, upsert=True)
    owner = {"_id": "usr_priya", "tenant_id": TENANT, "email": "priya@northwind.studio",
             "name": "Priya Sharma", "role": "owner", "locale": "en", "created_at": now}
    await d.users.replace_one({"_id": owner["_id"]}, owner, upsert=True)
    for cid, name in CLIENTS:
        await d.clients.replace_one({"_id": cid}, {"_id": cid, "tenant_id": TENANT, "name": name, "created_at": now}, upsert=True)
    for pid, cid, repo, risk, cert in PROJECTS:
        await d.projects.replace_one({"_id": pid}, {
            "_id": pid, "tenant_id": TENANT, "client_id": cid,
            "repo": {"provider": "github", "full_name": repo, "default_branch": "main", "installation_id": None},
            "schedule": "on_pr", "monitoring": cert is not None, "risk_score": risk,
            "last_audit_id": None, "certificate_status": cert, "created_at": now}, upsert=True)
    await d.credit_balances.update_one({"tenant_id": TENANT}, {"$set": {"balance": 62, "version": 0}}, upsert=True)
    token = issue_token(s, "usr_priya", TENANT, Role.OWNER, ttl_minutes=60 * 24 * 7)
    await db.disconnect()
    print("Seeded tenant 'Northwind Studio'.\nDev token (7 days, local only):\n")
    print(token)


if __name__ == "__main__":
    asyncio.run(main())
