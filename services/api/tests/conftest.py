"""Integration tests run against the local MongoDB replica set (docker compose up).

Each test session uses a throwaway database. Tests are skipped if MongoDB is unreachable.
"""
import os
import uuid

import pytest

os.environ.setdefault("JWT_SECRET", "test-secret-test-secret-test-secret-00")
os.environ["MONGO_DB"] = f"attestra_test_{uuid.uuid4().hex[:8]}"
os.environ["ATTESTRA_ENV"] = "test"
os.environ["ATTESTRA_REGION"] = "eu"
os.environ["GITHUB_WEBHOOK_SECRET"] = "whsec-test"
os.environ["GITHUB_FAKE"] = "false"
os.environ["GITHUB_APP_ID"] = ""
os.environ["SITES_ALLOW_PRIVATE"] = "false"


class FakeQueue:
    def __init__(self):
        self.enqueued: list[tuple[str, str, str]] = []
        self.cancelled: list[str] = []

    async def enqueue_audit(self, audit_id, tenant_id, depth):
        self.enqueued.append((audit_id, tenant_id, depth))

    async def cancel_audit(self, audit_id):
        self.cancelled.append(audit_id)

    async def enqueue_site_scan(self, scan_id, tenant_id):
        self.enqueued.append((scan_id, tenant_id, "site"))


def _mongo_up() -> bool:
    from pymongo import MongoClient

    from app.core.config import get_settings
    try:
        MongoClient(get_settings().mongo_uri, serverSelectionTimeoutMS=1500).admin.command("ping")
        return True
    except Exception:  # noqa: BLE001 - any failure means 'not available', test is skipped
        return False


@pytest.fixture(scope="session")
def queue():
    from app.modules.audits.queue import set_queue
    q = FakeQueue()
    set_queue(q)
    return q


@pytest.fixture(scope="session")
def github():
    from app.modules.github.client import FakeGitHub, sample_repo, set_github
    gh = FakeGitHub(
        repos={501: [sample_repo(1, "acme/shop", "main", True, "Python"),
                     sample_repo(2, "acme/blog", "trunk", False, "TypeScript")],
               502: [sample_repo(3, "other/app", "main", True, "Python")]},
        accounts={501: "acme", 502: "other"})
    set_github(gh)
    return gh


@pytest.fixture(scope="session")
def validator():
    from app.modules.models.providers import FakeKeyValidator, set_validator
    v = FakeKeyValidator()
    set_validator(v)
    return v


@pytest.fixture(scope="session")
def api(queue, github, validator):
    if not _mongo_up():
        pytest.skip("MongoDB not running (docker compose up -d)")
    from fastapi.testclient import TestClient
    from pymongo import MongoClient

    from app.core.config import get_settings
    from app.main import app
    with TestClient(app) as c:
        yield c
    s = get_settings()
    MongoClient(s.mongo_uri).drop_database(s.mongo_db)


@pytest.fixture(scope="session")
def sync_db(api):
    from pymongo import MongoClient

    from app.core.config import get_settings
    s = get_settings()
    return MongoClient(s.mongo_uri)[s.mongo_db]


def make_tenant(sync_db, tenant_id: str, credits: int = 10, client_id: str | None = None, model: bool = True):
    sync_db.tenants.insert_one({"_id": tenant_id, "slug": tenant_id, "name": tenant_id, "region": "eu"})
    sync_db.credit_balances.insert_one({"tenant_id": tenant_id, "balance": credits, "version": 0})
    if model:  # BYOK: a default model connection with a fake (encrypted) key
        from app.core.crypto import encrypt
        sync_db.model_keys.insert_one({"_id": f"mdl_{tenant_id}", "tenant_id": tenant_id, "provider": "anthropic",
                                       "key_enc": encrypt("sk-ant-test-key"), "key_last4": "-key", "model": "anthropic-large",
                                       "available_models": ["anthropic-large"], "is_default": True})
    cid = client_id or f"cli_{tenant_id}"
    sync_db.clients.insert_one({"_id": cid, "tenant_id": tenant_id, "name": "Client"})
    return cid


def auth(tenant_id: str, role: str = "owner", region: str = "eu") -> dict:
    from app.core.auth import issue_token
    from app.core.config import get_settings
    from app.domain.models import Role
    s = get_settings()
    tok = issue_token(s.model_copy(update={"attestra_region": region}), f"usr_{tenant_id}", tenant_id, Role(role))
    return {"Authorization": f"Bearer {tok}"}
