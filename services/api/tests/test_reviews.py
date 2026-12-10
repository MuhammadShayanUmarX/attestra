"""Human review: who may sign, what must be checked, immutability, edits, tenant isolation."""
import pytest

from app.domain.models import utcnow
from tests.conftest import auth, make_tenant

ALL = {"severity_correct": True, "proof_meaningful": True, "fix_safe": True, "summary_accurate": True}


def seed(sync_db, tenant, verdict="verified", fix=True, status="completed"):
    make_tenant(sync_db, tenant)
    sync_db.audits.insert_one({"_id": f"aud_{tenant}", "tenant_id": tenant, "project_id": f"prj_{tenant}", "status": status})
    sync_db.findings.insert_one({
        "_id": f"fnd_{tenant}", "tenant_id": tenant, "audit_id": f"aud_{tenant}", "project_id": f"prj_{tenant}",
        "title": "Any user can refund any order", "summary": "No ownership check on refunds.", "severity": "high",
        "category": "security", "verdict": verdict, "status": "open", "review_state": "pending",
        "fix": {"diff": "...", "reason": "Checks ownership."} if fix else None, "created_at": utcnow()})
    return f"/v1/findings/fnd_{tenant}/review"


def test_owner_approves_with_full_checklist(api, sync_db):
    url = seed(sync_db, "ten_rv_ok")
    r = api.post(url, json={"decision": "approved", "checklist": ALL, "note": "Checked the test by hand."}, headers=auth("ten_rv_ok"))
    assert r.status_code == 201, r.text
    assert r.json()["decision"] == "approved" and r.json()["reviewer_id"] == "usr_ten_rv_ok"
    f = api.get("/v1/findings/fnd_ten_rv_ok", headers=auth("ten_rv_ok")).json()
    assert f["review_state"] == "signed" and f["review"]["decision"] == "approved"
    pending = api.get("/v1/findings?review_state=pending", headers=auth("ten_rv_ok")).json()["items"]
    assert pending == []


def test_reviews_are_immutable(api, sync_db):
    url = seed(sync_db, "ten_rv_once")
    assert api.post(url, json={"decision": "approved", "checklist": ALL}, headers=auth("ten_rv_once")).status_code == 201
    r = api.post(url, json={"decision": "rejected", "checklist": ALL, "note": "changed my mind about it"}, headers=auth("ten_rv_once"))
    assert r.status_code == 409 and r.json()["code"] == "already_reviewed"
    assert sync_db.reviews.count_documents({"finding_id": "fnd_ten_rv_once"}) == 1


@pytest.mark.parametrize("role,code", [("engineer", 403), ("client_viewer", 403), ("lead", 201), ("reviewer", 201)])
def test_only_signers_can_review(api, sync_db, role, code):
    t = f"ten_rv_role_{role}"
    url = seed(sync_db, t)
    assert api.post(url, json={"decision": "approved", "checklist": ALL}, headers=auth(t, role)).status_code == code


def test_checklist_must_cover_what_applies(api, sync_db):
    url = seed(sync_db, "ten_rv_chk")
    r = api.post(url, json={"decision": "approved", "checklist": {**ALL, "fix_safe": False}}, headers=auth("ten_rv_chk"))
    assert r.status_code == 422 and r.json()["details"]["missing"] == ["fix_safe"]
    # an unproven finding without a fix needs neither proof nor fix checks
    url2 = seed(sync_db, "ten_rv_chk2", verdict="unconfirmed", fix=False)
    ok = {**ALL, "proof_meaningful": False, "fix_safe": False}
    assert api.post(url2, json={"decision": "approved", "checklist": ok}, headers=auth("ten_rv_chk2")).status_code == 201


def test_reject_needs_a_reason_and_marks_false_positive(api, sync_db):
    url = seed(sync_db, "ten_rv_rej")
    r = api.post(url, json={"decision": "rejected", "checklist": ALL, "note": "no"}, headers=auth("ten_rv_rej"))
    assert r.status_code == 422 and r.json()["code"] == "note_required"
    r = api.post(url, json={"decision": "rejected", "checklist": ALL, "note": "The route is internal-only behind the VPN."},
                 headers=auth("ten_rv_rej"))
    assert r.status_code == 201
    f = sync_db.findings.find_one({"_id": "fnd_ten_rv_rej"})
    assert f["status"] == "false_positive" and f["review_state"] == "rejected"


def test_edit_changes_finding_and_keeps_original(api, sync_db):
    url = seed(sync_db, "ten_rv_edit")
    r = api.post(url, json={"decision": "edited", "checklist": ALL}, headers=auth("ten_rv_edit"))
    assert r.status_code == 422 and r.json()["code"] == "edits_required"
    r = api.post(url, json={"decision": "edited", "checklist": ALL,
                                "edits": {"severity": "critical", "title": "Anyone can refund any order"}},
                 headers=auth("ten_rv_edit"))
    assert r.status_code == 201
    f = sync_db.findings.find_one({"_id": "fnd_ten_rv_edit"})
    assert f["severity"] == "critical" and f["title"] == "Anyone can refund any order"
    assert f["original"] == {"severity": "high", "title": "Any user can refund any order"}


def test_unfinished_audit_cannot_be_reviewed(api, sync_db):
    url = seed(sync_db, "ten_rv_run", status="running")
    r = api.post(url, json={"decision": "approved", "checklist": ALL}, headers=auth("ten_rv_run"))
    assert r.status_code == 409 and r.json()["code"] == "audit_not_finished"


def test_other_tenant_cannot_review(api, sync_db):
    url = seed(sync_db, "ten_rv_a")
    make_tenant(sync_db, "ten_rv_b")
    assert api.post(url, json={"decision": "approved", "checklist": ALL}, headers=auth("ten_rv_b")).status_code == 404
