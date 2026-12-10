"""Run an audit worker:  python -m app.runner"""
import asyncio
import logging
import signal

import redis.asyncio as redis

from app.core import db
from app.core.config import get_settings
from app.modules.github.client import FakeGitHub, HttpGitHub
from app.runner.sandbox import DockerSandboxClient, SandboxSpec
from app.runner.worker import RedisCancelFlags, Worker


async def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    s = get_settings()
    database = await db.connect(s.mongo_uri, s.mongo_db)
    # read timeout must exceed BRPOP's 5 s block, or idle waits raise
    r = redis.from_url(s.redis_url, socket_timeout=30, socket_connect_timeout=5, health_check_interval=30)
    if s.github_app_id:
        gh = HttpGitHub(s)
    elif s.github_fake and s.attestra_env == "local":
        gh = FakeGitHub()
    else:
        raise SystemExit("GitHub App not configured (GITHUB_APP_ID) and GITHUB_FAKE is off")
    sandboxes = DockerSandboxClient(SandboxSpec(image=s.sandbox_image, runtime=s.sandbox_runtime,
                                                cpus=s.sandbox_cpus, memory_mb=s.sandbox_memory_mb))
    await sandboxes.reap()
    worker = Worker(database, gh, sandboxes, RedisCancelFlags(r), max_repo_mb=s.max_repo_mb,
                    timeouts={"quick": s.audit_timeout_quick_s, "full": s.audit_timeout_full_s},
                    sites_allow_private=s.sites_allow_private and s.attestra_env in ("local", "test"))
    stop = asyncio.Event()
    for sig in (signal.SIGINT, signal.SIGTERM):
        try:
            asyncio.get_running_loop().add_signal_handler(sig, stop.set)
        except NotImplementedError:  # Windows: Ctrl+C raises KeyboardInterrupt instead
            pass
    logging.getLogger("attestra.runner").info("worker %s listening on audits:high, audits:low", worker.worker_id)
    try:
        await worker.run_forever(r, stop)
    finally:
        await r.aclose()
        await db.disconnect()


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        pass
