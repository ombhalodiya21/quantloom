"""QuantLoom v2.0 FastAPI application (Phase 2 storage core + WebSocket hub)."""

from __future__ import annotations

import json
import logging
import re
import time
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Annotated, Any

from fastapi import Depends, FastAPI, Request, WebSocket, WebSocketDisconnect
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import ValidationError
from starlette.exceptions import HTTPException as StarletteHTTPException

from core.config import APP_VERSION, Settings, get_settings
from core.contracts import (
    CHANNEL_PATTERN,
    ApiErrorDetail,
    ApiErrorResponse,
    ApiResponse,
    Provenance,
    WatchlistItem,
    WsClientMessage,
    WsServerMessage,
    utc_now,
)
from core.deps import (
    ApiError,
    get_app_settings,
    get_market_store,
    get_user_state_store,
)
from core.storage import MarketStore
from core.user_db import UserStateStore
from core.ws_hub import MarketWebSocketHub

logger = logging.getLogger("quantloom.app")

LOCAL_ORIGINS = [
    "http://localhost:5173",
    "http://127.0.0.1:5173",
    "http://localhost:8000",
    "http://127.0.0.1:8000",
]

_CHANNEL_RE = re.compile(CHANNEL_PATTERN)
_MAX_WS_VIOLATIONS = 3

SettingsDep = Annotated[Settings, Depends(get_app_settings)]
MarketStoreDep = Annotated[MarketStore, Depends(get_market_store)]
UserStateStoreDep = Annotated[UserStateStore, Depends(get_user_state_store)]

_HTTP_ERROR_MAP: dict[int, tuple[str, bool]] = {
    400: ("BAD_REQUEST", False),
    401: ("UNAUTHORIZED", False),
    403: ("FORBIDDEN", False),
    404: ("NOT_FOUND", False),
    405: ("METHOD_NOT_ALLOWED", False),
    409: ("CONFLICT", False),
    422: ("VALIDATION_ERROR", False),
    429: ("RATE_LIMITED", True),
    500: ("INTERNAL_ERROR", False),
    502: ("UPSTREAM_UNAVAILABLE", True),
    503: ("SERVICE_UNAVAILABLE", True),
    504: ("UPSTREAM_TIMEOUT", True),
}


def _error_response(
    status_code: int,
    code: str,
    message: str,
    retryable: bool,
) -> JSONResponse:
    payload = ApiErrorResponse(
        error=ApiErrorDetail(code=code, message=message, retryable=retryable)
    )
    return JSONResponse(status_code=status_code, content=payload.model_dump(mode="json"))


def _provenance(started_at: float) -> Provenance:
    latency_ms = max(0.0, round((time.perf_counter() - started_at) * 1000.0, 3))
    return Provenance(
        source="local_state",
        tier="cache",
        freshness="cached",
        fetched_at=utc_now(),
        latency_ms=latency_ms,
    )


async def _send_ws_error(
    websocket: WebSocket,
    channel: str,
    code: str,
    message: str,
    retryable: bool = False,
) -> None:
    frame = WsServerMessage(
        op="error",
        channel=channel,
        payload={"code": code, "message": message, "retryable": retryable},
    ).to_frame()
    await websocket.send_text(frame)


def create_app(settings: Settings | None = None) -> FastAPI:
    """Create the QuantLoom FastAPI application for the resolved mode."""
    resolved = settings or get_settings()

    @asynccontextmanager
    async def lifespan(application: FastAPI) -> AsyncIterator[None]:
        Path(resolved.data_dir).mkdir(parents=True, exist_ok=True)
        market_store = MarketStore(resolved)
        user_store = UserStateStore(resolved) if resolved.user_db_enabled else None
        ws_hub = MarketWebSocketHub()
        application.state.settings = resolved
        application.state.market_store = market_store
        application.state.user_store = user_store
        application.state.ws_hub = ws_hub
        try:
            yield
        finally:
            await ws_hub.shutdown()
            market_store.close()
            if user_store is not None:
                user_store.close()

    application = FastAPI(
        title="QuantLoom",
        version=APP_VERSION,
        docs_url=None,
        redoc_url=None,
        openapi_url=None,
        lifespan=lifespan,
    )
    application.add_middleware(
        CORSMiddleware,
        allow_origins=LOCAL_ORIGINS,
        allow_credentials=False,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    # ------------------------------------------------------------------
    # Standardized error handlers (docs/API_CONTRACTS.md section 2)
    # ------------------------------------------------------------------

    @application.exception_handler(ApiError)
    async def _handle_api_error(request: Request, exc: ApiError) -> JSONResponse:
        return _error_response(exc.status_code, exc.code, exc.message, exc.retryable)

    @application.exception_handler(RequestValidationError)
    async def _handle_validation_error(
        request: Request, exc: RequestValidationError
    ) -> JSONResponse:
        return _error_response(
            422,
            "VALIDATION_ERROR",
            "Request validation failed.",
            False,
        )

    @application.exception_handler(StarletteHTTPException)
    async def _handle_http_exception(
        request: Request, exc: StarletteHTTPException
    ) -> JSONResponse:
        code, retryable = _HTTP_ERROR_MAP.get(exc.status_code, ("HTTP_ERROR", False))
        detail = exc.detail if isinstance(exc.detail, str) and exc.detail else "Request failed."
        return _error_response(exc.status_code, code, detail, retryable)

    @application.exception_handler(Exception)
    async def _handle_unexpected_error(request: Request, exc: Exception) -> JSONResponse:
        logger.exception("Unhandled error while serving %s %s", request.method, request.url.path)
        return _error_response(
            500,
            "INTERNAL_ERROR",
            "An unexpected internal error occurred.",
            False,
        )

    # ------------------------------------------------------------------
    # Health (Phase 1 liveness contract, extended for Phase 2)
    # ------------------------------------------------------------------

    @application.get("/api/health")
    async def health(
        request: Request,
        app_settings: SettingsDep,
        store: MarketStoreDep,
    ) -> dict[str, Any]:
        hub: MarketWebSocketHub = request.app.state.ws_hub
        return {
            "status": "ok",
            "version": APP_VERSION,
            "mode": app_settings.mode,
            "auth_required": False,
            "broker_execution_enabled": app_settings.broker_execution_enabled,
            "user_db_enabled": app_settings.user_db_enabled,
            "r2_enabled": app_settings.r2_enabled,
            "duckdb_version": store.duckdb_version,
            "active_ws_channels": sorted(hub.active_channels()),
            "active_ws_connections": hub.connection_count(),
        }

    # ------------------------------------------------------------------
    # Local user state (SQLite) -- 403 in public mode via dependency
    # ------------------------------------------------------------------

    @application.get(
        "/api/state/watchlists",
        response_model=ApiResponse[list[WatchlistItem]],
    )
    def list_watchlists(
        store: UserStateStoreDep,
    ) -> ApiResponse[list[WatchlistItem]]:
        started_at = time.perf_counter()
        items = store.list_watchlists()
        return ApiResponse(
            data=items,
            provenance=_provenance(started_at),
            warnings=[],
        )

    @application.post(
        "/api/state/watchlists",
        response_model=ApiResponse[WatchlistItem],
    )
    def add_watchlist(
        item: WatchlistItem,
        store: UserStateStoreDep,
    ) -> ApiResponse[WatchlistItem]:
        started_at = time.perf_counter()
        saved = store.upsert_watchlist(item)
        return ApiResponse(
            data=saved,
            provenance=_provenance(started_at),
            warnings=[],
        )

    @application.delete(
        "/api/state/watchlists/{canonical_id}",
        response_model=ApiResponse[dict[str, Any]],
    )
    def remove_watchlist(
        canonical_id: str,
        store: UserStateStoreDep,
    ) -> ApiResponse[dict[str, Any]]:
        started_at = time.perf_counter()
        deleted = store.delete_watchlist(canonical_id)
        if not deleted:
            raise ApiError(
                404,
                "WATCHLIST_ITEM_NOT_FOUND",
                f"Watchlist item '{canonical_id}' was not found.",
                retryable=False,
            )
        return ApiResponse(
            data={"canonical_id": canonical_id, "deleted": True},
            provenance=_provenance(started_at),
            warnings=[],
        )

    # ------------------------------------------------------------------
    # WebSocket /ws/market protocol
    # ------------------------------------------------------------------

    @application.websocket("/ws/market")
    async def market_websocket(websocket: WebSocket) -> None:
        hub: MarketWebSocketHub = websocket.app.state.ws_hub
        await hub.connect(websocket)
        violations = 0
        try:
            while True:
                raw = await websocket.receive_text()

                try:
                    decoded = json.loads(raw)
                except (json.JSONDecodeError, TypeError):
                    violations += 1
                    await _send_ws_error(
                        websocket,
                        "",
                        "INVALID_JSON",
                        "Frame must be valid JSON.",
                        False,
                    )
                    if violations >= _MAX_WS_VIOLATIONS:
                        await websocket.close(code=1008)
                        break
                    continue

                try:
                    message = WsClientMessage.model_validate(decoded)
                except ValidationError:
                    violations += 1
                    await _send_ws_error(
                        websocket,
                        "",
                        "INVALID_MESSAGE",
                        "Frame does not match the /ws/market protocol.",
                        False,
                    )
                    if violations >= _MAX_WS_VIOLATIONS:
                        await websocket.close(code=1008)
                        break
                    continue

                if message.op == "ping":
                    violations = 0
                    await websocket.send_text(
                        WsServerMessage(op="pong", channel="", payload={}).to_frame()
                    )
                    continue

                invalid_channels = [
                    channel
                    for channel in message.channels
                    if not _CHANNEL_RE.fullmatch(channel)
                ]
                valid_channels = [
                    channel
                    for channel in message.channels
                    if _CHANNEL_RE.fullmatch(channel)
                ]
                if invalid_channels:
                    for bad_channel in invalid_channels:
                        await _send_ws_error(
                            websocket,
                            bad_channel,
                            "INVALID_CHANNEL",
                            "Channel must use uppercase VENUE:SYMBOL form.",
                            False,
                        )
                    violations += 1
                    if not valid_channels:
                        if violations >= _MAX_WS_VIOLATIONS:
                            await websocket.close(code=1008)
                            break
                        continue
                else:
                    violations = 0

                if message.op == "subscribe":
                    await hub.subscribe(websocket, valid_channels)
                else:
                    await hub.unsubscribe(websocket, valid_channels)

                if invalid_channels and violations >= _MAX_WS_VIOLATIONS:
                    await websocket.close(code=1008)
                    break
        except WebSocketDisconnect:
            pass
        finally:
            await hub.disconnect(websocket)

    dist_dir = Path(__file__).resolve().parent / "web" / "dist"
    if dist_dir.is_dir():
        application.mount("/", StaticFiles(directory=dist_dir, html=True), name="web")

    return application


app = create_app()
