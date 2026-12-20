from __future__ import annotations

import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.core.config import settings
from app.core.db import dispose_engines

log = logging.getLogger("jobpilot.api")


@asynccontextmanager
async def lifespan(app: FastAPI):
    settings.validate_runtime()
    if settings.RUN_MIGRATIONS_ON_STARTUP:
        from app.migrate import migrate_on_startup

        await migrate_on_startup()
    yield
    await dispose_engines()


def create_app() -> FastAPI:
    app = FastAPI(title="JobPilot API", version="0.1.0", lifespan=lifespan, docs_url="/api/docs", openapi_url="/api/openapi.json")
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_credentials=False,  # bearer tokens, no cookies
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
        allow_headers=["Authorization", "Content-Type"],
        max_age=600,
    )

    @app.middleware("http")
    async def security_headers(request: Request, call_next):
        response = await call_next(request)
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("Referrer-Policy", "no-referrer")
        response.headers.setdefault("Cache-Control", "no-store")
        return response

    @app.exception_handler(Exception)
    async def unhandled(request: Request, exc: Exception):
        log.exception("unhandled error on %s %s", request.method, request.url.path)
        return JSONResponse({"detail": "Internal server error"}, status_code=500)

    from app.admin.router import router as admin_router
    from app.applications.router import router as applications_router
    from app.auth.router import router as auth_router
    from app.core.health import router as health_router
    from app.discovery.router import overview_router
    from app.discovery.router import router as discovery_router
    from app.enrichment.router import router as enrichment_router
    from app.imports.router import router as imports_router
    from app.jobs.router import router as jobs_router
    from app.me_router import router as me_router
    from app.profiles.router import router as profile_router
    from app.resumes.router import router as resumes_router
    from app.settings_router import router as settings_router

    routers = [
        health_router, auth_router, me_router, profile_router, resumes_router, jobs_router,
        discovery_router, overview_router, settings_router, imports_router,
        applications_router, admin_router, enrichment_router,
    ]
    for r in routers:
        app.include_router(r, prefix="/api")
    return app


app = create_app()
