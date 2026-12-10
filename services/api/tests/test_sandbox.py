"""The sandbox's security properties, checked against real Docker. Skipped when Docker or the image is missing."""
import asyncio
import shutil
import subprocess

import pytest

from app.runner import workspace
from app.runner.sandbox import DockerSandboxClient, SandboxSpec

IMAGE = "python:3.12-slim"


def _docker_ready() -> bool:
    if not shutil.which("docker"):
        return False
    r = subprocess.run(["docker", "image", "inspect", IMAGE], capture_output=True)
    return r.returncode == 0


pytestmark = pytest.mark.skipif(not _docker_ready(), reason=f"docker or {IMAGE} not available")


def run(coro):
    return asyncio.run(coro)


@pytest.fixture
def ws():
    path = workspace.create()
    (path / "repo").mkdir()
    (path / "repo" / "hello.py").write_text("print('hi from sandbox')\n")
    yield path
    workspace.remove(path)


def test_sandbox_isolation(ws):
    client = DockerSandboxClient(SandboxSpec(image=IMAGE, memory_mb=256, pids=64))

    async def go():
        async with client.open(ws, "test") as s:
            r = await s.exec(["python", "repo/hello.py"])
            assert r.ok and r.stdout.strip() == "hi from sandbox"
            # non-root
            assert (await s.exec(["id", "-u"])).stdout.strip() == "10001"
            # no network at all: only loopback exists
            net = await s.exec(["python", "-c",
                                "import socket; socket.create_connection(('1.1.1.1', 443), timeout=3)"])
            assert not net.ok and ("unreachable" in net.stderr.lower() or "errno" in net.stderr.lower())
            # root filesystem is read-only; /tmp and /work are writable
            assert not (await s.exec(["sh", "-c", "touch /etc/pwned"])).ok
            assert (await s.exec(["sh", "-c", "touch /tmp/ok && touch /work/ok"])).ok
            # no capabilities (CapEff all zero)
            caps = await s.exec(["sh", "-c", "grep CapEff /proc/self/status"])
            assert caps.stdout.split()[1] == "0000000000000000"
            # time limit kills the process
            t = await s.exec(["sleep", "30"], timeout_s=2)
            assert t.timed_out and t.duration_s < 15
            # output is capped
            big = await s.exec(["python", "-c", "print('x' * 200000)"])
            assert big.truncated and len(big.stdout) == 64 * 1024
            return s.name
        
    name = run(go())
    # container is gone afterwards
    assert subprocess.run(["docker", "inspect", name], capture_output=True).returncode != 0


def test_fork_bomb_is_contained(ws):
    client = DockerSandboxClient(SandboxSpec(image=IMAGE, memory_mb=256, pids=64))

    async def go():
        async with client.open(ws, "test") as s:
            r = await s.exec(["python", "-c",
                              "import os\nfor _ in range(500):\n  try: os.fork()\n  except OSError: print('limited'); break"],
                             timeout_s=20)
            assert "limited" in r.stdout
    run(go())


def test_cartographer_runs_inside_real_sandbox():
    """The probe works under the real constraints: read-only root, uid 10001, no network, isolated python (-I)."""
    from types import SimpleNamespace

    from app.runner.agents.cartographer import cartographer

    ws = workspace.create()
    try:
        run(workspace.copy_fixture(ws))
        client = DockerSandboxClient(SandboxSpec(image=IMAGE, memory_mb=256, pids=64))
        steps, events = [], []

        class DB:
            class repo_maps:
                @staticmethod
                async def replace_one(*a, **k):
                    steps.append("stored")

        async def go():
            async with client.open(ws, "test") as s:
                ctx = SimpleNamespace(repo_path=ws / "repo", sandbox=s, results={}, commit_sha="0" * 40, db=DB,
                                      audit={"_id": "aud_x", "tenant_id": "t", "project_id": "p"},
                                      step=lambda *a, **k: _noop(steps, a), emit=lambda *a: _noop(events, a), repo_map=None)
                await cartographer(ctx)
                return ctx

        ctx = run(go())
        assert ctx.results["cartographer"]["routes"] == 1
        assert ctx.repo_map.routes[0].auth == "absent"
        assert "stored" in steps
    finally:
        workspace.remove(ws)


async def _noop(sink, args):
    sink.append(args)
