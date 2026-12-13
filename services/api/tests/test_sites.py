"""Website scan: SSRF guard, ownership verification, checks against a local leaky site, job lifecycle."""
import asyncio
import json

import pytest

from app.modules.sites.safe_http import FetchError, SafeFetcher
from app.modules.sites.scan import scan_site, secrets_in
from app.runner.site_scan import run_site_scan
from tests.conftest import auth, make_tenant
from tests.leaky_site import ENV_FILE, FAKE_STRIPE, FAKE_SUPABASE, LeakySite


@pytest.fixture
def local_sites(monkeypatch):
    """Allow 127.0.0.1 targets for this test only (settings are cached, so patch the instance)."""
    from app.core.config import get_settings
    s = get_settings()
    monkeypatch.setattr(s, "sites_allow_private", True)
    yield s


# ----------------------------------------------------------------------------- SSRF guard
@pytest.mark.parametrize("url", ["http://127.0.0.1:1/", "http://169.254.169.254/latest/meta-data/", "http://10.0.0.5/",
                                 "http://[::1]/", "http://[::ffff:127.0.0.1]/", "http://localhost/", "file:///etc/passwd"])
def test_internal_targets_are_refused(url):
    with pytest.raises(FetchError):
        asyncio.run(SafeFetcher(allow_private=False).get(url))


def test_request_budget_is_enforced():
    site = LeakySite()
    try:
        f = SafeFetcher(allow_private=True, max_requests=2)
        asyncio.run(f.get(site.url + "/"))
        asyncio.run(f.get(site.url + "/"))
        with pytest.raises(FetchError, match="budget"):
            asyncio.run(f.get(site.url + "/"))
    finally:
        site.close()


# ----------------------------------------------------------------------------- checks
def scan(site):
    return asyncio.run(scan_site(site.url, SafeFetcher(allow_private=True)))


def test_leaky_site_findings():
    site = LeakySite()
    try:
        res = scan(site)
    finally:
        site.close()
    by = {f.check: f for f in res.findings}
    assert by["file:env"].severity == "critical"
    assert by["file:env"].evidence == "DATABASE_URL, STRIPE_SECRET_KEY"  # names only, never values
    assert "file:git" in by and "file:sourcemap" in by
    assert by["secret:stripe-live-secret"].evidence.startswith("sk_liv") and FAKE_STRIPE not in by["secret:stripe-live-secret"].evidence
    assert by["secret:supabase-service-role"].severity == "critical"
    assert by["cors:reflect-credentials"].severity == "high"
    assert "cookie:session_id" in by and "header:framing" in by and "header:version:x-powered-by" in by
    assert by["tls:no-https"].severity == "high"
    assert res.scripts == 1  # the CDN script on another site is not fetched
    dumped = json.dumps([f.as_dict() for f in res.findings])
    assert FAKE_STRIPE not in dumped and FAKE_SUPABASE not in dumped and "hunter2" not in dumped and ENV_FILE not in dumped
    assert res.findings[0].severity == "critical"  # worst first


def test_anon_supabase_key_is_not_reported():
    from tests.leaky_site import FAKE_ANON
    assert secrets_in(f'createClient(url, "{FAKE_ANON}")', "x") == []


def test_soft_404_site_does_not_cause_false_file_alarms():
    site = LeakySite(soft404=True)
    try:
        checks = {f.check for f in scan(site).findings}
    finally:
        site.close()
    assert not {c for c in checks if c.startswith("file:")}


def test_well_configured_site_is_quiet():
    site = LeakySite(safe=True)
    try:
        checks = {f.check for f in scan(site).findings}
    finally:
        site.close()
    # local test server: no https, and Python's http.server announces its version (a correct finding)
    assert checks == {"tls:no-https", "header:version:server"}


# ----------------------------------------------------------------------------- API
def test_add_normalizes_and_rejects_internal(api, sync_db):
    make_tenant(sync_db, "ten_st_add")
    h = auth("ten_st_add")
    r = api.post("/v1/sites", json={"url": "Shop.Example.com/some/page?x=1"}, headers=h)
    assert r.status_code == 201 and r.json()["origin"] == "https://shop.example.com"
    v = r.json()["verification"]
    assert v["file"]["url"] == "https://shop.example.com/.well-known/attestra-verification.txt"
    assert v["dns"]["name"] == "_attestra.shop.example.com" and v["dns"]["value"].startswith("attestra-verification=att-")
    assert r.json()["verified"] is False and "token" not in r.json()
    assert api.post("/v1/sites", json={"url": "https://shop.example.com"}, headers=h).json()["code"] == "site_exists"
    for bad in ("http://localhost:8000", "intranet", "ftp://x.example.com", "https://user:pw@x.example.com"):
        assert api.post("/v1/sites", json={"url": bad}, headers=h).status_code == 422, bad


def test_verify_scan_and_results(api, sync_db, local_sites):
    make_tenant(sync_db, "ten_st_flow")
    h = auth("ten_st_flow")
    probe = LeakySite()
    site_doc = api.post("/v1/sites", json={"url": probe.url}, headers=h).json()
    probe.close()
    token = sync_db.sites.find_one({"_id": site_doc["id"]})["token"]
    sid = site_doc["id"]

    # wrong owner: no token served
    site = LeakySite(port=int(probe.url.rsplit(":", 1)[1]))
    try:
        r = api.post(f"/v1/sites/{sid}/scans", headers=h)  # unverified: allowed, but only the public check
        assert r.status_code == 202 and r.json()["depth"] == "public"
        sync_db.site_scans.delete_many({"site_id": sid})  # clear the cooldown for the rest of the flow
        r = api.post(f"/v1/sites/{sid}/verify", headers=h)
        assert r.status_code == 422 and r.json()["code"] == "verification_failed"
    finally:
        site.close()

    site = LeakySite(token=token, port=int(probe.url.rsplit(":", 1)[1]))
    try:
        r = api.post(f"/v1/sites/{sid}/verify", headers=h)
        assert r.status_code == 200 and r.json()["verified"] is True and r.json()["verified_method"] == "file"
        r = api.post(f"/v1/sites/{sid}/scans", headers=h)
        assert r.status_code == 202 and r.json()["status"] == "queued"
        scan_id = r.json()["id"]
        assert api.post(f"/v1/sites/{sid}/scans", headers=h).json()["code"] == "scan_rate_limited"

        from app.core import db
        status = api.portal.call(lambda: run_site_scan(db.get_db(), {"scan_id": scan_id, "tenant_id": "ten_st_flow"}, True))
        assert status == "completed"
        assert api.portal.call(lambda: run_site_scan(db.get_db(), {"scan_id": scan_id, "tenant_id": "ten_st_flow"}, True)) == "skipped"
    finally:
        site.close()
    s = api.get(f"/v1/sites/{sid}/scans/{scan_id}", headers=h).json()
    assert s["status"] == "completed" and s["counts"]["critical"] >= 3 and s["worst"] == "critical"
    assert api.get(f"/v1/sites/{sid}", headers=h).json()["last_scan"]["worst"] == "critical"


def test_unreachable_site_fails_cleanly(api, sync_db):
    make_tenant(sync_db, "ten_st_down")
    sync_db.site_scans.insert_one({"_id": "scn_down", "tenant_id": "ten_st_down", "site_id": "sit_down", "origin": "http://127.0.0.1:1",
                                   "status": "queued"})
    from app.core import db
    assert api.portal.call(lambda: run_site_scan(db.get_db(), {"scan_id": "scn_down", "tenant_id": "ten_st_down"}, True)) == "failed"
    assert sync_db.site_scans.find_one({"_id": "scn_down"})["error"]["code"] == "site_unreachable"


def test_sites_are_tenant_scoped_and_engineer_only(api, sync_db):
    make_tenant(sync_db, "ten_st_a")
    make_tenant(sync_db, "ten_st_b")
    sid = api.post("/v1/sites", json={"url": "a-shop.example.com"}, headers=auth("ten_st_a")).json()["id"]
    assert api.get(f"/v1/sites/{sid}", headers=auth("ten_st_b")).status_code == 404
    assert api.post(f"/v1/sites/{sid}/verify", headers=auth("ten_st_b")).status_code == 404
    assert api.post("/v1/sites", json={"url": "b.example.com"}, headers=auth("ten_st_a", "client_viewer")).status_code == 403


def test_private_targets_never_allowed_outside_local(api, sync_db, local_sites, monkeypatch):
    make_tenant(sync_db, "ten_st_prod")
    monkeypatch.setattr(local_sites, "attestra_env", "prod")
    r = api.post("/v1/sites", json={"url": "http://127.0.0.1:9"}, headers=auth("ten_st_prod"))
    assert r.status_code == 422
