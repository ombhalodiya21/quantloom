"""QuantLoom v2.0 minimal FastAPI application (Phase 1 foundation)."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles

from core.config import APP_VERSION, Settings, get_settings

LOCAL_ORIGINS = [
    "http://localhost:5173",
    "http://127.0.0.1:5173",
    "http://localhost:8000",
    "http://127.0.0.1:8000",
]


def create_app(settings: Settings | None = None) -> FastAPI:
    """Create the minimal Phase 1 QuantLoom FastAPI application."""
    resolved = settings or get_settings()
    application = FastAPI(
        title="QuantLoom",
        version=APP_VERSION,
        docs_url=None,
        redoc_url=None,
        openapi_url=None,
    )
    application.add_middleware(
        CORSMiddleware,
        allow_origins=LOCAL_ORIGINS,
        allow_credentials=False,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    @application.get("/api/health")
    async def health() -> dict[str, Any]:
        return {
            "status": "ok",
            "version": APP_VERSION,
            "mode": resolved.mode,
            "auth_required": False,
            "broker_execution_enabled": resolved.broker_execution_enabled,
        }

    dist_dir = Path(__file__).resolve().parent / "web" / "dist"
    if dist_dir.is_dir():
        application.mount("/", StaticFiles(directory=dist_dir, html=True), name="web")

    return application


app = create_app()
