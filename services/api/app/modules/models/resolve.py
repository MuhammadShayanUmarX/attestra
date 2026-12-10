"""Used by agents (Sprint 2+) to get the workspace's model. The only place a stored key is decrypted."""
from pymongo.asynchronous.database import AsyncDatabase

from app.core.crypto import decrypt
from app.core.errors import AppError


async def default_model(db: AsyncDatabase, tenant_id: str) -> dict:
    doc = await db.model_keys.find_one({"tenant_id": tenant_id, "is_default": True})
    if doc is None or not doc.get("model"):
        raise AppError(409, "model_key_required", "add an AI model API key in Settings → AI models")
    return {"provider": doc["provider"], "model": doc["model"], "base_url": doc.get("base_url"),
            "api_key": decrypt(doc["key_enc"]) if doc.get("key_enc") else None}
