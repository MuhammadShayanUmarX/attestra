"""One adapter per provider family, against mocked HTTP. No real calls."""
import asyncio
import json

import httpx
import pytest

from app.modules.models.llm import HttpLLM, LLMError, parse_json

ANSWER = {"is_vulnerability": True, "confidence": 0.9}


def run(handler, conn, retries=2):
    calls = []

    def h(req: httpx.Request):
        calls.append(req)
        return handler(req, len(calls))
    client = HttpLLM(retries=retries, transport=httpx.MockTransport(h))
    client_sleep = asyncio.sleep

    async def go():
        import app.modules.models.llm as m
        m.asyncio.sleep = lambda *_: client_sleep(0)  # no real back-off waits in tests
        try:
            return await client.complete_json(conn, "SYS", "USER")
        finally:
            m.asyncio.sleep = client_sleep
    return asyncio.run(go()), calls


def test_anthropic_shape():
    def h(req, n):
        body = json.loads(req.content)
        assert str(req.url) == "https://api.anthropic.com/v1/messages"
        assert req.headers["x-api-key"] == "k" and body["system"] == "SYS" and body["messages"][0]["content"] == "USER"
        return httpx.Response(200, json={"content": [{"type": "text", "text": json.dumps(ANSWER)}],
                                         "usage": {"input_tokens": 10, "output_tokens": 3}})
    (out, usage), _ = run(h, {"provider": "anthropic", "model": "m", "api_key": "k"})
    assert out == ANSWER and (usage.input_tokens, usage.output_tokens) == (10, 3)


@pytest.mark.parametrize("provider,url", [("openai", "https://api.openai.com/v1/chat/completions"),
                                          ("mistral", "https://api.mistral.ai/v1/chat/completions"),
                                          ("openrouter", "https://openrouter.ai/api/v1/chat/completions")])
def test_openai_style_shape(provider, url):
    def h(req, n):
        body = json.loads(req.content)
        assert str(req.url) == url and req.headers["authorization"] == "Bearer k"
        assert body["messages"][0] == {"role": "system", "content": "SYS"} and body["response_format"] == {"type": "json_object"}
        return httpx.Response(200, json={"choices": [{"message": {"content": "```json\n" + json.dumps(ANSWER) + "\n```"}}],
                                         "usage": {"prompt_tokens": 7, "completion_tokens": 2}})
    (out, usage), _ = run(h, {"provider": provider, "model": "m", "api_key": "k"})
    assert out == ANSWER and usage.input_tokens == 7


def test_self_hosted_has_no_json_mode_and_optional_key():
    def h(req, n):
        assert str(req.url) == "http://127.0.0.1:9911/v1/chat/completions" and "authorization" not in req.headers
        assert "response_format" not in json.loads(req.content)
        return httpx.Response(200, json={"choices": [{"message": {"content": "Sure! " + json.dumps(ANSWER)}}]})
    (out, _), _ = run(h, {"provider": "openai_compatible", "model": "qwen", "api_key": None, "base_url": "http://127.0.0.1:9911/v1"})
    assert out == ANSWER


def test_google_shape():
    def h(req, n):
        assert str(req.url).endswith("/models/gemini-x:generateContent") and req.headers["x-goog-api-key"] == "k"
        return httpx.Response(200, json={"candidates": [{"content": {"parts": [{"text": json.dumps(ANSWER)}]}}],
                                         "usageMetadata": {"promptTokenCount": 5, "candidatesTokenCount": 1}})
    (out, usage), _ = run(h, {"provider": "google", "model": "gemini-x", "api_key": "k"})
    assert out == ANSWER and usage.output_tokens == 1


def test_rejected_key_is_not_retried():
    with pytest.raises(LLMError) as e:
        run(lambda req, n: httpx.Response(401, json={}), {"provider": "openai", "model": "m", "api_key": "k"})
    assert e.value.code == "model_key_invalid"


def test_rate_limit_retries_then_succeeds():
    def h(req, n):
        if n < 3:
            return httpx.Response(429, headers={"retry-after": "0"})
        return httpx.Response(200, json={"choices": [{"message": {"content": json.dumps(ANSWER)}}]})
    (out, _), calls = run(h, {"provider": "openai", "model": "m", "api_key": "k"})
    assert out == ANSWER and len(calls) == 3


def test_rate_limit_gives_up():
    with pytest.raises(LLMError) as e:
        run(lambda req, n: httpx.Response(429, headers={"retry-after": "0"}),
            {"provider": "openai", "model": "m", "api_key": "k"}, retries=1)
    assert e.value.code == "model_rate_limited"


def test_parse_json_rejects_non_objects():
    for bad in ["no json here", "[1, 2]", "{broken"]:
        with pytest.raises(LLMError):
            parse_json(bad)
