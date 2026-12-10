"""Per-audit workspace on the worker host: shallow clone in, guaranteed deletion out (NFR: code deleted after every audit)."""
from __future__ import annotations

import asyncio
import base64
import hashlib
import os
import shutil
import stat
import tempfile
from pathlib import Path

FIXTURE = Path(__file__).parent / "fixtures" / "sample-app"


class CloneError(Exception):
    pass


def create(root: Path | None = None) -> Path:
    path = Path(tempfile.mkdtemp(prefix="att-ws-", dir=root))
    path.chmod(0o777)  # sandbox runs as uid 10001; the dir is private to this worker host
    return path


def remove(path: Path) -> None:
    def _force(func, p, _exc):
        os.chmod(p, stat.S_IWRITE)  # git pack files are read-only on Windows
        func(p)
    if path.exists():
        shutil.rmtree(path, onexc=_force)


def size_mb(path: Path) -> float:
    return sum(f.stat().st_size for f in path.rglob("*") if f.is_file()) / 1_048_576


async def clone(full_name: str, branch: str, token: str | None, dest: Path, *, max_mb: int = 500,
                base_url: str = "https://github.com", timeout_s: float = 300) -> str:
    """Shallow clone `branch` into dest/repo and return the commit SHA.

    The token travels in a one-off header (`-c`), so it is never written to .git/config.
    """
    target = dest / "repo"
    args = ["git"]
    if token:
        basic = base64.b64encode(f"x-access-token:{token}".encode()).decode()
        args += ["-c", f"http.extraHeader=Authorization: Basic {basic}"]
    args += ["clone", "--depth", "1", "--single-branch", "--no-tags", "--branch", branch,
             f"{base_url}/{full_name}.git", str(target)]
    env = {**os.environ, "GIT_TERMINAL_PROMPT": "0", "GIT_LFS_SKIP_SMUDGE": "1"}
    proc = await asyncio.create_subprocess_exec(*args, env=env, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE)
    try:
        _, err = await asyncio.wait_for(proc.communicate(), timeout_s)
    except TimeoutError:
        proc.kill()
        await proc.communicate()
        raise CloneError("clone timed out") from None
    if proc.returncode != 0:
        msg = err.decode("utf-8", "replace")
        if token:
            msg = msg.replace(token, "***")
        raise CloneError(f"git clone failed: {msg.strip()[-300:]}")
    if size_mb(target) > max_mb:
        raise CloneError(f"repository is larger than {max_mb} MB")
    return await head_sha(target)


async def head_sha(repo: Path) -> str:
    proc = await asyncio.create_subprocess_exec("git", "-C", str(repo), "rev-parse", "HEAD", stdout=asyncio.subprocess.PIPE)
    out, _ = await proc.communicate()
    return out.decode().strip()


async def copy_fixture(dest: Path, full_name: str | None = None) -> str:
    """Local demo: stand in for a clone with a small sample app (GITHUB_FAKE only).

    A repo with its own folder under fixtures/ (named after the repo) uses it; others get the sample app.
    The "commit" is a hash of the fixture's files, so a changed fixture gets a new sha.
    """
    named = FIXTURE.parent / (full_name or "").split("/")[-1]
    src = named if full_name and named.is_dir() else FIXTURE
    target = dest / "repo"
    shutil.copytree(src, target, ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
    h = hashlib.sha1()
    for f in sorted(p for p in target.rglob("*") if p.is_file()):
        h.update(f.relative_to(target).as_posix().encode() + b"\0" + f.read_bytes())
    return h.hexdigest()
