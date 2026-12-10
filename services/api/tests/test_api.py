"""API integration tests: tenancy isolation, roles, credits in transactions, audit lifecycle."""
import uuid
from concurrent.futures import ThreadPoolExecutor

from tests.conftest import auth, make_tenant


def tid() -> str:
    return f"ten_{uuid.uuid4().hex[:8]}"


def new_project(api, sync_db, tenant, credits=10, repo=None):
    cid = make_tenant(sync_db, tenant, credits)
    r = api.post("/v1/projects", headers=auth(tenant),
                 json={"client_id": cid, "repo": {"provider": "github", "full_name": repo or f"{tenant}/app"}})
    assert r.status_code == 201, r.text
    return r.json()


def test_health(api):
    assert api.get("/healthz").json()["status"] == "ok"


def test_auth_required_and_error_shape(api):
    r = api.get("/v1/projects")
    assert r.status_code == 401
    body = r.json()
    assert set(body) == {"code", "message", "details", "request_id"} and body["code"] == "unauthorized"


def test_wrong_region_token_rejected(api, sync_db):
    t = tid()
    make_tenant(sync_db, t)
    assert api.get("/v1/projects", headers=auth(t, region="us")).json()["code"] == "wrong_region"


def test_tenant_isolation(api, sync_db):
    a, b = tid(), tid()
    p = new_project(api, sync_db, a)
    make_tenant(sync_db, b)
    # B cannot see A's project, and gets 404 (not 403) so existence doesn't leak.
    assert api.get(f"/v1/projects/{p['id']}", headers=auth(b)).status_code == 404
    assert api.get("/v1/projects", headers=auth(b)).json()["items"] == []
    assert api.post("/v1/audits", headers=auth(b), json={"project_id": p["id"]}).status_code == 404
    # A's view never exposes tenant_id
    assert "tenant_id" not in api.get(f"/v1/projects/{p['id']}", headers=auth(a)).json()


def test_roles(api, sync_db):
    t = tid()
    cid = make_tenant(sync_db, t)
    body = {"client_id": cid, "repo": {"provider": "github", "full_name": "x/y"}}
    assert api.post("/v1/projects", headers=auth(t, "engineer"), json=body).status_code == 403
    assert api.post("/v1/projects", headers=auth(t, "client_viewer"), json=body).status_code == 403
    assert api.post("/v1/projects", headers=auth(t, "lead"), json=body).status_code == 201
    assert api.post("/v1/projects", headers=auth(t, "lead"), json=body).json()["code"] == "project_exists"


def test_audit_reserves_credits_and_enqueues(api, sync_db, queue):
    t = tid()
    p = new_project(api, sync_db, t, credits=3)
    r = api.post("/v1/audits", headers=auth(t, "engineer"), json={"project_id": p["id"], "depth": "full"})
    assert r.status_code == 202, r.text
    audit = r.json()
    assert audit["status"] == "queued" and audit["credits_reserved"] == 2
    assert audit["steps"][0]["agent"] == "prepare"
    assert (audit["id"], t, "full") in queue.enqueued
    assert api.get("/v1/me", headers=auth(t)).json()["credits"] == 1
    ledger = list(sync_db.ledger.find({"tenant_id": t}))
    assert [(e["kind"], e["credits"]) for e in ledger] == [("reserve", -2)]
    # Not enough for another full audit
    r = api.post("/v1/audits", headers=auth(t), json={"project_id": p["id"], "depth": "full"})
    assert r.status_code == 402 and r.json()["details"] == {"required": 2, "available": 1}
    assert sync_db.audits.count_documents({"tenant_id": t}) == 1   # transaction rolled back


def test_concurrent_reservations_never_overspend(api, sync_db):
    t = tid()
    p = new_project(api, sync_db, t, credits=5)
    with ThreadPoolExecutor(8) as ex:
        codes = list(ex.map(lambda _: api.post("/v1/audits", headers=auth(t),
                                               json={"project_id": p["id"], "depth": "quick"}).status_code, range(12)))
    assert codes.count(202) == 5 and codes.count(402) == 7
    assert sync_db.credit_balances.find_one({"tenant_id": t})["balance"] == 0


def test_idempotency_key(api, sync_db):
    t = tid()
    p = new_project(api, sync_db, t)
    h = {**auth(t), "Idempotency-Key": "k-123"}
    a1 = api.post("/v1/audits", headers=h, json={"project_id": p["id"]}).json()
    a2 = api.post("/v1/audits", headers=h, json={"project_id": p["id"]}).json()
    assert a1["id"] == a2["id"] and api.get("/v1/me", headers=auth(t)).json()["credits"] == 8


def test_cancel_queued_refunds_and_blocks_second_cancel(api, sync_db, queue):
    t = tid()
    p = new_project(api, sync_db, t)
    a = api.post("/v1/audits", headers=auth(t), json={"project_id": p["id"]}).json()
    r = api.post(f"/v1/audits/{a['id']}/cancel", headers=auth(t))
    assert r.status_code == 200 and r.json()["status"] == "cancelled"
    assert a["id"] in queue.cancelled
    assert api.get("/v1/me", headers=auth(t)).json()["credits"] == 10
    assert api.post(f"/v1/audits/{a['id']}/cancel", headers=auth(t)).json()["code"] == "invalid_state"


def test_validation_error_shape(api, sync_db):
    t = tid()
    make_tenant(sync_db, t)
    r = api.post("/v1/audits", headers=auth(t), json={"project_id": "x", "depth": "deep", "evil": 1})
    assert r.status_code == 422 and r.json()["code"] == "validation_error"


def test_pagination(api, sync_db):
    t = tid()
    cid = make_tenant(sync_db, t)
    for i in range(5):
        api.post("/v1/projects", headers=auth(t), json={"client_id": cid, "repo": {"provider": "github", "full_name": f"o/r{i}"}})
    page1 = api.get("/v1/projects?limit=3", headers=auth(t)).json()
    page2 = api.get(f"/v1/projects?limit=3&cursor={page1['next_cursor']}", headers=auth(t)).json()
    ids = [p["id"] for p in page1["items"] + page2["items"]]
    assert len(page1["items"]) == 3 and len(page2["items"]) == 2 and len(set(ids)) == 5
    assert page2["next_cursor"] is None
