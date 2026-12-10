from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.core import db, errors
from app.core.auth import AnyMember
from app.core.config import get_settings
from app.modules.audits import credits
from app.modules.audits.queue import RedisQueue, has_queue, set_queue
from app.modules.audits.router import router as audits_router
from app.modules.certificates.router import public_router as certificates_public
from app.modules.certificates.router import router as certificates_router
from app.modules.clients.router import router as clients_router
from app.modules.findings.router import router as findings_router
from app.modules.github.client import FakeGitHub, HttpGitHub, has_github, set_github
from app.modules.github.router import hooks as github_hooks
from app.modules.github.router import router as github_router
from app.modules.models.router import router as models_router
from app.modules.projects.router import router as projects_router
from app.modules.sites.router import router as sites_router


@asynccontextmanager
async def lifespan(app: FastAPI):
    s = get_settings()
    await db.connect(s.mongo_uri, s.mongo_db)
    own_queue = None
    if not has_queue():             # tests inject a fake queue before startup
        own_queue = RedisQueue(s.redis_url)
        set_queue(own_queue)
    own_gh = None
    if not has_github():            # tests inject a fake before startup
        if s.github_app_id:
            own_gh = HttpGitHub(s)
            set_github(own_gh)
        elif s.github_fake and s.attestra_env == "local":
            set_github(FakeGitHub())
    yield
    if own_gh is not None:
        await own_gh.http.aclose()
    if own_queue is not None:
        await own_queue.close()
    await db.disconnect()


def create_app() -> FastAPI:
    s = get_settings()
    app = FastAPI(title="Attestra API", version="0.1.0", lifespan=lifespan,
                  docs_url="/docs" if s.attestra_env in ("local", "dev") else None)
    app.add_middleware(CORSMiddleware, allow_origins=s.cors_origins, allow_credentials=True,
                       allow_methods=["*"], allow_headers=["*"])
    errors.install(app)

    @app.get("/healthz", include_in_schema=False)
    async def healthz():
        await db.get_db().command("ping")
        return {"status": "ok", "region": s.attestra_region}

    @app.get("/v1/me", tags=["identity"])
    async def me(p: AnyMember):
        return {"user_id": p.user_id, "tenant_id": p.tenant_id, "role": p.role.value,
                "region": p.region, "credits": await credits.balance(db.get_db(), p.tenant_id),
                "model_configured": await db.get_db().model_keys.count_documents(
                    {"tenant_id": p.tenant_id, "is_default": True, "model": {"$ne": None}}, limit=1) > 0}

    app.include_router(projects_router, prefix="/v1")
    app.include_router(audits_router, prefix="/v1")
    app.include_router(clients_router, prefix="/v1")
    app.include_router(github_router, prefix="/v1")
    app.include_router(models_router, prefix="/v1")
    app.include_router(findings_router, prefix="/v1")
    app.include_router(sites_router, prefix="/v1")
    app.include_router(certificates_router, prefix="/v1")
    app.include_router(certificates_public)
    app.include_router(github_hooks)
    return app


app = create_app()
