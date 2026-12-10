"""Model calls with the workspace's own key (BYOK, ADR-0012). One small adapter per provider family.

Returns parsed JSON plus token usage. Never logs prompts, responses or keys.
"""
from __future__ import annotations

import asyncio
import json
import re
from dataclasses import dataclass
from typing import Protocol

import httpx

OPENAI_STYLE = {"openai": "https://api.openai.com/v1", "mistral": "https://api.mistral.ai/v1",
                "openrouter": "https://openrouter.ai/api/v1"}


class LLMError(Exception):
    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code, self.message = code, message


@dataclass
class Usage:
    input_tokens: int = 0
    output_tokens: int = 0

    def add(self, other: Usage) -> None:
        self.input_tokens += other.input_tokens
        self.output_tokens += other.output_tokens


class LLMClient(Protocol):
    async def complete_json(self, conn: dict, system: str, user: str, max_tokens: int = 800) -> tuple[dict, Usage]: ...


def parse_json(text: str) -> dict:
    """Models sometimes wrap JSON in prose or fences; take the outermost object."""
    t = re.sub(r"^```(?:json)?\s*|\s*```$", "", text.strip())
    try:
        v = json.loads(t)
    except ValueError:
        a, b = t.find("{"), t.rfind("}")
        if a < 0 or b <= a:
            raise LLMError("model_bad_output", "the model did not return JSON") from None
        try:
            v = json.loads(t[a:b + 1])
        except ValueError:
            raise LLMError("model_bad_output", "the model did not return valid JSON") from None
    if not isinstance(v, dict):
        raise LLMError("model_bad_output", "the model returned JSON that is not an object")
    return v


class HttpLLM:
    def __init__(self, timeout: float = 90, retries: int = 2, transport: httpx.AsyncBaseTransport | None = None):
        self.timeout, self.retries, self.transport = timeout, retries, transport

    def _request(self, conn: dict, system: str, user: str, max_tokens: int) -> tuple[str, dict, dict]:
        p, model, key = conn["provider"], conn["model"], conn.get("api_key")
        if p == "anthropic":
            return ("https://api.anthropic.com/v1/messages",
                    {"x-api-key": key or "", "anthropic-version": "2023-06-01"},
                    {"model": model, "max_tokens": max_tokens, "temperature": 0, "system": system,
                     "messages": [{"role": "user", "content": user}]})
        if p == "google":
            return (f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent",
                    {"x-goog-api-key": key or ""},
                    {"systemInstruction": {"parts": [{"text": system}]},
                     "contents": [{"role": "user", "parts": [{"text": user}]}],
                     "generationConfig": {"maxOutputTokens": max_tokens, "temperature": 0, "responseMimeType": "application/json"}})
        base = OPENAI_STYLE.get(p) or (conn.get("base_url") if p == "openai_compatible" else None)
        if not base:
            raise LLMError("model_not_supported", f"unsupported provider {p}")
        body: dict = {"model": model, "max_tokens": max_tokens, "temperature": 0,
                      "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}]}
        if p != "openai_compatible":
            body["response_format"] = {"type": "json_object"}
        return f"{base}/chat/completions", ({"Authorization": f"Bearer {key}"} if key else {}), body

    @staticmethod
    def _extract(p: str, b: dict) -> tuple[str, Usage]:
        if p == "anthropic":
            text = "".join(c.get("text", "") for c in b.get("content", []) if c.get("type") == "text")
            u = b.get("usage", {})
            return text, Usage(u.get("input_tokens", 0), u.get("output_tokens", 0))
        if p == "google":
            parts = (b.get("candidates") or [{}])[0].get("content", {}).get("parts", [])
            u = b.get("usageMetadata", {})
            return "".join(x.get("text", "") for x in parts), Usage(u.get("promptTokenCount", 0), u.get("candidatesTokenCount", 0))
        u = b.get("usage") or {}
        text = (b.get("choices") or [{}])[0].get("message", {}).get("content") or ""
        return text, Usage(u.get("prompt_tokens", 0), u.get("completion_tokens", 0))

    async def complete_json(self, conn: dict, system: str, user: str, max_tokens: int = 800) -> tuple[dict, Usage]:
        url, headers, body = self._request(conn, system, user, max_tokens)
        async with httpx.AsyncClient(timeout=self.timeout, transport=self.transport) as c:
            for attempt in range(self.retries + 1):
                try:
                    r = await c.post(url, headers=headers, json=body)
                except httpx.HTTPError:
                    if attempt < self.retries:
                        await asyncio.sleep(2 ** attempt)
                        continue
                    raise LLMError("model_unreachable", "the model provider could not be reached") from None
                if r.status_code in (401, 403):
                    raise LLMError("model_key_invalid", "the model provider rejected the workspace key")
                if r.status_code in (429, 500, 502, 503, 504, 529) and attempt < self.retries:
                    await asyncio.sleep(float(r.headers.get("retry-after", 2 ** (attempt + 1))))
                    continue
                if r.status_code == 429:
                    raise LLMError("model_rate_limited", "the model provider is rate limiting this key")
                if r.status_code >= 400:
                    raise LLMError("model_error", f"the model provider returned {r.status_code}")
                text, usage = self._extract(conn["provider"], r.json())
                return parse_json(text), usage
        raise LLMError("model_error", "no response")  # pragma: no cover


_llm: LLMClient | None = None


def set_llm(client: LLMClient | None) -> None:
    global _llm
    _llm = client


def get_llm() -> LLMClient:
    global _llm
    if _llm is None:
        _llm = HttpLLM()
    return _llm
