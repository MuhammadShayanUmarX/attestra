"""Certificate signing (ADR-0009): Ed25519 over a canonical JSON payload.

The private key never leaves the signer. Today the signer holds the key in memory, loaded from CERT_SIGNING_KEY
(base64 of the 32-byte Ed25519 seed). In local/test a key is derived from the JWT secret so the demo works.
Production must set CERT_SIGNING_KEY; moving the key into a cloud KMS is a drop-in Signer later.
Public keys are published at /.well-known/attestra-keys.json; old keys stay published after rotation.
"""
from __future__ import annotations

import base64
import hashlib
import json
from functools import lru_cache

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey, Ed25519PublicKey
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat

from app.core.config import Settings


def canonical(payload: dict) -> bytes:
    """Sorted keys, no whitespace, UTF-8. The browser verifier reproduces exactly these bytes."""
    return json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")


class Signer:
    def __init__(self, seed: bytes, region: str):
        self._key = Ed25519PrivateKey.from_private_bytes(seed)
        raw = self._key.public_key().public_bytes(Encoding.Raw, PublicFormat.Raw)
        self.public_raw = raw
        self.key_id = f"att-{region}-{hashlib.sha256(raw).hexdigest()[:12]}"

    def sign(self, payload: dict) -> str:
        return base64.b64encode(self._key.sign(canonical(payload))).decode()

    def jwk(self) -> dict:
        return {"kty": "OKP", "crv": "Ed25519", "alg": "EdDSA", "use": "sig", "kid": self.key_id,
                "x": base64.urlsafe_b64encode(self.public_raw).decode().rstrip("=")}


def verify(public_raw: bytes, payload: dict, signature_b64: str) -> bool:
    try:
        Ed25519PublicKey.from_public_bytes(public_raw).verify(base64.b64decode(signature_b64), canonical(payload))
        return True
    except Exception:  # noqa: BLE001 - InvalidSignature or malformed input: both mean "not valid"
        return False


@lru_cache
def _signer(seed_b64: str, jwt_secret: str, env: str, region: str) -> Signer:
    if seed_b64:
        seed = base64.b64decode(seed_b64)
        if len(seed) != 32:
            raise RuntimeError("CERT_SIGNING_KEY must be base64 of a 32-byte Ed25519 seed")
    elif env in ("local", "test"):
        seed = hashlib.sha256(b"attestra-cert-signing|" + jwt_secret.encode()).digest()
    else:
        raise RuntimeError("CERT_SIGNING_KEY is required outside local/test")
    return Signer(seed, region)


def get_signer(s: Settings) -> Signer:
    return _signer(s.cert_signing_key, s.jwt_secret, s.attestra_env, s.attestra_region)
