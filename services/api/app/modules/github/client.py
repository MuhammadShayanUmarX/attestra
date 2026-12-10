"""GitHub App access.

The app holds read-only `contents` + `metadata` permissions. We never store installation tokens:
each action mints one (valid 1 h), cached in memory until 60 s before expiry (threat T3).
"""
from __future__ import annotations

import time
from datetime import datetime
from typing import Protocol

import httpx
import jwt

from app.core.config import Settings
from app.core.errors import AppError


class GitHub(Protocol):
    async def get_installation(self, installation_id: int) -> dict: ...
    async def list_repos(self, installation_id: int) -> list[dict]: ...
    async def clone_token(self, installation_id: int) -> str | None: ...


def _repo(r: dict) -> dict:
    return {"id": r["id"], "full_name": r["full_name"], "default_branch": r.get("default_branch") or "main",
            "private": bool(r.get("private")), "language": r.get("language"), "pushed_at": r.get("pushed_at")}


def sample_repo(id: int, full_name: str, branch: str = "main", private: bool = True, language: str | None = None) -> dict:
    return _repo({"id": id, "full_name": full_name, "default_branch": branch, "private": private, "language": language})


class HttpGitHub:
    def __init__(self, s: Settings):
        if not (s.github_app_id and s.github_private_key):
            raise RuntimeError("GITHUB_APP_ID and GITHUB_PRIVATE_KEY are required")
        self.app_id = s.github_app_id
        self.key = s.github_private_key.replace("\\n", "\n")
        self.http = httpx.AsyncClient(base_url=s.github_api_url, timeout=15,
                                      headers={"Accept": "application/vnd.github+json", "X-GitHub-Api-Version": "2022-11-28"})
        self._tokens: dict[int, tuple[str, float]] = {}

    def _app_jwt(self) -> str:
        now = int(time.time())
        return jwt.encode({"iat": now - 60, "exp": now + 540, "iss": self.app_id}, self.key, algorithm="RS256")

    async def _call(self, method: str, url: str, token: str, **kw) -> httpx.Response:
        try:
            r = await self.http.request(method, url, headers={"Authorization": f"Bearer {token}"}, **kw)
        except httpx.HTTPError:
            raise AppError(502, "github_unavailable", "GitHub could not be reached") from None
        if r.status_code == 404:
            raise AppError(404, "not_found", "installation not found on GitHub")
        if r.status_code >= 400:
            raise AppError(502, "github_error", "GitHub rejected the request", {"status": r.status_code})
        return r

    async def _token(self, installation_id: int) -> str:
        hit = self._tokens.get(installation_id)
        if hit and hit[1] > time.time() + 60:
            return hit[0]
        r = await self._call("POST", f"/app/installations/{installation_id}/access_tokens", self._app_jwt())
        body = r.json()
        exp = datetime.fromisoformat(body["expires_at"].replace("Z", "+00:00")).timestamp()
        self._tokens[installation_id] = (body["token"], exp)
        return body["token"]

    async def clone_token(self, installation_id: int) -> str | None:
        return await self._token(installation_id)

    async def get_installation(self, installation_id: int) -> dict:
        b = (await self._call("GET", f"/app/installations/{installation_id}", self._app_jwt())).json()
        return {"id": b["id"], "account_login": b["account"]["login"], "account_type": b["account"]["type"],
                "repository_selection": b.get("repository_selection", "selected")}

    async def list_repos(self, installation_id: int) -> list[dict]:
        token, out, page = await self._token(installation_id), [], 1
        while page <= 10:  # 1,000 repos is plenty for one agency account
            b = (await self._call("GET", "/installation/repositories", token, params={"per_page": 100, "page": page})).json()
            out += [_repo(r) for r in b["repositories"]]
            if len(out) >= b["total_count"]:
                break
            page += 1
        return out


class FakeGitHub:
    """Deterministic stand-in for local development and tests. Never used in dev/staging/prod."""

    def __init__(self, repos: dict[int, list[dict]] | None = None, accounts: dict[int, str] | None = None):
        self.repos = repos if repos is not None else {
            1000001: [sample_repo(11, "northwind-studio/harbor-payments", "main", True, "TypeScript"),
                      sample_repo(12, "northwind-studio/kitebase-api", "main", True, "Python"),
                      sample_repo(13, "northwind-studio/medly-portal", "develop", True, "TypeScript"),
                      sample_repo(14, "northwind-studio/oakline-admin", "main", False, "JavaScript")]}
        self.accounts = accounts or {1000001: "northwind-studio"}

    async def get_installation(self, installation_id: int) -> dict:
        if installation_id not in self.repos:
            raise AppError(404, "not_found", "installation not found on GitHub")
        return {"id": installation_id, "account_login": self.accounts.get(installation_id, f"org-{installation_id}"),
                "account_type": "Organization", "repository_selection": "selected"}

    async def list_repos(self, installation_id: int) -> list[dict]:
        return list(self.repos.get(installation_id, []))

    async def clone_token(self, installation_id: int) -> str | None:
        return None  # signals "use the local fixture" to the runner


_gh: GitHub | None = None


def set_github(gh: GitHub | None) -> None:
    global _gh
    _gh = gh


def has_github() -> bool:
    return _gh is not None


def get_github() -> GitHub:
    if _gh is None:
        raise AppError(503, "github_not_configured", "the GitHub App is not configured on this server")
    return _gh
