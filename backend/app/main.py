from __future__ import annotations

import logging
import time
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy import text

from .config import get_settings
from .db import SessionLocal
from .security import get_redis
from .services.storage import get_storage
from .observability import configure_logging, init_sentry, new_request_id, request_id_var
from .routers import auth, business, commerce, factory, operations, store
from .services.ai.agents import ensure_agents

log = logging.getLogger("nexora")
access_log = logging.getLogger("nexora.access")


def create_app() -> FastAPI:
    settings = get_settings()
    configure_logging(settings.log_format)
    init_sentry(settings.sentry_dsn, settings.env)
    if settings.is_production:
        problems = settings.validate_for_production()
        if problems:
            raise RuntimeError("Refusing to start in production: " + "; ".join(problems))

    @asynccontextmanager
    async def lifespan(_: FastAPI):
        with SessionLocal() as db:
            ensure_agents(db)
        yield

    app = FastAPI(title="NEXORA AI API", version="0.2.0", lifespan=lifespan,
                  docs_url=None if settings.is_production else "/api/docs", openapi_url="/api/openapi.json")
    app.add_middleware(CORSMiddleware, allow_origins=settings.cors_origins, allow_credentials=True,
                       allow_methods=["*"], allow_headers=["*"])

    @app.middleware("http")
    async def security_headers(request: Request, call_next):
        response = await call_next(request)
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("X-Frame-Options", "DENY")
        response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
        if settings.is_production:
            response.headers.setdefault("Strict-Transport-Security", "max-age=63072000; includeSubDomains")
        return response

    @app.middleware("http")
    async def request_context(request: Request, call_next):
        rid = new_request_id(request.headers.get("x-request-id"))
        token = request_id_var.set(rid)
        started = time.perf_counter()
        try:
            response = await call_next(request)
        finally:
            request_id_var.reset(token)
        response.headers["X-Request-ID"] = rid
        if request.url.path != "/api/health":
            access_log.info("%s %s %s", request.method, request.url.path, response.status_code, extra={
                "method": request.method, "path": request.url.path, "status": response.status_code,
                "duration_ms": round((time.perf_counter() - started) * 1000, 1), "request_id": rid})
        return response

    @app.exception_handler(Exception)
    async def unhandled(request: Request, exc: Exception):
        log.exception("Unhandled error on %s %s", request.method, request.url.path)
        return JSONResponse(status_code=500, content={"detail": "Internal server error", "request_id": request_id_var.get()})

    for r in (auth.router, store.router, commerce.router, factory.router, operations.router, business.router):
        app.include_router(r)

    @app.get("/api/health/ready")
    def ready():
        """Readiness for load balancers: database, shared cache and file storage all reachable."""
        checks: dict[str, str] = {}
        try:
            with SessionLocal() as db:
                db.execute(text("select 1"))
                rev = db.execute(text("select version_num from alembic_version")).scalar()
            checks["database"] = f"ok (schema {rev})"
        except Exception as exc:  # noqa: BLE001
            checks["database"] = f"error: {exc.__class__.__name__}"
        if settings.redis_url:
            r = get_redis()
            try:
                checks["redis"] = "ok" if r is not None and r.ping() else "error: unavailable"
            except Exception as exc:  # noqa: BLE001
                checks["redis"] = f"error: {exc.__class__.__name__}"
        try:
            st = get_storage()
            if settings.storage_backend == "s3":
                st.client.head_bucket(Bucket=st.bucket)
            checks["storage"] = "ok"
        except Exception as exc:  # noqa: BLE001
            checks["storage"] = f"error: {exc.__class__.__name__}"
        ok = all(v.startswith("ok") for v in checks.values())
        return JSONResponse(status_code=200 if ok else 503, content={"status": "ok" if ok else "degraded", "checks": checks})

    @app.get("/api/health")
    def health():
        with SessionLocal() as db:
            db.execute(text("select 1"))
        return {"status": "ok"}

    return app


app = create_app()
