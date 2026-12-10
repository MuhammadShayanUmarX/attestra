from functools import lru_cache
from typing import Literal

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=(".env", "../../.env"), extra="ignore")

    attestra_env: Literal["local", "test", "dev", "staging", "prod"] = "local"
    attestra_region: Literal["eu", "us", "in"] = "eu"
    mongo_uri: str = "mongodb://localhost:27018/?replicaSet=rs0&directConnection=true"
    mongo_db: str = "attestra"
    redis_url: str = "redis://localhost:6379/0"
    jwt_secret: str = Field(min_length=32)
    jwt_issuer: str = "attestra"
    cors_origins: list[str] = ["http://localhost:5173"]

    # credits per audit depth (pricing lives server-side only: threat T9)
    credits_quick: int = 1
    credits_full: int = 2
    # model spend caps in USD cents (docs/architecture/04-agent-graph.md)
    cap_quick_usd_minor: int = 150
    cap_full_usd_minor: int = 600

    # GitHub App (docs/architecture/07-security.md: read-only contents + metadata, tokens per action)
    github_app_id: str = ""
    github_app_slug: str = "attestra"
    github_private_key: str = ""          # PEM; literal "\\n" sequences are accepted
    github_webhook_secret: str = ""
    github_api_url: str = "https://api.github.com"
    # Local only: with no app configured, a fake GitHub with sample repos keeps the flow demoable.
    github_fake: bool = False
    # website scans: allow private/loopback targets (local demo only; never in staging/prod)
    sites_allow_private: bool = False
    app_url: str = "http://localhost:5173"
    api_url: str = "http://localhost:8000"  # public API origin, used in badge links

    # Encrypts customer model API keys at rest (Fernet, base64 32 bytes). Required outside local/test;
    # production replaces this with a KMS data key (ADR-0012).
    secrets_key: str | None = None
    # certificates (ADR-0009): base64 of a 32-byte Ed25519 seed. Required outside local/test.
    cert_signing_key: str = ""

    # Sandbox runner (ADR-0006). runtime=runsc in production.
    sandbox_image: str = "attestra/sandbox:dev"   # infra/sandbox/Dockerfile
    sandbox_runtime: str | None = None
    sandbox_cpus: float = 2.0
    sandbox_memory_mb: int = 2048
    max_repo_mb: int = 500
    audit_timeout_quick_s: int = 15 * 60
    audit_timeout_full_s: int = 45 * 60


@lru_cache
def get_settings() -> Settings:
    return Settings()  # type: ignore[call-arg]
