"""Certificates: issuing rules, Ed25519 signatures (and tamper detection), revocation, public verify, isolation."""
import base64
from datetime import timedelta

import pytest

from app.domain.models import utcnow
from app.modules.certificates.signing import verify
from tests.conftest import auth, make_tenant


def seed(sync_db, tenant, findings=()):
    make_tenant(sync_db, tenant)
    sync_db.tenants.update_one({"_id": tenant}, {"$set": {"name": "Northwind Studio"}})
    sync_db.clients.update_one({"_id": f"cli_{tenant}"}, {"$set": {"tenant_id": tenant, "name": "Helio Pay"}}, upsert=True)
    sync_db.projects.insert_one({"_id": f"prj_{tenant}", "tenant_id": tenant, "client_id": f"cli_{tenant}",
                                 "repo": {"provider": "github", "full_name": "northwind-studio/kitebase-api"}})
    sync_db.audits.insert_one({"_id": f"aud_{tenant}", "tenant_id": tenant, "project_id": f"prj_{tenant}", "status": "completed",
                               "commit_sha": "a" * 40, "depth": "quick"})
    for i, (sev, verdict, state) in enumerate(findings):
        sync_db.findings.insert_one({"_id": f"fnd_{tenant}_{i}", "tenant_id": tenant, "audit_id": f"aud_{tenant}", "severity": sev,
                                     "verdict": verdict, "review_state": state,
                                     "review": {"reviewer_id": "usr_reviewer"} if state != "pending" else None})
    return {"project_id": f"prj_{tenant}", "audit_id": f"aud_{tenant}"}


def keys(api):
    jwk = api.get("/.well-known/attestra-keys.json").json()["keys"][0]
    return jwk["kid"], base64.urlsafe_b64decode(jwk["x"] + "=" * (-len(jwk["x"]) % 4))


def test_issue_sign_and_verify_publicly(api, sync_db):
    body = seed(sync_db, "ten_ct_ok", [("medium", "unconfirmed", "signed"), ("high", "unconfirmed", "rejected")])
    r = api.post("/v1/certificates", json=body, headers=auth("ten_ct_ok"))
    assert r.status_code == 201, r.text
    c = r.json()
    assert c["status"] == "valid" and c["verify_url"].endswith(f"/verify/{c['slug']}")
    pl = c["payload"]
    assert pl["subject"] == "Helio Pay · kitebase-api" and pl["issuer"] == "Northwind Studio" and pl["commit_sha"] == "a" * 40
    assert pl["reviewers"] == ["usr_reviewer"] and pl["counts"]["rejected"] == 1

    pub = api.get(f"/v1/verify/{c['slug']}")  # no auth header
    assert pub.status_code == 200 and pub.json()["status"] == "valid"
    kid, raw = keys(api)
    assert pub.json()["key_id"] == kid
    assert verify(raw, pub.json()["payload"], pub.json()["signature"])
    tampered = {**pub.json()["payload"], "commit_sha": "b" * 40}
    assert not verify(raw, tampered, pub.json()["signature"])
    assert sync_db.projects.find_one({"_id": "prj_ten_ct_ok"})["certificate_status"] == "valid"


@pytest.mark.parametrize("findings,code", [
    ([("low", "unconfirmed", "pending")], "unsigned_reviews"),
    ([("high", "confirmed", "signed")], "open_high_findings"),
    ([("critical", "verified", "signed")], "open_high_findings"),  # a ready fix is not a merged fix
])
def test_issue_is_refused_until_the_code_is_clean_and_signed(api, sync_db, findings, code):
    t = f"ten_ct_{code}_{findings[0][1]}"
    body = seed(sync_db, t, findings)
    r = api.post("/v1/certificates", json=body, headers=auth(t))
    assert r.status_code == 409 and r.json()["code"] == code
    assert sync_db.certificates.count_documents({"tenant_id": t}) == 0


def test_medium_proven_issue_does_not_block(api, sync_db):
    body = seed(sync_db, "ten_ct_med", [("medium", "confirmed", "signed")])
    r = api.post("/v1/certificates", json=body, headers=auth("ten_ct_med"))
    assert r.status_code == 201 and r.json()["payload"]["counts"]["by_severity"] == {"medium": 1}


def test_running_audit_and_wrong_project(api, sync_db):
    body = seed(sync_db, "ten_ct_run")
    sync_db.audits.update_one({"_id": body["audit_id"]}, {"$set": {"status": "running"}})
    assert api.post("/v1/certificates", json=body, headers=auth("ten_ct_run")).json()["code"] == "audit_not_finished"
    assert api.post("/v1/certificates", json={**body, "project_id": "prj_other"}, headers=auth("ten_ct_run")).status_code == 404


@pytest.mark.parametrize("role,code", [("engineer", 403), ("client_viewer", 403), ("lead", 201), ("reviewer", 201)])
def test_only_signers_issue(api, sync_db, role, code):
    t = f"ten_ct_role_{role}"
    assert api.post("/v1/certificates", json=seed(sync_db, t), headers=auth(t, role)).status_code == code


def test_revoke_shows_publicly_and_is_final(api, sync_db):
    body = seed(sync_db, "ten_ct_rev")
    c = api.post("/v1/certificates", json=body, headers=auth("ten_ct_rev")).json()
    r = api.post(f"/v1/certificates/{c['id']}/revoke", json={"reason": "Code changed after the audit."}, headers=auth("ten_ct_rev"))
    assert r.status_code == 200 and r.json()["status"] == "revoked"
    pub = api.get(f"/v1/verify/{c['slug']}").json()
    assert pub["status"] == "revoked" and pub["revoked_reason"] == "Code changed after the audit."
    again = api.post(f"/v1/certificates/{c['id']}/revoke", json={"reason": "again please"}, headers=auth("ten_ct_rev"))
    assert again.json()["code"] == "already_revoked"
    assert sync_db.projects.find_one({"_id": "prj_ten_ct_rev"})["certificate_status"] == "revoked"
    badge = api.get(f"/v1/verify/{c['slug']}/badge.svg")
    assert badge.headers["content-type"].startswith("image/svg+xml") and "revoked" in badge.text


def test_expired_and_expiring_status(api, sync_db):
    body = seed(sync_db, "ten_ct_exp")
    c = api.post("/v1/certificates", json=body, headers=auth("ten_ct_exp")).json()
    sync_db.certificates.update_one({"_id": c["id"]}, {"$set": {"expires_at": utcnow() + timedelta(days=3)}})
    assert api.get(f"/v1/verify/{c['slug']}").json()["status"] == "expiring"
    sync_db.certificates.update_one({"_id": c["id"]}, {"$set": {"expires_at": utcnow() - timedelta(days=1)}})
    assert api.get(f"/v1/verify/{c['slug']}").json()["status"] == "expired"


def test_unknown_or_malformed_slug(api):
    assert api.get("/v1/verify/doesnotexist123").status_code == 404
    assert api.get("/v1/verify/x").status_code == 404
    assert "unknown" in api.get("/v1/verify/doesnotexist123/badge.svg").text


def test_certificates_are_tenant_scoped(api, sync_db):
    body = seed(sync_db, "ten_ct_a")
    make_tenant(sync_db, "ten_ct_b")
    c = api.post("/v1/certificates", json=body, headers=auth("ten_ct_a")).json()
    assert api.get(f"/v1/certificates/{c['id']}", headers=auth("ten_ct_b")).status_code == 404
    assert api.post(f"/v1/certificates/{c['id']}/revoke", json={"reason": "not mine"}, headers=auth("ten_ct_b")).status_code == 404
    assert api.get("/v1/certificates", headers=auth("ten_ct_b")).json()["items"] == []
