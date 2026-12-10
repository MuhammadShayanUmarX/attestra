"""Cartographer (agent 01): maps the repository so later agents know where to look.

The probe runs inside the sandbox and writes /work/.attestra/map.json. The host treats that file as untrusted:
size-capped, schema-validated, and stored per audit in `repo_maps`.
"""
from __future__ import annotations

import shutil
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from app.domain.models import utcnow
from app.runner.sandbox import SandboxError

PROBE = Path(__file__).with_name("probe.py")
MAX_MAP_BYTES = 4 * 1024 * 1024


class _M(BaseModel):
    model_config = ConfigDict(extra="ignore")


class Route(_M):
    method: str = Field(max_length=10)
    path: str = Field(max_length=500)
    file: str = Field(max_length=500)
    line: int = Field(ge=1)
    handler: str = Field("", max_length=200)
    auth: Literal["present", "absent", "unknown"]
    guards: list[str] = Field(default_factory=list, max_length=10)
    tags: list[str] = Field(default_factory=list, max_length=10)


class LangStat(_M):
    files: int = Field(ge=0)
    lines: int = Field(ge=0)


class Tests(_M):
    files: int = Field(ge=0)
    frameworks: list[str] = Field(default_factory=list)
    command: str | None = None


class RepoMap(_M):
    version: Literal[1]
    files: int = Field(ge=0)
    languages: dict[str, LangStat]
    manifests: list[str]
    frameworks: list[str]
    tests: Tests
    entry_points: list[str] = Field(max_length=50)
    routes: list[Route] = Field(max_length=2000)
    routes_truncated: bool
    flows: dict[str, list[int]]
    secret_files: list[str] = Field(max_length=200)

    def summary(self) -> str:
        """One line for the timeline, e.g. '412 files · 41 routes · 2 payment flows'."""
        pay = len(self.flows.get("payments", []))
        parts = [f"{self.files} files", f"{len(self.routes)} route{'s' * (len(self.routes) != 1)}"]
        if pay:
            parts.append(f"{pay} payment route{'s' * (pay != 1)}")
        unguarded = sum(1 for r in self.routes if r.auth == "absent")
        if unguarded:
            parts.append(f"{unguarded} without an auth guard")
        return " · ".join(parts)


async def cartographer(ctx) -> None:
    await ctx.step("cartographer", "running")
    tools = ctx.repo_path.parent / ".attestra"
    tools.mkdir(exist_ok=True)
    tools.chmod(0o777)
    shutil.copy(PROBE, tools / "probe.py")
    out = tools / "map.json"
    r = await ctx.sandbox.exec(["python", "-I", "/work/.attestra/probe.py", "/work/repo", "/work/.attestra/map.json"], timeout_s=180)
    if not r.ok:
        raise SandboxError(f"cartographer probe failed ({'timeout' if r.timed_out else r.exit_code}): {r.stderr[-300:]}")
    if not out.is_file() or out.stat().st_size > MAX_MAP_BYTES:
        raise SandboxError("cartographer produced no map or an oversized map")
    try:
        repo_map = RepoMap.model_validate_json(out.read_bytes())
    except ValidationError as e:
        raise SandboxError(f"cartographer map failed validation: {e.error_count()} errors") from None

    summary = repo_map.summary()
    await ctx.db.repo_maps.replace_one(
        {"_id": ctx.audit["_id"]},
        {"_id": ctx.audit["_id"], "tenant_id": ctx.audit["tenant_id"], "project_id": ctx.audit["project_id"],
         "commit_sha": ctx.commit_sha, "map": repo_map.model_dump(), "created_at": utcnow()},
        upsert=True)
    ctx.results["cartographer"] = {
        "files": repo_map.files, "routes": len(repo_map.routes),
        "languages": {k: v.lines for k, v in repo_map.languages.items()},
        "frameworks": repo_map.frameworks, "test_command": repo_map.tests.command,
        "flows": {k: len(v) for k, v in repo_map.flows.items()},
        "unguarded_routes": sum(1 for r in repo_map.routes if r.auth == "absent"),
        "secret_files": len(repo_map.secret_files),
    }
    ctx.repo_map = repo_map
    await ctx.emit("cartographer", summary, None)
    await ctx.step("cartographer", "done", summary)
