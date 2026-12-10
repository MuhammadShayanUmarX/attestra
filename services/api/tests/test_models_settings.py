"""BYOK: connect, mask, encrypt, default switching, roles, isolation, SSRF guard."""
import pytest

from app.core.errors import AppError
from app.modules.models.providers import check_base_url
from tests.conftest import auth, make_tenant


def test_connect_masks_and_encrypts(api, sync_db):
    make_tenant(sync_db, "ten_m1", model=False)
    h = auth("ten_m1")
    assert api.get("/v1/me", headers=h).json()["model_configured"] is False
    r = api.put("/v1/settings/models/anthropic", json={"api_key": "sk-ant-secret-1234"}, headers=h)
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["key_last4"] == "1234" and body["is_default"] and body["model"] == "anthropic-large"
    assert "secret" not in r.text and "api_key" not in body
    stored = sync_db.model_keys.find_one({"tenant_id": "ten_m1"})
    assert "sk-ant-secret" not in str(stored) and stored["key_enc"].startswith("gAAAA")  # Fernet token
    assert api.get("/v1/me", headers=h).json()["model_configured"] is True

    from app.core.crypto import decrypt
    assert decrypt(stored["key_enc"]) == "sk-ant-secret-1234"


def test_rejected_key_is_not_stored(api, sync_db):
    make_tenant(sync_db, "ten_m2", model=False)
    r = api.put("/v1/settings/models/openai", json={"api_key": "bad-key-0000"}, headers=auth("ten_m2"))
    assert r.status_code == 422 and r.json()["code"] == "invalid_api_key"
    assert sync_db.model_keys.count_documents({"tenant_id": "ten_m2"}) == 0


def test_default_switch_model_choice_and_delete(api, sync_db):
    make_tenant(sync_db, "ten_m3", model=False)
    h = auth("ten_m3", "lead")
    api.put("/v1/settings/models/anthropic", json={"api_key": "sk-ant-aaaa1111"}, headers=h)
    r = api.put("/v1/settings/models/openai", json={"api_key": "sk-openai-2222"}, headers=h)
    assert r.json()["is_default"] is False  # first connection stays default

    assert api.patch("/v1/settings/models/openai", json={"model": "nope"}, headers=h).json()["code"] == "unknown_model"
    r = api.patch("/v1/settings/models/openai", json={"model": "openai-small", "is_default": True}, headers=h)
    assert r.json()["is_default"] and r.json()["model"] == "openai-small"
    items = {i["provider"]: i for i in api.get("/v1/settings/models", headers=h).json()["items"]}
    assert not items["anthropic"]["is_default"] and items["openai"]["is_default"]

    assert api.delete("/v1/settings/models/openai", headers=h).status_code == 204
    items = api.get("/v1/settings/models", headers=h).json()["items"]
    assert [(i["provider"], i["is_default"]) for i in items] == [("anthropic", True)]  # promoted


def test_reconnect_keeps_chosen_model(api, sync_db):
    make_tenant(sync_db, "ten_m4", model=False)
    h = auth("ten_m4")
    api.put("/v1/settings/models/mistral", json={"api_key": "mistral-key-1"}, headers=h)
    api.patch("/v1/settings/models/mistral", json={"model": "mistral-small"}, headers=h)
    r = api.put("/v1/settings/models/mistral", json={"api_key": "mistral-key-2"}, headers=h)
    assert r.json()["model"] == "mistral-small" and r.json()["key_last4"] == "ey-2"


def test_roles_and_isolation(api, sync_db):
    make_tenant(sync_db, "ten_m5", model=False)
    make_tenant(sync_db, "ten_m6", model=False)
    assert api.put("/v1/settings/models/openai", json={"api_key": "sk-engineer-1"},
                   headers=auth("ten_m5", "engineer")).status_code == 403
    api.put("/v1/settings/models/openai", json={"api_key": "sk-owner-key-1"}, headers=auth("ten_m5"))
    assert api.get("/v1/settings/models", headers=auth("ten_m5", "engineer")).status_code == 200  # can see, not change
    assert api.get("/v1/settings/models", headers=auth("ten_m6")).json()["items"] == []
    assert api.delete("/v1/settings/models/openai", headers=auth("ten_m6")).status_code == 404


def test_validation_inputs(api, sync_db):
    make_tenant(sync_db, "ten_m7", model=False)
    h = auth("ten_m7")
    assert api.put("/v1/settings/models/openai", json={}, headers=h).json()["code"] == "api_key_required"
    assert api.put("/v1/settings/models/skynet", json={"api_key": "x" * 10}, headers=h).status_code == 404
    assert api.put("/v1/settings/models/openai_compatible", json={}, headers=h).json()["code"] == "base_url_required"
    r = api.put("/v1/settings/models/openai_compatible", json={"base_url": "http://localhost:11434/v1/"}, headers=h)
    assert r.status_code == 200 and r.json()["base_url"] == "http://localhost:11434/v1" and r.json()["key_last4"] is None


def test_ssrf_guard_outside_local():
    for bad in ["http://llm.example.com/v1", "https://127.0.0.1/v1", "https://10.0.0.5/v1", "https://169.254.169.254/latest",
                "ftp://x/y", "notaurl"]:
        with pytest.raises(AppError):
            check_base_url(bad, allow_private=False)


def test_resolve_default_model(api, sync_db):
    from app.core import db
    from app.modules.models.resolve import default_model
    make_tenant(sync_db, "ten_m8", model=False)
    with pytest.raises(AppError) as e:
        api.portal.call(lambda: default_model(db.get_db(), "ten_m8"))
    assert e.value.code == "model_key_required"
    api.put("/v1/settings/models/google", json={"api_key": "AIza-google-9999"}, headers=auth("ten_m8"))
    m = api.portal.call(lambda: default_model(db.get_db(), "ten_m8"))
    assert m == {"provider": "google", "model": "google-large", "base_url": None, "api_key": "AIza-google-9999"}
