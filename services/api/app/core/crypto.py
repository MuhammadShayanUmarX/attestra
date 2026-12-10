"""Encryption at rest for customer secrets (model API keys). Fernet = AES-128-CBC + HMAC-SHA256."""
import base64
import hashlib
from functools import lru_cache

from cryptography.fernet import Fernet, InvalidToken

from app.core.config import Settings, get_settings


@lru_cache
def _fernet(key: str) -> Fernet:
    return Fernet(key.encode())


def fernet(s: Settings | None = None) -> Fernet:
    s = s or get_settings()
    if s.secrets_key:
        return _fernet(s.secrets_key)
    if s.attestra_env in ("local", "test"):
        # Dev convenience only: derived from the JWT secret so a fresh checkout works.
        return _fernet(base64.urlsafe_b64encode(hashlib.sha256(b"attestra-secrets:" + s.jwt_secret.encode()).digest()).decode())
    raise RuntimeError("SECRETS_KEY is required outside local/test")


def encrypt(plain: str) -> str:
    return fernet().encrypt(plain.encode()).decode()


def decrypt(token: str) -> str:
    try:
        return fernet().decrypt(token.encode()).decode()
    except InvalidToken:
        raise RuntimeError("stored secret cannot be decrypted (SECRETS_KEY changed?)") from None
