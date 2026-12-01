"""FastAPI application entry point.

Run from the backend folder:
    ..\\.venv\\Scripts\\python -m uvicorn app.main:app --port 8000
API docs: http://localhost:8000/docs
"""
from __future__ import annotations

from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import text

from . import __version__
from .config import get_settings
from .database import SessionLocal, engine, init_db
from .routers import (
    admin, ai, auth, businesses, catalog, clients, crm, discovery, intelligence, outreach,
)
from .services.clients import seed_default_client, upgrade_default_client


@asynccontextmanager
async def lifespan(_: FastAPI):
    init_db()
    with SessionLocal() as db:
        seed_default_client(db)
        upgrade_default_client(db)
        from .models import Client as _Client
        from .services.client_profiles import apply_catalog_priority_brands, upgrade_multibrand_client
        upgrade_multibrand_client(db)
        for _c in db.query(_Client).all():
            apply_catalog_priority_brands(db, _c)
    try:  # daily safety copy; never block startup
        from .services.backup import auto_backup
        auto_backup()
    except Exception as exc:  # pragma: no cover - logged only
        print(f"Automatic backup skipped: {exc}")
    yield


settings = get_settings()
app = FastAPI(
    title="AI Sales Hunter API",
    description="White-label B2B sales intelligence platform. First client: "
                "Demo Electronics. Client-scoped endpoints need the X-Client-Id header.",
    version=__version__,
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=[settings.frontend_origin, "http://127.0.0.1:5173"],
    allow_credentials=False,
    allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE"],
    allow_headers=["Authorization", "Content-Type", "X-Client-Id"],
    expose_headers=["Content-Disposition"],
)


@app.middleware("http")
async def security_headers(request: Request, call_next):
    response = await call_next(request)
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    response.headers.setdefault("X-Frame-Options", "DENY")
    response.headers.setdefault("Referrer-Policy", "no-referrer")
    if request.url.path.startswith("/api/"):
        response.headers.setdefault("Cache-Control", "no-store")
    return response


for r in (auth.router, clients.router, businesses.router, crm.router, admin.router, ai.router,
          discovery.router, intelligence.router, outreach.router, catalog.router):
    app.include_router(r)


@app.get("/api/health", tags=["system"])
def health() -> dict:
    """Public liveness check (no data exposed)."""
    try:
        with engine.connect() as conn:
            conn.execute(text("SELECT 1"))
        db_ok = True
    except Exception:  # pragma: no cover - reported, not raised
        db_ok = False
    return {"status": "ok" if db_ok else "degraded", "database": db_ok, "version": __version__}
