"""GitHub connection: install round-trip, repo listing, import, webhooks."""
import hashlib
import hmac
import json

from tests.conftest import auth, make_tenant


def _claim(api, tenant, inst=501, role="owner"):
    h = auth(tenant, role)
    url = api.get("/v1/github/install-url", headers=h).json()["url"]
    st = url.split("state=")[1]
    return api.post("/v1/github/installations", json={"installation_id": inst, "state": st}, headers=h)


def _hook(api, event, body, secret="whsec-test"):
    raw = json.dumps(body).encode()
    sig = "sha256=" + hmac.new(secret.encode(), raw, hashlib.sha256).hexdigest()
    return api.post("/webhooks/github", content=raw,
                    headers={"X-GitHub-Event": event, "X-Hub-Signature-256": sig, "Content-Type": "application/json"})


def test_install_url_needs_lead(api, sync_db):
    make_tenant(sync_db, "ten_gh_role")
    r = api.get("/v1/github/install-url", headers=auth("ten_gh_role", "engineer"))
    assert r.status_code == 403
    r = api.get("/v1/github/install-url", headers=auth("ten_gh_role", "lead"))
    assert r.status_code == 200 and "github.com/apps/" in r.json()["url"]


def test_claim_rejects_bad_or_foreign_state(api, sync_db):
    make_tenant(sync_db, "ten_gh_a")
    make_tenant(sync_db, "ten_gh_b")
    r = api.post("/v1/github/installations", json={"installation_id": 501, "state": "x" * 40}, headers=auth("ten_gh_a"))
    assert r.status_code == 400 and r.json()["code"] == "invalid_state"
    st = api.get("/v1/github/install-url", headers=auth("ten_gh_b")).json()["url"].split("state=")[1]
    r = api.post("/v1/github/installations", json={"installation_id": 501, "state": st}, headers=auth("ten_gh_a"))
    assert r.status_code == 400  # state minted for tenant B cannot be replayed by tenant A


def test_claim_list_import_flow(api, sync_db):
    cid = make_tenant(sync_db, "ten_gh_flow")
    r = _claim(api, "ten_gh_flow")
    assert r.status_code == 201, r.text
    assert r.json()["account_login"] == "acme" and r.json()["status"] == "active"
    assert _claim(api, "ten_gh_flow").status_code == 200  # idempotent re-claim

    h = auth("ten_gh_flow")
    assert [i["installation_id"] for i in api.get("/v1/github/installations", headers=h).json()["items"]] == [501]
    repos = api.get("/v1/github/installations/501/repos", headers=h).json()["items"]
    assert {r["full_name"] for r in repos} == {"acme/shop", "acme/blog"}
    assert all(r["project_id"] is None for r in repos)

    r = api.post("/v1/github/import", json={"installation_id": 501, "client_id": cid, "repos": ["acme/blog", "acme/blog"]}, headers=h)
    assert r.status_code == 201
    body = r.json()
    assert [p["repo"]["full_name"] for p in body["created"]] == ["acme/blog"]
    assert body["created"][0]["repo"]["default_branch"] == "trunk"
    assert body["created"][0]["repo"]["installation_id"] == "501"

    r = api.post("/v1/github/import", json={"installation_id": 501, "client_id": cid, "repos": ["acme/blog", "acme/shop"]}, headers=h)
    assert r.json()["skipped"] == ["acme/blog"] and len(r.json()["created"]) == 1
    repos = api.get("/v1/github/installations/501/repos", headers=h).json()["items"]
    assert all(r["project_id"] for r in repos)


def test_installation_belongs_to_one_tenant(api, sync_db):
    make_tenant(sync_db, "ten_gh_first")
    make_tenant(sync_db, "ten_gh_second")
    assert _claim(api, "ten_gh_first", 502).status_code == 201
    r = _claim(api, "ten_gh_second", 502)
    assert r.status_code == 409 and r.json()["code"] == "installation_claimed"
    # and the second tenant cannot read its repos
    assert api.get("/v1/github/installations/502/repos", headers=auth("ten_gh_second")).status_code == 404


def test_import_rejects_unshared_repo_and_unknown_installation(api, sync_db):
    cid = make_tenant(sync_db, "ten_gh_bad")
    assert api.post("/v1/github/import", json={"installation_id": 999, "client_id": cid, "repos": ["a/b"]},
                    headers=auth("ten_gh_bad")).status_code == 404
    sync_db.installations.insert_one({"_id": "ghi_bad", "tenant_id": "ten_gh_bad", "installation_id": 9501,
                                      "status": "active", "account_login": "x"})
    from app.modules.github.client import get_github
    get_github().repos[9501] = []
    r = api.post("/v1/github/import", json={"installation_id": 9501, "client_id": cid, "repos": ["evil/repo"]}, headers=auth("ten_gh_bad"))
    assert r.status_code == 422 and r.json()["details"]["repos"] == ["evil/repo"]


def test_webhook_signature_and_status_sync(api, sync_db):
    cid = make_tenant(sync_db, "ten_gh_hook")
    sync_db.installations.insert_one({"_id": "ghi_hook", "tenant_id": "ten_gh_hook", "installation_id": 7001,
                                      "status": "active", "account_login": "hook"})
    from app.modules.github.client import get_github, sample_repo
    get_github().repos[7001] = [sample_repo(9, "hook/app", "main", True, None)]
    api.post("/v1/github/import", json={"installation_id": 7001, "client_id": cid, "repos": ["hook/app"]}, headers=auth("ten_gh_hook"))

    assert _hook(api, "installation", {"action": "deleted", "installation": {"id": 7001}}, secret="wrong").status_code == 401
    assert _hook(api, "installation_repositories", {"action": "removed", "installation": {"id": 7001},
                                                    "repositories_removed": [{"full_name": "hook/app"}]}).status_code == 204
    assert sync_db.projects.find_one({"tenant_id": "ten_gh_hook"})["repo_access"] == "revoked"
    assert _hook(api, "installation", {"action": "deleted", "installation": {"id": 7001}}).status_code == 204
    assert sync_db.installations.find_one({"_id": "ghi_hook"})["status"] == "removed"
    r = api.get("/v1/github/installations/7001/repos", headers=auth("ten_gh_hook"))
    assert r.status_code == 409 and r.json()["code"] == "installation_inactive"
    assert _hook(api, "ping", {"zen": "hi"}).status_code == 204


def test_clients_list_and_create(api, sync_db):
    make_tenant(sync_db, "ten_cli")
    r = api.post("/v1/clients", json={"name": "  Harbor  "}, headers=auth("ten_cli", "lead"))
    assert r.status_code == 201 and r.json()["name"] == "Harbor"
    names = [c["name"] for c in api.get("/v1/clients", headers=auth("ten_cli", "engineer")).json()["items"]]
    assert "Harbor" in names
