"""SandboxClient (ADR-0006): one disposable container per audit.

Locally this is Docker with runc; production sets SANDBOX_RUNTIME=runsc (gVisor) on a tainted node pool.
Every container gets the same hardening regardless of runtime:
  no network · read-only root · all capabilities dropped · no-new-privileges · non-root uid
  · CPU / memory / pid limits · /tmp as a small tmpfs · nothing mounted except the workspace.
The workspace holds code only; no credentials ever enter the sandbox (threat T3).
"""
from __future__ import annotations

import asyncio
import contextlib
import secrets
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Protocol

MAX_OUTPUT = 64 * 1024  # bytes kept per stream; the rest is dropped and flagged


class SandboxError(Exception):
    """The sandbox could not be created or used (infrastructure, not the customer's code)."""


@dataclass(frozen=True)
class SandboxSpec:
    image: str = "python:3.12-slim"
    cpus: float = 2.0
    memory_mb: int = 2048
    pids: int = 512
    tmp_mb: int = 256
    runtime: str | None = None          # "runsc" in production
    user: str = "10001:10001"


@dataclass
class ExecResult:
    exit_code: int
    stdout: str
    stderr: str
    duration_s: float
    timed_out: bool = False
    truncated: bool = False

    @property
    def ok(self) -> bool:
        return self.exit_code == 0 and not self.timed_out


class Sandbox(Protocol):
    async def exec(self, cmd: list[str], timeout_s: float = 120) -> ExecResult: ...


class SandboxClient(Protocol):
    def open(self, workspace: Path, label: str, network: bool = False) -> contextlib.AbstractAsyncContextManager[Sandbox]: ...


def _clip(b: bytes) -> tuple[str, bool]:
    return b[:MAX_OUTPUT].decode("utf-8", "replace"), len(b) > MAX_OUTPUT


async def _run(*args: str, timeout_s: float) -> tuple[int, bytes, bytes, bool]:
    proc = await asyncio.create_subprocess_exec(*args, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE)
    try:
        out, err = await asyncio.wait_for(proc.communicate(), timeout_s)
        return proc.returncode or 0, out, err, False
    except TimeoutError:
        proc.kill()
        out, err = await proc.communicate()
        return 124, out, err, True


@dataclass
class DockerSandbox:
    name: str
    docker: str = "docker"
    _dead: bool = field(default=False, repr=False)

    async def exec(self, cmd: list[str], timeout_s: float = 120) -> ExecResult:
        start = time.monotonic()
        # `timeout` inside the container kills the process tree; the outer wait is a backstop.
        code, out, err, outer_timeout = await _run(
            self.docker, "exec", self.name, "timeout", "-s", "KILL", str(int(timeout_s)), *cmd, timeout_s=timeout_s + 15)
        so, t1 = _clip(out)
        se, t2 = _clip(err)
        timed_out = outer_timeout or code in (124, 137)
        return ExecResult(code, so, se, round(time.monotonic() - start, 3), timed_out, t1 or t2)


class DockerSandboxClient:
    def __init__(self, spec: SandboxSpec | None = None, docker: str = "docker"):
        self.spec = spec or SandboxSpec()
        self.docker = docker

    def run_args(self, name: str, workspace: Path, label: str, network: bool = False) -> list[str]:
        s = self.spec
        args = [self.docker, "run", "-d", "--rm", "--name", name,
                "--network", "bridge" if network else "none", "--read-only", "--cap-drop", "ALL", "--security-opt", "no-new-privileges",
                "--pids-limit", str(s.pids), "--memory", f"{s.memory_mb}m", "--memory-swap", f"{s.memory_mb}m",
                "--cpus", str(s.cpus), "--user", s.user,
                "--tmpfs", f"/tmp:rw,nosuid,nodev,size={s.tmp_mb}m",
                "-e", "HOME=/tmp", "-e", "PYTHONDONTWRITEBYTECODE=1",
                "-v", f"{workspace.resolve()}:/work:rw", "-w", "/work",
                "--label", "attestra.sandbox=1", "--label", f"attestra.ref={label}"]
        if s.runtime:
            args += ["--runtime", s.runtime]
        return [*args, s.image, "sleep", "infinity"]

    @contextlib.asynccontextmanager
    async def open(self, workspace: Path, label: str, network: bool = False):
        name = f"att-sbx-{secrets.token_hex(6)}"
        code, _, err, _ = await _run(*self.run_args(name, workspace, label, network), timeout_s=120)
        if code != 0:
            raise SandboxError(f"sandbox failed to start: {err.decode('utf-8', 'replace')[:300]}")
        try:
            yield DockerSandbox(name, self.docker)
        finally:
            await _run(self.docker, "rm", "-f", name, timeout_s=60)

    async def reap(self) -> int:
        """Remove sandboxes left behind by a crashed worker."""
        code, out, _, _ = await _run(self.docker, "ps", "-aq", "--filter", "label=attestra.sandbox=1", timeout_s=30)
        ids = out.decode().split()
        if code == 0 and ids:
            await _run(self.docker, "rm", "-f", *ids, timeout_s=60)
        return len(ids) if code == 0 else 0
