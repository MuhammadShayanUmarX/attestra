"""Model providers a workspace can bring its own key for (BYOK, ADR-0012).

Validation makes one cheap, read-only call (list models) with the key. It never sends code or prompts.
"""
from __future__ import annotations

import ipaddress
import socket
from dataclasses import dataclass
from typing import Protocol
from urllib.parse import urlparse

import httpx

from app.core.errors import AppError


@dataclass(frozen=True)
class Provider:
    id: str
    name: str
    needs_key: bool = True
    needs_base_url: bool = False
    key_hint: str = ""
    docs: str = ""


PROVIDERS: dict[str, Provider] = {p.id: p for p in [
    Provider("anthropic", "Anthropic", key_hint="sk-ant-…", docs="https://console.anthropic.com/settings/keys"),
    Provider("openai", "OpenAI", key_hint="sk-…", docs="https://platform.openai.com/api-keys"),
    Provider("google", "Google Gemini", key_hint="AIza…", docs="https://aistudio.google.com/app/apikey"),
    Provider("mistral", "Mistral", docs="https://console.mistral.ai/api-keys"),
    Provider("openrouter", "OpenRouter", key_hint="sk-or-…", docs="https://openrouter.ai/keys"),
    Provider("openai_compatible", "Self-hosted (OpenAI-compatible)", needs_key=False, needs_base_url=True,
             docs="https://docs.vllm.ai/en/latest/serving/openai_compatible_server.html"),
]}


class KeyValidator(Protocol):
    async def validate(self, provider: str, api_key: str | None, base_url: str | None) -> list[str]: ...


def check_base_url(url: str, allow_private: bool) -> str:
    """Self-hosted endpoints: https only and no private/loopback targets outside local (SSRF guard, threat T7)."""
    u = urlparse(url)
    if u.scheme not in ("https", "http") or not u.hostname:
        raise AppError(422, "invalid_base_url", "enter a full URL such as https://llm.example.com/v1")
    if allow_private:
        return url.rstrip("/")
    if u.scheme != "https":
        raise AppError(422, "invalid_base_url", "self-hosted endpoints must use https")
    try:
        addrs = {ai[4][0] for ai in socket.getaddrinfo(u.hostname, u.port or 443)}
    except socket.gaierror:
        raise AppError(422, "invalid_base_url", "this host name does not resolve") from None
    for a in addrs:
        ip = ipaddress.ip_address(a)
        if ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_reserved or ip.is_multicast:
            raise AppError(422, "invalid_base_url", "private or internal addresses are not allowed")
    return url.rstrip("/")


class HttpKeyValidator:
    def __init__(self, timeout: float = 10):
        self.timeout = timeout

    async def validate(self, provider: str, api_key: str | None, base_url: str | None) -> list[str]:
        headers: dict[str, str] = {}
        params: dict[str, str] = {}
        if provider == "anthropic":
            url, headers = "https://api.anthropic.com/v1/models?limit=100", {"x-api-key": api_key or "", "anthropic-version": "2023-06-01"}
        elif provider == "openai":
            url, headers = "https://api.openai.com/v1/models", {"Authorization": f"Bearer {api_key}"}
        elif provider == "google":
            url, headers = "https://generativelanguage.googleapis.com/v1beta/models", {"x-goog-api-key": api_key or ""}
            params = {"pageSize": "200"}
        elif provider == "mistral":
            url, headers = "https://api.mistral.ai/v1/models", {"Authorization": f"Bearer {api_key}"}
        elif provider == "openrouter":
            url, headers = "https://openrouter.ai/api/v1/models", {"Authorization": f"Bearer {api_key}"}
        elif provider == "openai_compatible":
            url = f"{base_url}/models"
            if api_key:
                headers = {"Authorization": f"Bearer {api_key}"}
        else:
            raise AppError(422, "unknown_provider", "unknown provider")
        try:
            async with httpx.AsyncClient(timeout=self.timeout, follow_redirects=False) as c:
                r = await c.get(url, headers=headers, params=params)
        except httpx.HTTPError:
            raise AppError(422, "provider_unreachable", f"could not reach {PROVIDERS[provider].name}") from None
        if r.status_code in (401, 403):
            raise AppError(422, "invalid_api_key", f"{PROVIDERS[provider].name} rejected this key")
        if r.status_code >= 400:
            raise AppError(422, "provider_error", f"{PROVIDERS[provider].name} returned an error ({r.status_code})")
        try:
            body = r.json()
        except ValueError:
            raise AppError(422, "provider_error", "unexpected response from the provider") from None
        if provider == "google":
            ids = [m["name"].removeprefix("models/") for m in body.get("models", [])
                   if "generateContent" in m.get("supportedGenerationMethods", [])]
        else:
            ids = [m.get("id", "") for m in body.get("data", []) if isinstance(m, dict)]
        if provider == "openrouter" and api_key:
            # /models is public on OpenRouter; confirm the key itself
            async with httpx.AsyncClient(timeout=self.timeout) as c:
                k = await c.get("https://openrouter.ai/api/v1/key", headers=headers)
            if k.status_code in (401, 403):
                raise AppError(422, "invalid_api_key", "OpenRouter rejected this key")
        return sorted({i for i in ids if i})[:500]


class FakeKeyValidator:
    """Tests and local demos: keys starting with 'bad' are rejected; everything else lists two models."""

    def __init__(self):
        self.calls: list[tuple[str, str | None, str | None]] = []

    async def validate(self, provider: str, api_key: str | None, base_url: str | None) -> list[str]:
        self.calls.append((provider, api_key, base_url))
        if api_key and api_key.startswith("bad"):
            raise AppError(422, "invalid_api_key", f"{PROVIDERS[provider].name} rejected this key")
        return [f"{provider}-large", f"{provider}-small"]


_validator: KeyValidator | None = None


def set_validator(v: KeyValidator | None) -> None:
    global _validator
    _validator = v


def get_validator() -> KeyValidator:
    global _validator
    if _validator is None:
        _validator = HttpKeyValidator()
    return _validator
