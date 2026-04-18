"""Application entrypoint. Mounts user + admin API routers and static portals."""
from __future__ import annotations

from contextlib import asynccontextmanager
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from fastapi.responses import JSONResponse, RedirectResponse

from app.core.config import settings
from app.core.logging import setup_logging
from app.core.middleware import IdempotencyMiddleware, RequestIDMiddleware
from app.db.session import init_db, dispose_db
from app.api.v1.router import api_v1_router
from app.api.admin.router import admin_router
from app.portals.router import portal_router


@asynccontextmanager
async def lifespan(_app: FastAPI):
    setup_logging()
    await init_db()
    yield
    await dispose_db()


def create_app() -> FastAPI:
    app = FastAPI(
        title="Improved Transcript Summary",
        version="0.1.0",
        docs_url="/api/docs",
        openapi_url="/api/openapi.json",
        lifespan=lifespan,
    )

    # Request-ID tagging for every request/response.
    app.add_middleware(RequestIDMiddleware)

    # Idempotency for mutating requests carrying ``Idempotency-Key``.
    app.add_middleware(IdempotencyMiddleware)

    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_allow_origins,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    # API routers
    app.include_router(api_v1_router, prefix="/api/v1")
    app.include_router(admin_router,   prefix="/api/v1/admin")

    # HTMX + Jinja2 portals (different URLs, different login forms)
    app.include_router(portal_router)

    # Static assets for both portals
    app.mount(
        "/static",
        StaticFiles(directory="app/portals/static", check_dir=False),
        name="static",
    )

    # Prometheus metrics (best-effort: skip if dependency missing).
    try:  # noqa: SIM105
        from prometheus_fastapi_instrumentator import Instrumentator  # noqa: PLC0415
        Instrumentator().instrument(app).expose(
            app, endpoint="/metrics", include_in_schema=False,
        )
    except Exception:  # noqa: BLE001 - metrics are optional
        pass

    @app.get("/", include_in_schema=False)
    async def root():
        return RedirectResponse(url=settings.user_portal_url)

    # ---- health probes ----------------------------------------------------
    @app.get("/health", include_in_schema=False)
    async def health():
        return {"status": "ok", "service": "improved-transcript-summary"}

    @app.get("/health/live", include_in_schema=False)
    async def health_live():
        return {"status": "ok"}

    @app.get("/health/ready", include_in_schema=False)
    async def health_ready():
        return {"status": "ok"}

    @app.get("/health/dependencies", include_in_schema=False)
    async def health_dependencies():
        """Best-effort probe of DB + Redis connectivity."""
        deps: dict[str, str] = {}
        # Postgres
        try:
            from sqlalchemy import text  # noqa: PLC0415
            from app.db.session import AsyncSessionLocal  # noqa: PLC0415
            async with AsyncSessionLocal() as s:
                await s.execute(text("SELECT 1"))
            deps["postgres"] = "ok"
        except Exception as exc:  # noqa: BLE001
            deps["postgres"] = f"error: {type(exc).__name__}"
        # Redis
        try:
            import redis.asyncio as aioredis  # noqa: PLC0415
            r = aioredis.from_url(settings.redis_url)
            await r.ping()
            await r.close()
            deps["redis"] = "ok"
        except Exception as exc:  # noqa: BLE001
            deps["redis"] = f"error: {type(exc).__name__}"
        overall = "ok" if all(v == "ok" for v in deps.values()) else "degraded"
        status_code = 200 if overall == "ok" else 503
        return JSONResponse({"status": overall, "deps": deps}, status_code=status_code)

    return app


app = create_app()

