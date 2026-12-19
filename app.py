"""QuantLoom v3.0 FastAPI application (REST decision APIs + WebSocket hub)."""

from __future__ import annotations

import json
import logging
import re
import time
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import date
from pathlib import Path
from typing import Annotated, Any, Literal

from fastapi import Depends, FastAPI, Request, WebSocket, WebSocketDisconnect
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import ValidationError
from starlette.exceptions import HTTPException as StarletteHTTPException

from core.calendar_master import ContractMaster
from core.calendar_master import MarketCalendar as CalendarMaster
from core.config import APP_VERSION, Settings, get_settings
from core.contracts import (
    CHANNEL_PATTERN,
    ApiErrorDetail,
    ApiErrorResponse,
    ApiResponse,
    AssetClass,
    Instrument,
    Provenance,
    WatchlistItem,
    WsClientMessage,
    WsServerMessage,
    utc_now,
)
from core.corp_actions import CorporateActionEngine
from core.deps import (
    ApiError,
    get_app_settings,
    get_calendar_master,
    get_contract_master,
    get_derivatives_service,
    get_feed_router,
    get_fundamentals_service,
    get_india_flow_service,
    get_macro_service,
    get_market_store,
    get_user_state_store,
)
from core.feed_router import FeedModeRequest, FeedRouter
from core.providers.base import ProviderRateLimitError, ProviderUnavailableError
from core.registry import InstrumentRegistry
from core.storage import MarketStore
from core.user_db import UserStateStore
from core.ws_hub import MarketWebSocketHub
from modules.derivatives.india_flow import (
    DeliveryFlowItem,
    FiiDiiDay,
    IndiaEquityFlowService,
)
from modules.derivatives.nse_chain_provider import NSEOptionChainProvider
from modules.derivatives.payoff_engine import (
    PayoffSimulationRequest,
    PayoffSimulationResult,
    simulate_payoff,
)
from modules.derivatives.presets import StrategyPresetMeta, list_presets
from modules.derivatives.service import (
    IndiaDerivativesService,
    OptionChainPayload,
    OptionChainUnavailable,
    normalize_underlying,
)
from modules.derivatives.snapshot_store import FnOSnapshotStore
from modules.fundamentals.normalize import FundamentalsPayload, PeerRow
from modules.fundamentals.service import (
    FundamentalsService,
    FundamentalsServiceError,
)
from modules.macro.service import MacroIntelligenceService

logger = logging.getLogger("quantloom.app")

LOCAL_ORIGINS = [
    "http://localhost:5173",
    "http://127.0.0.1:5173",
    "http://localhost:8000",
    "http://127.0.0.1:8000",
]

_CHANNEL_RE = re.compile(CHANNEL_PATTERN)
_MAX_WS_VIOLATIONS = 3
MACRO_REFRESH_COOLDOWN_SECONDS = 60.0

SettingsDep = Annotated[Settings, Depends(get_app_settings)]
MarketStoreDep = Annotated[MarketStore, Depends(get_market_store)]
UserStateStoreDep = Annotated[UserStateStore, Depends(get_user_state_store)]
FeedRouterDep = Annotated[FeedRouter, Depends(get_feed_router)]
CalendarMasterDep = Annotated[CalendarMaster, Depends(get_calendar_master)]
ContractMasterDep = Annotated[ContractMaster, Depends(get_contract_master)]
DerivativesServiceDep = Annotated[
    IndiaDerivativesService, Depends(get_derivatives_service)
]
IndiaFlowServiceDep = Annotated[
    IndiaEquityFlowService, Depends(get_india_flow_service)
]
MacroServiceDep = Annotated[MacroIntelligenceService, Depends(get_macro_service)]
FundamentalsServiceDep = Annotated[FundamentalsService, Depends(get_fundamentals_service)]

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


def _provenance(
    started_at: float,
    *,
    source: str = "local_state",
    tier: Literal["free", "byo_api", "cache"] = "cache",
    freshness: Literal["live", "delayed", "cached", "stale"] = "cached",
) -> Provenance:
    latency_ms = max(0.0, round((time.perf_counter() - started_at) * 1000.0, 3))
    return Provenance(
        source=source,
        tier=tier,
        freshness=freshness,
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
        registry = InstrumentRegistry()
        calendar_master = CalendarMaster()
        contract_master = ContractMaster(market_store)
        corp_actions = CorporateActionEngine(market_store)
        feed_router = FeedRouter(
            store=market_store,
            registry=registry,
            master_calendar=calendar_master,
            corp_actions=corp_actions,
        )
        fno_snapshots = FnOSnapshotStore(market_store)
        india_flow_service = IndiaEquityFlowService(market_store)
        derivatives_service = IndiaDerivativesService(
            provider=NSEOptionChainProvider(),
            snapshots=fno_snapshots,
            contracts=contract_master,
            calendar=calendar_master,
        )
        application.state.settings = resolved
        application.state.market_store = market_store
        application.state.user_store = user_store
        application.state.ws_hub = ws_hub
        application.state.registry = registry
        application.state.calendar_master = calendar_master
        application.state.contract_master = contract_master
        application.state.corp_actions = corp_actions
        application.state.feed_router = feed_router
        application.state.fno_snapshots = fno_snapshots
        application.state.india_flow_service = india_flow_service
        application.state.derivatives_service = derivatives_service
        application.state.macro_service = MacroIntelligenceService(
            store=market_store,
            registry=registry,
            feed_router=feed_router,
            settings=resolved,
        )
        application.state.fundamentals_service = FundamentalsService(
            store=market_store,
            registry=registry,
            settings=resolved,
        )
        application.state.macro_refresh_last_monotonic = None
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
    # Health and deployment-mode liveness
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
    # Market data (canonical registry + feed router)
    # ------------------------------------------------------------------

    @application.get(
        "/api/market/instruments",
        response_model=ApiResponse[list[Instrument]],
    )
    def list_market_instruments(
        router: FeedRouterDep,
        asset_class: str | None = None,
        q: str | None = None,
    ) -> ApiResponse[list[Instrument]]:
        started_at = time.perf_counter()
        parsed_class: AssetClass | None = None
        if asset_class is not None and asset_class.strip():
            try:
                parsed_class = AssetClass(asset_class.strip().lower())
            except ValueError:
                raise ApiError(
                    422,
                    "VALIDATION_ERROR",
                    "Unsupported asset_class filter.",
                    retryable=False,
                ) from None

        if q is not None and q.strip():
            matches = router.registry.search(q.strip(), limit=500)
            if parsed_class is not None:
                matches = [
                    item for item in matches if item.asset_class is parsed_class
                ]
        else:
            matches = router.registry.list_by_asset_class(parsed_class)

        return ApiResponse(
            data=matches,
            provenance=_provenance(
                started_at,
                source="instrument-registry",
                tier="cache",
                freshness="cached",
            ),
            warnings=[],
        )

    @application.get(
        "/api/market/bars",
        response_model=ApiResponse[list[dict[str, Any]]],
    )
    async def get_market_bars(
        router: FeedRouterDep,
        canonical_id: str,
        timeframe: str = "1d",
        limit: int = 300,
        max_cache_age_sec: int = 300,
        adjusted: bool = False,
    ) -> ApiResponse[list[dict[str, Any]]]:
        if limit <= 0:
            raise ApiError(
                422,
                "VALIDATION_ERROR",
                "limit must be a positive integer.",
                retryable=False,
            )
        if max_cache_age_sec < 0:
            raise ApiError(
                422,
                "VALIDATION_ERROR",
                "max_cache_age_sec must be non-negative.",
                retryable=False,
            )
        try:
            bars, provenance, warnings = await router.get_bars(
                canonical_id,
                timeframe=timeframe,
                limit=limit,
                max_cache_age_sec=max_cache_age_sec,
                adjusted=adjusted,
            )
        except KeyError:
            raise ApiError(
                404,
                "INSTRUMENT_NOT_FOUND",
                f"Instrument '{canonical_id}' was not found.",
                retryable=False,
            ) from None
        except ValueError:
            raise ApiError(
                422,
                "VALIDATION_ERROR",
                "Invalid market data request.",
                retryable=False,
            ) from None
        except ProviderRateLimitError:
            raise ApiError(
                429,
                "MARKET_DATA_RATE_LIMITED",
                "Upstream market data provider is rate limited. Try again shortly.",
                retryable=True,
            ) from None
        except ProviderUnavailableError:
            raise ApiError(
                503,
                "MARKET_DATA_UNAVAILABLE",
                "Market data is temporarily unavailable.",
                retryable=True,
            ) from None

        return ApiResponse(data=bars, provenance=provenance, warnings=warnings)

    # ------------------------------------------------------------------
    # Market calendar, expiries, and dynamic contract master
    # ------------------------------------------------------------------

    @application.get(
        "/api/calendar/status",
        response_model=ApiResponse[dict[str, Any]],
    )
    def get_calendar_status(
        calendar: CalendarMasterDep,
    ) -> ApiResponse[dict[str, Any]]:
        started_at = time.perf_counter()
        current = utc_now()
        statuses = {
            asset_class.value: calendar.is_market_open(asset_class, current)
            for asset_class in AssetClass
        }
        return ApiResponse(
            data=statuses,
            provenance=_provenance(
                started_at,
                source="market-calendar",
                tier="cache",
                freshness="cached",
            ),
            warnings=[],
        )

    @application.get(
        "/api/calendar/expiries",
        response_model=ApiResponse[list[dict[str, Any]]],
    )
    def get_calendar_expiries(
        calendar: CalendarMasterDep,
        contracts: ContractMasterDep,
        underlying: str,
        count: int = 4,
        from_date: date | None = None,
    ) -> ApiResponse[list[dict[str, Any]]]:
        started_at = time.perf_counter()
        normalized = underlying.strip().upper()
        if not normalized:
            raise ApiError(
                422,
                "VALIDATION_ERROR",
                "underlying must be a non-empty canonical id.",
                retryable=False,
            )
        if count <= 0:
            raise ApiError(
                422,
                "VALIDATION_ERROR",
                "count must be a positive integer.",
                retryable=False,
            )
        start = from_date or utc_now().date()
        try:
            expiries = calendar.get_upcoming_expiries(normalized, start, count)
        except ValueError:
            raise ApiError(
                422,
                "VALIDATION_ERROR",
                "Invalid underlying for expiry lookup.",
                retryable=False,
            ) from None
        data: list[dict[str, Any]] = []
        for item in expiries:
            expiry_date = date.fromisoformat(item["expiry_date"])
            enriched = dict(item)
            enriched["lot_size"] = contracts.get_lot_size(
                normalized, expiry_date
            )
            data.append(enriched)
        return ApiResponse(
            data=data,
            provenance=_provenance(
                started_at,
                source="market-calendar",
                tier="cache",
                freshness="cached",
            ),
            warnings=[],
        )

    @application.get(
        "/api/calendar/contract-lot",
        response_model=ApiResponse[dict[str, Any]],
    )
    def get_contract_lot(
        contracts: ContractMasterDep,
        canonical_id: str,
        expiry_date: date | None = None,
    ) -> ApiResponse[dict[str, Any]]:
        started_at = time.perf_counter()
        normalized = canonical_id.strip().upper()
        if not normalized:
            raise ApiError(
                422,
                "VALIDATION_ERROR",
                "canonical_id must be a non-empty canonical id.",
                retryable=False,
            )
        lot_size = contracts.get_lot_size(normalized, expiry_date)
        return ApiResponse(
            data={
                "canonical_id": normalized,
                "expiry_date": expiry_date.isoformat() if expiry_date else None,
                "lot_size": lot_size,
            },
            provenance=_provenance(
                started_at,
                source="contract-master",
                tier="cache",
                freshness="cached",
            ),
            warnings=[],
        )

    @application.get(
        "/api/system/feed-mode",
        response_model=ApiResponse[dict[str, Any]],
    )
    def get_feed_mode(
        router: FeedRouterDep,
    ) -> ApiResponse[dict[str, Any]]:
        started_at = time.perf_counter()
        return ApiResponse(
            data={"mode": router.mode},
            provenance=_provenance(
                started_at,
                source="feed-router",
                tier="cache",
                freshness="cached",
            ),
            warnings=[],
        )

    @application.post(
        "/api/system/feed-mode",
        response_model=ApiResponse[dict[str, Any]],
    )
    def set_feed_mode(
        payload: FeedModeRequest,
        router: FeedRouterDep,
        app_settings: SettingsDep,
    ) -> ApiResponse[dict[str, Any]]:
        started_at = time.perf_counter()
        if payload.mode == "byo_api" and app_settings.mode == "public":
            raise ApiError(
                403,
                "PUBLIC_MODE_BYO_API_DISABLED",
                "BYO API feed routing is disabled in public mode.",
                retryable=False,
            )
        router.set_mode(payload.mode)
        return ApiResponse(
            data={"mode": router.mode},
            provenance=_provenance(
                started_at,
                source="feed-router",
                tier="cache",
                freshness="cached",
            ),
            warnings=[],
        )

    # ------------------------------------------------------------------
    # Macro Pulse, deduplicated news wire, filings, and calendar
    # ------------------------------------------------------------------

    @application.get(
        "/api/macro/pulse",
        response_model=ApiResponse[list[dict[str, Any]]],
    )
    def get_macro_pulse(
        macro: MacroServiceDep,
        extended: bool = False,
    ) -> ApiResponse[list[dict[str, Any]]]:
        started_at = time.perf_counter()
        items = macro.get_macro_pulse(extended=extended)
        return ApiResponse(
            data=items,
            provenance=_provenance(
                started_at,
                source="macro-pulse",
                tier="cache",
                freshness="cached",
            ),
            warnings=[],
        )

    @application.get(
        "/api/macro/news",
        response_model=ApiResponse[list[dict[str, Any]]],
    )
    def get_macro_news(
        macro: MacroServiceDep,
        canonical_id: str | None = None,
        category: str | None = None,
        impact: str | None = None,
        q: str | None = None,
        limit: int = 50,
    ) -> ApiResponse[list[dict[str, Any]]]:
        started_at = time.perf_counter()
        if limit <= 0 or limit > 200:
            raise ApiError(
                422,
                "VALIDATION_ERROR",
                "limit must be between 1 and 200.",
                retryable=False,
            )
        if (
            impact is not None
            and impact.strip()
            and impact.strip().lower() not in {"low", "medium", "high", "all"}
        ):
            raise ApiError(
                422,
                "VALIDATION_ERROR",
                "impact must be one of low, medium, high, or all.",
                retryable=False,
            )
        items = macro.get_news(
            canonical_id=canonical_id,
            category=category,
            impact=impact,
            q=q,
            limit=limit,
        )
        return ApiResponse(
            data=items,
            provenance=_provenance(
                started_at,
                source="duckdb-catalysts",
                tier="cache",
                freshness="cached",
            ),
            warnings=[],
        )

    @application.get(
        "/api/macro/calendar",
        response_model=ApiResponse[list[dict[str, Any]]],
    )
    def get_macro_calendar(
        macro: MacroServiceDep,
        region: str | None = None,
        impact: str | None = None,
        days_ahead: int = 30,
    ) -> ApiResponse[list[dict[str, Any]]]:
        started_at = time.perf_counter()
        if days_ahead < 0 or days_ahead > 1000:
            raise ApiError(
                422,
                "VALIDATION_ERROR",
                "days_ahead must be between 0 and 1000.",
                retryable=False,
            )
        if (
            region is not None
            and region.strip()
            and region.strip().upper() not in {"INDIA", "US", "GLOBAL", "ALL"}
        ):
            raise ApiError(
                422,
                "VALIDATION_ERROR",
                "region must be one of INDIA, US, GLOBAL, or ALL.",
                retryable=False,
            )
        if (
            impact is not None
            and impact.strip()
            and impact.strip().lower() not in {"low", "medium", "high", "all"}
        ):
            raise ApiError(
                422,
                "VALIDATION_ERROR",
                "impact must be one of low, medium, high, or all.",
                retryable=False,
            )
        events = macro.get_calendar(
            region=region,
            impact=impact,
            days_ahead=days_ahead,
        )
        return ApiResponse(
            data=events,
            provenance=_provenance(
                started_at,
                source="macro-calendar",
                tier="cache",
                freshness="cached",
            ),
            warnings=[],
        )

    @application.post(
        "/api/macro/refresh",
        response_model=ApiResponse[dict[str, Any]],
    )
    async def refresh_macro(
        request: Request,
        macro: MacroServiceDep,
        app_settings: SettingsDep,
    ) -> ApiResponse[dict[str, Any]]:
        started_at = time.perf_counter()
        if app_settings.mode == "public":
            now_mono = time.monotonic()
            last_refresh = getattr(
                request.app.state, "macro_refresh_last_monotonic", None
            )
            if (
                last_refresh is not None
                and (now_mono - float(last_refresh)) < MACRO_REFRESH_COOLDOWN_SECONDS
            ):
                remaining = max(
                    1,
                    int(
                        MACRO_REFRESH_COOLDOWN_SECONDS
                        - (now_mono - float(last_refresh))
                    ),
                )
                raise ApiError(
                    429,
                    "MACRO_REFRESH_COOLDOWN",
                    f"Macro refresh is cooling down; retry in {remaining}s.",
                    retryable=True,
                )
            request.app.state.macro_refresh_last_monotonic = now_mono

        summary = await macro.refresh_all()
        warnings = [str(item) for item in summary.get("warnings") or []]
        freshness: Literal["live", "delayed", "cached", "stale"] = (
            "live" if int(summary.get("sources_ok") or 0) > 0 else "stale"
        )
        return ApiResponse(
            data=summary,
            provenance=_provenance(
                started_at,
                source="macro-refresh",
                tier="free",
                freshness=freshness,
            ),
            warnings=warnings,
        )

    # ------------------------------------------------------------------
    # Equity fundamentals, forensic quality, peers
    # ------------------------------------------------------------------

    @application.get(
        "/api/fundamentals/{canonical_id}",
        response_model=ApiResponse[FundamentalsPayload],
    )
    async def get_fundamentals(
        canonical_id: str,
        service: FundamentalsServiceDep,
        refresh: bool = False,
    ) -> ApiResponse[FundamentalsPayload]:
        try:
            result = await service.get_fundamentals(canonical_id, refresh=refresh)
        except FundamentalsServiceError as exc:
            raise ApiError(
                exc.status_code,
                exc.code,
                exc.message,
                retryable=exc.retryable,
            ) from None
        return ApiResponse(
            data=result.payload,
            provenance=result.provenance,
            warnings=result.warnings,
        )

    @application.get(
        "/api/fundamentals/{canonical_id}/peers",
        response_model=ApiResponse[list[PeerRow]],
    )
    async def get_fundamental_peers(
        canonical_id: str,
        service: FundamentalsServiceDep,
    ) -> ApiResponse[list[PeerRow]]:
        try:
            result = await service.get_peer_comparison(canonical_id)
        except FundamentalsServiceError as exc:
            raise ApiError(
                exc.status_code,
                exc.code,
                exc.message,
                retryable=exc.retryable,
            ) from None
        return ApiResponse(
            data=result.rows,
            provenance=result.provenance,
            warnings=result.warnings,
        )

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
    # Indian F&O chain + cash-market flow
    # ------------------------------------------------------------------

    @application.get(
        "/api/fno/chain",
        response_model=ApiResponse[OptionChainPayload],
    )
    async def get_fno_chain(
        service: DerivativesServiceDep,
        underlying: str = "NFO:NIFTY",
        expiry: date | None = None,
    ) -> ApiResponse[OptionChainPayload]:
        started_at = time.perf_counter()
        try:
            result = await service.get_chain(underlying, expiry)
        except ValueError:
            raise ApiError(
                422,
                "VALIDATION_ERROR",
                "Invalid underlying or expiry for option-chain lookup.",
                retryable=False,
            ) from None
        except OptionChainUnavailable as exc:
            raise ApiError(
                503,
                "OPTION_CHAIN_UNAVAILABLE",
                str(exc),
                retryable=True,
            ) from None

        return ApiResponse(
            data=result.payload,
            provenance=_provenance(
                started_at,
                source=result.source,
                tier="cache" if result.freshness == "stale" else "free",
                freshness=result.freshness,
            ),
            warnings=result.warnings,
        )

    @application.get(
        "/api/fno/snapshots",
        response_model=ApiResponse[list[dict[str, Any]]],
    )
    def list_fno_snapshots(
        service: DerivativesServiceDep,
        underlying: str = "NFO:NIFTY",
        trade_date: date | None = None,
    ) -> ApiResponse[list[dict[str, Any]]]:
        started_at = time.perf_counter()
        try:
            canonical = normalize_underlying(underlying)
            timestamps = service.list_snapshot_timestamps(canonical, trade_date)
        except ValueError:
            raise ApiError(
                422,
                "VALIDATION_ERROR",
                "Invalid underlying or trade_date for snapshot lookup.",
                retryable=False,
            ) from None

        data = [
            {"canonical_id": canonical, "snapshot_ts": timestamp}
            for timestamp in timestamps
        ]
        warnings = [] if data else ["No archived snapshots for this session yet."]
        return ApiResponse(
            data=data,
            provenance=_provenance(
                started_at,
                source="parquet-snapshot",
                tier="cache",
                freshness="cached",
            ),
            warnings=warnings,
        )

    @application.get(
        "/api/india/flow/delivery",
        response_model=ApiResponse[list[DeliveryFlowItem]],
    )
    def get_india_delivery_flow(
        service: IndiaFlowServiceDep,
        min_spike: float = 1.5,
        limit: int = 30,
    ) -> ApiResponse[list[DeliveryFlowItem]]:
        started_at = time.perf_counter()
        if min_spike <= 0:
            raise ApiError(
                422,
                "VALIDATION_ERROR",
                "min_spike must be a positive number.",
                retryable=False,
            )
        if limit <= 0:
            raise ApiError(
                422,
                "VALIDATION_ERROR",
                "limit must be a positive integer.",
                retryable=False,
            )
        records = service.get_delivery_spikes(min_spike=min_spike, limit=limit)
        items = [DeliveryFlowItem.model_validate(record) for record in records]
        warnings = (
            []
            if items
            else ["No delivery bhavcopy data is available for the requested filter."]
        )
        return ApiResponse(
            data=items,
            provenance=_provenance(
                started_at,
                source="nse-bhavcopy",
                tier="cache",
                freshness="cached",
            ),
            warnings=warnings,
        )

    @application.get(
        "/api/india/flow/fii-dii",
        response_model=ApiResponse[list[FiiDiiDay]],
    )
    async def get_india_fii_dii(
        service: IndiaFlowServiceDep,
        days: int = 20,
    ) -> ApiResponse[list[FiiDiiDay]]:
        started_at = time.perf_counter()
        if days <= 0:
            raise ApiError(
                422,
                "VALIDATION_ERROR",
                "days must be a positive integer.",
                retryable=False,
            )
        records = await service.refresh_fii_dii(days=days)
        items = [FiiDiiDay.model_validate(record) for record in records]
        fresh = service.last_fii_dii_source == "nse"
        warnings = (
            []
            if items
            else ["FII/DII activity is unavailable from NSE and the local cache."]
        )
        if items and not fresh:
            warnings.append(
                "NSE FII/DII refresh failed; serving the last cached activity."
            )
        return ApiResponse(
            data=items,
            provenance=_provenance(
                started_at,
                source="nse-fii-dii" if fresh else "fii-dii-cache",
                tier="free" if fresh else "cache",
                freshness="delayed" if fresh else "stale",
            ),
            warnings=warnings,
        )

    # ------------------------------------------------------------------
    # Multi-leg payoff, What-If, and margin simulator
    # ------------------------------------------------------------------

    @application.get(
        "/api/fno/payoff/presets",
        response_model=ApiResponse[list[StrategyPresetMeta]],
    )
    def get_payoff_presets() -> ApiResponse[list[StrategyPresetMeta]]:
        started_at = time.perf_counter()
        return ApiResponse(
            data=list_presets(),
            provenance=_provenance(
                started_at,
                source="payoff-engine",
                tier="free",
                freshness="live",
            ),
            warnings=[],
        )

    @application.post(
        "/api/fno/payoff/simulate",
        response_model=ApiResponse[PayoffSimulationResult],
    )
    def simulate_fno_payoff(
        payload: PayoffSimulationRequest,
        contracts: ContractMasterDep,
    ) -> ApiResponse[PayoffSimulationResult]:
        started_at = time.perf_counter()
        try:
            canonical = normalize_underlying(payload.underlying)
            enriched_legs = []
            for leg in payload.legs:
                if leg.lot_size is None:
                    resolved_lot = contracts.get_lot_size(canonical, leg.expiry)
                    leg = leg.model_copy(
                        update={"lot_size": max(int(resolved_lot), 1)}
                    )
                enriched_legs.append(leg)
            enriched_request = payload.model_copy(
                update={"underlying": canonical, "legs": enriched_legs}
            )
            result = simulate_payoff(
                enriched_request,
                contract_master=contracts,
            )
        except ValueError:
            raise ApiError(
                422,
                "VALIDATION_ERROR",
                "Invalid underlying, expiry, or strategy legs for payoff simulation.",
                retryable=False,
            ) from None

        return ApiResponse(
            data=result,
            provenance=_provenance(
                started_at,
                source="payoff-engine",
                tier="free",
                freshness="live",
            ),
            warnings=list(result.warnings),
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
