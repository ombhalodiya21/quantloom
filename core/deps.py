"""FastAPI dependencies backed by application lifespan state."""

from __future__ import annotations

from typing import Any

from fastapi import Request, WebSocket

from core.calendar_master import ContractMaster
from core.calendar_master import MarketCalendar as CalendarMaster
from core.config import Settings
from core.feed_router import FeedRouter
from core.storage import MarketStore
from core.user_db import UserStateStore
from core.ws_hub import MarketWebSocketHub
from modules.derivatives.india_flow import IndiaEquityFlowService
from modules.derivatives.service import IndiaDerivativesService


class ApiError(Exception):
    """Domain/API error serialized to the standard ``ApiErrorResponse`` shape."""

    def __init__(
        self,
        status_code: int,
        code: str,
        message: str,
        *,
        retryable: bool = False,
    ) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.code = code
        self.message = message
        self.retryable = retryable


def get_app_settings(request: Request) -> Settings:
    """Return the settings object resolved at application startup."""
    settings: Settings = request.app.state.settings
    return settings


def get_market_store(request: Request) -> MarketStore:
    """Return the lifespan-managed DuckDB/Parquet market store."""
    store: MarketStore = request.app.state.market_store
    return store


def get_user_state_store(request: Request) -> UserStateStore:
    """Return the local SQLite user-state store, or 403 in public mode.

    Public deployments keep visitor state in browser IndexedDB (Dexie), so the
    server-side user-state routes must return HTTP 403 with the standard error
    envelope instead of mutating local storage.
    """
    settings: Settings = request.app.state.settings
    if not settings.user_db_enabled:
        raise ApiError(
            403,
            "PUBLIC_MODE_USER_STATE_DISABLED",
            "Server-side user state is disabled in public mode. "
            "Use browser IndexedDB (Dexie) for local state.",
            retryable=False,
        )
    store: UserStateStore | None = getattr(request.app.state, "user_store", None)
    if store is None:
        raise ApiError(
            503,
            "USER_STATE_UNAVAILABLE",
            "Local user state store is unavailable.",
            retryable=True,
        )
    return store


def get_ws_hub(websocket: WebSocket) -> MarketWebSocketHub:
    """Return the lifespan-managed market WebSocket hub."""
    hub: MarketWebSocketHub = websocket.app.state.ws_hub
    return hub


def get_feed_router(request: Request) -> FeedRouter:
    """Return the lifespan-managed dual-mode feed router."""
    router: FeedRouter | None = getattr(request.app.state, "feed_router", None)
    if router is None:
        raise ApiError(
            503,
            "FEED_ROUTER_UNAVAILABLE",
            "Market data feed router is unavailable.",
            retryable=True,
        )
    return router


def get_calendar_master(request: Request) -> CalendarMaster:
    """Return the lifespan-managed market calendar."""
    calendar: CalendarMaster | None = getattr(
        request.app.state, "calendar_master", None
    )
    if calendar is None:
        raise ApiError(
            503,
            "CALENDAR_UNAVAILABLE",
            "Market calendar is unavailable.",
            retryable=True,
        )
    return calendar


def get_contract_master(request: Request) -> ContractMaster:
    """Return the lifespan-managed DuckDB contract master."""
    contracts: ContractMaster | None = getattr(
        request.app.state, "contract_master", None
    )
    if contracts is None:
        raise ApiError(
            503,
            "CONTRACT_MASTER_UNAVAILABLE",
            "Contract master is unavailable.",
            retryable=True,
        )
    return contracts


def get_derivatives_service(request: Request) -> IndiaDerivativesService:
    """Return the lifespan-managed Indian derivatives service."""
    service: IndiaDerivativesService | None = getattr(
        request.app.state, "derivatives_service", None
    )
    if service is None:
        raise ApiError(
            503,
            "DERIVATIVES_UNAVAILABLE",
            "Indian derivatives service is unavailable.",
            retryable=True,
        )
    return service


def get_india_flow_service(request: Request) -> IndiaEquityFlowService:
    """Return the lifespan-managed India cash-flow service."""
    service: IndiaEquityFlowService | None = getattr(
        request.app.state, "india_flow_service", None
    )
    if service is None:
        raise ApiError(
            503,
            "INDIA_FLOW_UNAVAILABLE",
            "India delivery / FII-DII flow service is unavailable.",
            retryable=True,
        )
    return service


def get_macro_service(request: Request) -> Any:
    """Return the lifespan-managed macro intelligence service."""
    service: Any = getattr(request.app.state, "macro_service", None)
    if service is None:
        raise ApiError(
            503,
            "MACRO_SERVICE_UNAVAILABLE",
            "Macro intelligence service is unavailable.",
            retryable=True,
        )
    return service


def get_fundamentals_service(request: Request) -> Any:
    """Return the lifespan-managed fundamentals service."""
    service: Any = getattr(request.app.state, "fundamentals_service", None)
    if service is None:
        raise ApiError(
            503,
            "FUNDAMENTALS_SERVICE_UNAVAILABLE",
            "Fundamentals service is unavailable.",
            retryable=True,
        )
    return service
