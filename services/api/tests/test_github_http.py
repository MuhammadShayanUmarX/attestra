"""HttpGitHub against a mocked GitHub: app JWT is RS256 and verifiable, tokens are cached, pages are followed."""
import asyncio

import httpx
import jwt
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa

from app.core.config import Settings
from app.modules.github.client import HttpGitHub


def test_http_client_tokens_and_paging():
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    pem = key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()).decode()
    calls: list[str] = []

    def handler(req: httpx.Request) -> httpx.Response:
        calls.append(f"{req.method} {req.url.path}?{req.url.query.decode()}")
        tok = req.headers["Authorization"][7:]
        if req.url.path.startswith("/app/"):
            claims = jwt.decode(tok, key.public_key(), algorithms=["RS256"])
            assert claims["iss"] == "42"
        if req.url.path == "/app/installations/7/access_tokens":
            return httpx.Response(201, json={"token": "ghs_x", "expires_at": "2099-01-01T00:00:00Z"})
        if req.url.path == "/app/installations/7":
            return httpx.Response(200, json={"id": 7, "account": {"login": "acme", "type": "Organization"}, "repository_selection": "all"})
        if req.url.path == "/installation/repositories":
            assert tok == "ghs_x"
            page = int(req.url.params["page"])
            repos = [{"id": i, "full_name": f"acme/r{i}", "default_branch": "main"} for i in range((page - 1) * 100, min(page * 100, 150))]
            return httpx.Response(200, json={"total_count": 150, "repositories": repos})
        return httpx.Response(404)

    s = Settings(jwt_secret="x" * 32, github_app_id="42", github_private_key=pem.replace("\n", "\n"))
    gh = HttpGitHub(s)
    gh.http = httpx.AsyncClient(base_url="https://api.github.test", transport=httpx.MockTransport(handler))

    async def run():
        info = await gh.get_installation(7)
        assert info == {"id": 7, "account_login": "acme", "account_type": "Organization", "repository_selection": "all"}
        assert len(await gh.list_repos(7)) == 150
        await gh.list_repos(7)
        await gh.http.aclose()

    asyncio.run(run())
    assert sum("access_tokens" in c for c in calls) == 1  # cached across calls
    assert sum("/installation/repositories" in c for c in calls) == 4  # 2 pages x 2 calls
