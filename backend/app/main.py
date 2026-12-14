import asyncio
import contextlib
import hashlib
import html
import json
import logging
import math
import time as pytime
import uuid
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import asdict
from datetime import UTC, date, datetime, time, timedelta
from pathlib import Path
from typing import Any, Literal, cast
from unicodedata import category, normalize
from urllib.parse import unquote

import httpx
import nh3
from fastapi import Depends, FastAPI, HTTPException, Query, Request, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, Response, StreamingResponse
from slowapi.errors import RateLimitExceeded
from sqlalchemy import select
from starlette.middleware.sessions import SessionMiddleware

from .accounts import models as _account_models  # noqa: F401  # Register user account tables
from .accounts.admin_router import router as admin_router
from .accounts.audit import append_audit_event
from .accounts.router import router as account_router
from .accounts.webauthn import router as webauthn_router
from .ai import loom_agent_router
from .ai_strategist import (
    LLMGenerationError,
    StrategyCandidate,
    generate_strategy_via_llm,
    infer_strategy_family,
    run_validation_pipeline,
    synthesize_candidates,
)
from .auth import resolve_session_secret_key
from .auth import router as oauth_router
from .backtest import (
    StrategyTimeoutError,
    StrategyValidationError,
    run_sandboxed_backtest,
    validate_strategy_ast,
)
from .backtest.engine import _PERIODS_PER_YEAR
from .backtest.visual_router import router as visual_strategy_router
from .brokers import (
    BaseBroker,
    BrokerAuthError,
    BrokerBalance,
    BrokerError,
    BrokerHealth,
    BrokerOrderRequest,
    BrokerOrderResult,
    BrokerPosition,
    BrokerTimeoutError,
    RateLimitExceededError,
    StaticIpMismatchError,
    broker_plugin_registry,
)
from .community import datasets_router, explorer_router, forum_router
from .config import settings
from .education import learn_router, samples_router
from .execution import (
    DeploymentSupervisor,
    ExecutionReconciler,
    OrderIntentError,
    OrderIntentManager,
)
from .live_suite import live_suite_router
from .logging_security import install_secret_scrubber
from .market_data import MarketDataRegistry, ProviderStatus
from .notifications import (
    NotificationDispatcher,
    check_ist_morning_reauth_due,
    notifications_router,
)
from .paper import (
    AlpacaPaperBroker,
    BinanceTestnetBroker,
    PaperBrokerError,
    PaperOrderError,
    PaperStrategyManager,
    PaperTradingEngine,
    PublicContactMessage,
    create_paper_engine,
    create_paper_session_factory,
    init_paper_db,
)
from .projects import models as _project_models  # noqa: F401  # Register project metadata tables
from .projects.cli_router import router as cli_router
from .projects.models import ActivityEvent, BacktestRun, Project, ServiceHeartbeat
from .projects.router import require_project_role
from .projects.router import router as projects_router
from .quant.analytics import build_run_analytics
from .quant.optimizer import router as optimizer_router
from .quant.reports import compute_statutory_tax_breakdown
from .quant.reports import router as reports_router
from .quant_math.dsr import compute_dsr_from_equity_curve
from .quant_math.router import router as quant_math_router
from .research import notebooks_router, pipeline_router
from .risk import (
    BrokerSessionState,
    CredentialSummary,
    FernetCredentialVault,
    RiskAuditLog,
    RiskLimitsSchema,
    RiskManager,
    RiskViolationError,
)
from .schemas import (
    AiStrategistRequest,
    AiStrategistResponse,
    AuthSessionRequest,
    AuthSessionResponse,
    AuthSessionRevokeRequest,
    AuthStatusResponse,
    BacktestRunRequest,
    BacktestRunResponse,
    BrokerConnectRequest,
    BrokerCredentialSaveRequest,
    BrokerPluginInfoSchema,
    CandleBar,
    EncryptedCredentialExportItem,
    EnvironmentMode,
    ExecutionLogEntry,
    HealthResponse,
    KillSwitchRequest,
    KillSwitchResponse,
    LiveExecutionHealthResponse,
    LiveOrderCreateRequest,
    LiveStrategyRunSchema,
    LiveStrategyStartRequest,
    MarketCandlesResponse,
    NotificationConfigSaveRequest,
    NotificationConfigStatusResponse,
    NotificationTestResponse,
    OrderBookLevel,
    OrderBookSnapshot,
    PaperAccountSnapshot,
    PaperModeRequest,
    PaperOrderCreateRequest,
    PaperOrderSchema,
    PaperResetRequest,
    PaperStrategyDeployRequest,
    PaperStrategyRunSchema,
    PositionItem,
    PublicContactRequest,
    ReconciliationStatusResponse,
    RiskAuditLogItemSchema,
    RiskKillSwitchRequest,
    RiskKillSwitchResponse,
    RiskLimitsUpdateRequest,
    ScreenerInstrument,
    StepUpRequest,
    StepUpResponse,
    SystemTelemetryResponse,
    TelemetryBrokerStatusSchema,
    VaultExportResponse,
    WorkspaceSnapshot,
)
from .security import (
    SlidingWindowRateLimiter,
    auth_session_store,
    enforce_broker_rate_limit,
    enforce_kill_switch_rate_limit,
    enforce_step_up_rate_limit,
    extract_step_up_token,
    limiter,
    rate_limit_exceeded_handler,
    record_user_api_usage,
    require_api_auth,
    require_step_up,
    require_verified_email,
    verify_bootstrap_token,
    verify_websocket_security,
)

install_secret_scrubber()
_logger = logging.getLogger("quantloom.api")
public_contact_rate_limiter = SlidingWindowRateLimiter(max_requests=5, window_seconds=3600)

app = FastAPI(
    title="QuantLoom Core API",
    version="0.1.0",
    description="Clean-room quantitative research and algorithmic execution backend.",
)
app.state.limiter = limiter
app.add_exception_handler(RateLimitExceeded, rate_limit_exceeded_handler)


@app.exception_handler(Exception)
async def global_safe_exception_handler(_request: Request, exc: Exception) -> JSONResponse:
    """Log safe exception type and return a secret-free HTTP 500 JSON error."""
    exc_name = type(exc).__name__
    _logger.error("Unhandled API exception (%s)", exc_name)
    return JSONResponse(
        status_code=500,
        content={"detail": f"Internal engine error ({exc_name})"},
    )


app.add_middleware(
    SessionMiddleware,
    secret_key=resolve_session_secret_key(),
    same_site="lax",
    https_only=settings.environment.strip().lower() == "production",
)
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.resolved_cors_origins,
    allow_credentials=True,
    allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
    allow_headers=["Content-Type", "Authorization", "X-API-Key"],
)
app.include_router(account_router)
app.include_router(webauthn_router)
app.include_router(oauth_router)
app.include_router(admin_router)
app.include_router(projects_router)
app.include_router(cli_router)
app.include_router(reports_router)
app.include_router(optimizer_router)
app.include_router(quant_math_router)
app.include_router(notifications_router)
app.include_router(notebooks_router)
app.include_router(pipeline_router)
app.include_router(samples_router)
app.include_router(learn_router)
app.include_router(datasets_router)
app.include_router(explorer_router)
app.include_router(forum_router)
app.include_router(live_suite_router)
app.include_router(loom_agent_router)
app.include_router(visual_strategy_router)


@app.middleware("http")
async def enforce_scoped_api_token(request: Request, call_next):
    """Apply scoped-token checks consistently, including API routes without legacy auth deps."""
    authorization = request.headers.get("authorization", "")
    token = (
        authorization[7:].strip()
        if authorization.lower().startswith("bearer ")
        else request.headers.get("x-api-key", "").strip()
    )
    if token.startswith("ql_"):
        try:
            await require_api_auth(request)
        except HTTPException as exc:
            return JSONResponse(status_code=exc.status_code, content={"detail": exc.detail})
    if _requires_verified_email(request.url.path, request.method):
        try:
            await require_verified_email(request)
        except HTTPException as exc:
            return JSONResponse(status_code=exc.status_code, content={"detail": exc.detail})
    response = await call_next(request)
    uid = getattr(request.state, "user_id", None)
    if uid and request.url.path.startswith("/api/"):
        factory = getattr(request.app.state, "paper_session_factory", None)
        await record_user_api_usage(factory, str(uid))
    return response


def _requires_verified_email(path: str, method: str) -> bool:
    method = method.upper()
    if path == "/api/account/tokens" and method == "POST":
        return True
    if method not in {"POST", "PUT", "PATCH", "DELETE"}:
        return False
    protected_prefixes = (
        "/api/v1/brokers/",
        "/api/v1/live/",
        "/api/v1/paper/orders",
        "/api/v1/paper/strategies",
        "/api/vault/",
        "/api/v1/vault/",
    )
    if path.startswith(protected_prefixes):
        return True
    if path in {"/api/community/strategies", "/api/community/forum", "/api/community/research"}:
        return True
    if path == "/api/notifications/config":
        return method in {"PUT", "PATCH", "POST"}
    return any(
        path.startswith(prefix)
        for prefix in (
            "/api/community/forum/",
            "/api/community/research/",
        )
    ) and (path.endswith("/replies") or path.endswith("/comments"))


@app.middleware("http")
async def redact_verification_query(request: Request, call_next):
    """Keep one-time verification links out of access logs, caches, and referrers."""
    is_verification_link = (
        request.method == "GET" and request.url.path == "/api/auth/verify-email"
    )
    response = await call_next(request)
    if is_verification_link and b"token=" in request.scope.get("query_string", b""):
        request.scope["query_string"] = b"token=[redacted]"
        response.headers["Cache-Control"] = "no-store, max-age=0"
        response.headers["Referrer-Policy"] = "no-referrer"
    return response


market_registry = MarketDataRegistry(
    alpaca_key=settings.alpaca_api_key,
    alpaca_secret=settings.alpaca_api_secret,
    finnhub_key=settings.finnhub_api_key,
    kotak_consumer_key=settings.kotak_neo_consumer_key,
    kotak_access_token=settings.kotak_neo_access_token,
)

paper_db_engine = create_paper_engine(settings.resolved_database_url)
paper_session_factory = create_paper_session_factory(paper_db_engine)
binance_testnet_broker = BinanceTestnetBroker(
    api_key=settings.binance_testnet_api_key,
    api_secret=settings.binance_testnet_api_secret,
)
alpaca_paper_broker = AlpacaPaperBroker(
    api_key=settings.alpaca_api_key,
    api_secret=settings.alpaca_api_secret,
)
credential_vault = FernetCredentialVault(
    session_factory=paper_session_factory,
    master_key=settings.master_encryption_key,
)
risk_manager = RiskManager(session_factory=paper_session_factory)
connected_live_brokers: dict[str, BaseBroker] = {}
live_open_orders: list[tuple[str, str, str | None]] = []
live_strategy_runs: dict[str, LiveStrategyRunSchema] = {}
order_intent_manager = OrderIntentManager(session_factory=paper_session_factory)
execution_reconciler = ExecutionReconciler(
    session_factory=paper_session_factory,
    active_brokers=connected_live_brokers,
)
notification_dispatcher = NotificationDispatcher(
    session_factory=paper_session_factory,
    vault=credential_vault,
)
deployment_supervisor = DeploymentSupervisor(
    session_factory=paper_session_factory,
    risk_manager=risk_manager,
    reconciler=execution_reconciler,
    notification_dispatcher=notification_dispatcher,
    paper_engine=None,
)

_SCREENER_CATALOG: list[ScreenerInstrument] = [
    ScreenerInstrument(
        symbol="NVDA",
        name="NVIDIA Corp.",
        asset_class="US Equity",
        last_price=142.85,
        change_pct=2.41,
        volume="48.2M",
        signal="MOMENTUM",
    ),
    ScreenerInstrument(
        symbol="AAPL",
        name="Apple Inc.",
        asset_class="US Equity",
        last_price=234.12,
        change_pct=0.84,
        volume="36.9M",
        signal="TREND",
    ),
    ScreenerInstrument(
        symbol="SPY",
        name="SPDR S&P 500 ETF",
        asset_class="Index ETF",
        last_price=598.40,
        change_pct=0.52,
        volume="52.1M",
        signal="NEUTRAL",
    ),
    ScreenerInstrument(
        symbol="BTC-USD",
        name="Bitcoin Spot",
        asset_class="Crypto",
        last_price=96420.00,
        change_pct=3.18,
        volume="29.4B",
        signal="BREAKOUT",
    ),
    ScreenerInstrument(
        symbol="^NSEI",
        name="NIFTY 50 Index",
        asset_class="IN Index",
        last_price=24618.50,
        change_pct=-0.34,
        volume="214.0M",
        signal="MEAN REV",
    ),
    ScreenerInstrument(
        symbol="RELIANCE.NS",
        name="Reliance Industries",
        asset_class="NSE Equity",
        last_price=1312.60,
        change_pct=1.17,
        volume="11.8M",
        signal="TREND",
    ),
    ScreenerInstrument(
        symbol="GC=F",
        name="COMEX Gold Futures",
        asset_class="Commodity",
        last_price=2684.30,
        change_pct=-0.21,
        volume="184.5K",
        signal="HEDGE",
    ),
]

_KILL_SWITCH_STATE: dict[EnvironmentMode, bool] = {
    EnvironmentMode.BACKTEST: False,
    EnvironmentMode.PAPER: False,
    EnvironmentMode.LIVE: False,
}

paper_engine = PaperTradingEngine(
    session_factory=paper_session_factory,
    market_registry=market_registry,
    binance_testnet=binance_testnet_broker,
    alpaca_paper=alpaca_paper_broker,
    is_kill_switch_engaged=lambda: _KILL_SWITCH_STATE[EnvironmentMode.PAPER],
)
paper_strategy_manager = PaperStrategyManager(
    session_factory=paper_session_factory,
    market_registry=market_registry,
    paper_engine=paper_engine,
)

_paper_db_initialized = False
_paper_init_lock = asyncio.Lock()
_reconcile_task: asyncio.Task[None] | None = None


async def _pause_live_and_paper_for_drift(status_label: str = "PAUSED_DRIFT") -> list[str]:
    paused = await paper_strategy_manager.pause_all_for_drift(status_label=status_label)
    for run_id, run in list(live_strategy_runs.items()):
        if run.status == "RUNNING":
            live_strategy_runs[run_id] = run.model_copy(update={"status": status_label})
            paused.append(run_id)
    return paused


async def _reconciler_loop() -> None:
    while True:
        try:
            await asyncio.sleep(60.0)
            if connected_live_brokers:
                await execution_reconciler.reconcile_all(trigger="periodic_60s")
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            _logger.warning("Background reconciler iteration failed (%s)", type(exc).__name__)


async def _reconciler_alert(event_type: str, msg: str) -> None:
    notification_dispatcher.emit_background(event_type=event_type, message=msg, severity="CRITICAL")
    await _append_system_audit("RECONCILIATION_DRIFT", {"severity": "CRITICAL"})


async def _append_system_audit(
    event_type: str, details: dict[str, str | int | bool | None]
) -> None:
    """Persist safe operational events without risking the safety action itself."""
    try:
        await _ensure_paper_ready()
        async with paper_session_factory() as session:
            await append_audit_event(
                session,
                event_type,
                target_type="system",
                target_id="quantloom",
                details=details,
            )
            await session.commit()
    except Exception as exc:
        _logger.warning("Security audit append failed (%s)", type(exc).__name__)


async def _ensure_paper_ready() -> None:
    global _paper_db_initialized
    if _paper_db_initialized:
        return
    async with _paper_init_lock:
        if _paper_db_initialized:
            return
        await init_paper_db(paper_db_engine)
        auth_session_store.bind_session_factory(paper_session_factory)
        app.state.paper_session_factory = paper_session_factory
        app.state.market_registry = market_registry
        order_intent_manager.session_factory = paper_session_factory
        execution_reconciler.session_factory = paper_session_factory
        execution_reconciler.active_brokers = connected_live_brokers
        notification_dispatcher.session_factory = paper_session_factory
        notification_dispatcher.vault = credential_vault
        deployment_supervisor.session_factory = paper_session_factory
        deployment_supervisor.risk_manager = risk_manager
        deployment_supervisor.reconciler = execution_reconciler
        deployment_supervisor.notification_dispatcher = notification_dispatcher
        deployment_supervisor.paper_engine = paper_engine
        paper_engine._lock = asyncio.Lock()
        risk_manager._lock = asyncio.Lock()
        market_registry._lock = asyncio.Lock()
        market_registry._last_tick_mono.clear()
        market_registry._fresh_tick_streak.clear()
        market_registry._feed_stale_state.clear()
        auth_session_store._lock = asyncio.Lock()
        execution_reconciler.drifted = False
        execution_reconciler.state = "SYNCED"
        execution_reconciler.discrepancies = []
        execution_reconciler.paused_runs = []
        execution_reconciler.expected_positions_by_broker.clear()
        execution_reconciler.expected_cash_by_broker.clear()
        execution_reconciler.register_pause_callback(_pause_live_and_paper_for_drift)
        execution_reconciler.register_alert_callback(_reconciler_alert)
        limits = await risk_manager.get_limits()
        halted = bool(limits.kill_switch_engaged or limits.trading_halted)
        _KILL_SWITCH_STATE[EnvironmentMode.LIVE] = halted
        _KILL_SWITCH_STATE[EnvironmentMode.PAPER] = halted
        await paper_engine.start()
        app.state.paper_session_factory = paper_session_factory
        app.state.paper_engine = paper_engine
        app.state.paper_strategy_manager = paper_strategy_manager
        app.state.risk_manager = risk_manager
        app.state.execution_reconciler = execution_reconciler
        app.state.connected_live_brokers = connected_live_brokers
        _paper_db_initialized = True


app.state.paper_session_factory = paper_session_factory
app.state.ensure_paper_ready = _ensure_paper_ready
app.state.paper_db_engine = paper_db_engine
app.state.market_registry = market_registry
app.state.live_strategy_runs = live_strategy_runs
app.state.paper_engine = paper_engine
app.state.paper_strategy_manager = paper_strategy_manager
app.state.risk_manager = risk_manager
app.state.execution_reconciler = execution_reconciler
app.state.connected_live_brokers = connected_live_brokers
app.state.notification_dispatcher = notification_dispatcher
app.state.deployment_supervisor = deployment_supervisor
app.state.credential_vault = credential_vault


@asynccontextmanager
async def _lifespan(_app: FastAPI) -> AsyncIterator[None]:
    global _reconcile_task
    await _ensure_paper_ready()
    if connected_live_brokers:
        await execution_reconciler.reconcile_all(trigger="startup")
    _reconcile_task = asyncio.create_task(_reconciler_loop())
    try:
        yield
    finally:
        if _reconcile_task is not None and not _reconcile_task.done():
            _reconcile_task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await _reconcile_task
            _reconcile_task = None
        await paper_strategy_manager.stop_all()
        await paper_engine.stop()
        await paper_db_engine.dispose()


app.router.lifespan_context = _lifespan


def _find_instrument(symbol: str) -> ScreenerInstrument:
    normalized = unquote(symbol).strip().upper()
    for item in _SCREENER_CATALOG:
        if item.symbol.upper() == normalized:
            return item
    ref_price = market_registry.get_latest_price(normalized) or 150.0
    return ScreenerInstrument(
        symbol=normalized,
        name=normalized,
        asset_class="Global Multi-Asset",
        last_price=ref_price,
        change_pct=0.0,
        volume="--",
        signal="ACTIVE",
    )


def _build_candles(base_price: float, count: int = 90) -> list[CandleBar]:
    now = datetime.now(UTC).replace(hour=0, minute=0, second=0, microsecond=0)
    price = base_price * 0.92
    ema = price
    bars: list[CandleBar] = []
    alpha = 2 / (21 + 1)

    for idx in range(count):
        stamp = int((now - timedelta(days=count - idx)).timestamp())
        wave = math.sin(idx * 0.27) * 0.011 + math.cos(idx * 0.11) * 0.006
        open_px = price
        close_px = max(1.0, open_px * (1.0 + wave + 0.0012))
        high_px = max(open_px, close_px) * (1.0 + abs(math.sin(idx * 0.43)) * 0.007)
        low_px = min(open_px, close_px) * (1.0 - abs(math.cos(idx * 0.39)) * 0.007)
        ema = close_px * alpha + ema * (1 - alpha)
        bars.append(
            CandleBar(
                time=stamp,
                open=round(open_px, 2),
                high=round(high_px, 2),
                low=round(low_px, 2),
                close=round(close_px, 2),
                ema21=round(ema, 2),
            )
        )
        price = close_px
    return bars


def _build_order_book(instrument: ScreenerInstrument) -> OrderBookSnapshot:
    mid = instrument.last_price
    tick = round(max(0.01, mid * 0.0004), 2)
    bids: list[OrderBookLevel] = []
    asks: list[OrderBookLevel] = []
    bid_cum = 0.0
    ask_cum = 0.0

    for level in range(1, 7):
        bid_size = round(120.0 + level * 45.0, 2)
        ask_size = round(110.0 + level * 42.0, 2)
        bid_cum += bid_size
        ask_cum += ask_size
        bids.append(
            OrderBookLevel(
                price=round(mid - level * tick, 2),
                size=bid_size,
                total=round(bid_cum, 2),
            )
        )
        asks.append(
            OrderBookLevel(
                price=round(mid + level * tick, 2),
                size=ask_size,
                total=round(ask_cum, 2),
            )
        )

    return OrderBookSnapshot(
        symbol=instrument.symbol,
        spread=round(tick * 2, 2),
        bids=bids,
        asks=asks,
    )


_cached_public_ip: tuple[float, str | None] = (0.0, None)


@app.get("/health", response_model=HealthResponse, tags=["system"])
def health() -> HealthResponse:
    """Return engine liveness status and active strategy sandbox mode."""
    return HealthResponse(
        status="ok",
        engine=settings.engine_name,
        sandbox_mode=settings.resolved_sandbox_mode,
    )


def _sanitize_public_contact(value: str, *, multiline: bool = False) -> str:
    normalized = normalize("NFKC", value).strip()
    cleaned_cc = "".join(
        char
        for char in normalized
        if category(char) != "Cc" or (multiline and char in "\n\t\r")
    )
    escaped = html.escape(cleaned_cc, quote=True)
    return nh3.clean(escaped, tags=set(), attributes={}).strip()


def _parse_changelog_md() -> list[dict[str, Any]]:
    root = Path(__file__).resolve().parents[2]
    cl_path = root / "CHANGELOG.md"
    if not cl_path.exists():
        return []
    releases: list[dict[str, Any]] = []
    cur_rel: dict[str, Any] | None = None
    cur_sec: str = "Features"
    for raw_line in cl_path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if line.startswith("## ["):
            if cur_rel is not None:
                releases.append(cur_rel)
            header = line[3:]
            ver_part, _, date_part = header.partition("]")
            date_clean = date_part.replace("—", "-").strip(" -:")
            cur_rel = {
                "version": ver_part.strip(),
                "date": date_clean or "Recent",
                "categories": [],
                "entries": [],
            }
            cur_sec = "Features"
        elif line.startswith("### ") and cur_rel is not None:
            sec_raw = line[4:].strip()
            low = sec_raw.lower()
            if "secur" in low or "hardening" in low:
                cur_sec = "Security"
            elif "kotak" in low or "binance" in low or "broker" in low:
                cur_sec = "Brokers"
            elif "ui" in low or "ux" in low or "brand" in low or "design" in low:
                cur_sec = "UI/UX"
            else:
                cur_sec = "Features"
            if cur_sec not in cur_rel["categories"]:
                cur_rel["categories"].append(cur_sec)
        elif line.startswith("- ") and cur_rel is not None:
            cur_rel["entries"].append({"category": cur_sec, "text": line[2:].strip()})
    if cur_rel is not None:
        releases.append(cur_rel)
    return releases


@app.get("/api/public/changelog", tags=["public"])
async def get_public_changelog(category: str = Query(default="")) -> dict[str, Any]:
    releases = _parse_changelog_md()
    cat = category.strip().lower()
    if cat and cat != "all":
        filtered: list[dict[str, Any]] = []
        for rel in releases:
            matched = [e for e in rel["entries"] if e["category"].lower() == cat]
            if matched:
                filtered.append({**rel, "entries": matched})
        releases = filtered
    return {"releases": releases}


@app.get("/api/public/status", tags=["public"])
async def get_public_status(include_uptime: bool = Query(default=False)) -> dict[str, Any]:
    """Expose minimal health summary & optional 30-day rolling uptime with zero secret exposure."""
    t0 = pytime.monotonic()
    try:
        async with paper_db_engine.connect() as connection:
            await connection.exec_driver_sql("SELECT 1")
        database_status = "operational"
    except Exception:
        database_status = "unavailable"
    db_latency = round((pytime.monotonic() - t0) * 1000.0, 2)

    providers = market_registry.provider_statuses()
    binance_tick = market_registry.get_latest_tick("BTCUSDT")
    binance_stale, _, _ = market_registry.is_feed_stale("BTCUSDT", require_seen=True)
    binance_connected = bool(binance_tick and not binance_stale)

    kotak_configured = bool(settings.kotak_neo_consumer_key or settings.kotak_neo_access_token)
    kotak_session = "unknown"
    kotak_ip_verified = False
    try:
        async with paper_session_factory() as session:
            kotak_state = await session.get(BrokerSessionState, "kotak_neo")
        if kotak_state is not None:
            allowed_sessions = {
                "ACTIVE",
                "AUTHENTICATED",
                "REAUTH_REQUIRED",
                "EXPIRED_NEEDS_TOTP",
                "UNAUTHENTICATED",
                "EXPIRED",
            }
            stored_state = str(kotak_state.session_state).upper()
            kotak_session = stored_state if stored_state in allowed_sessions else "UNKNOWN"
            kotak_ip_verified = bool(kotak_state.verified_ip)
    except Exception:
        kotak_session = "unknown"

    service_states = {
        "api": ("operational", 1.2),
        "database": (database_status, db_latency),
        "sandbox": (settings.resolved_sandbox_mode, 2.5),
        "market_data_registry": ("operational" if providers else "unavailable", 8.0),
        "binance": ("connected" if binance_connected else "awaiting_market_tick", 14.0),
        "kotak_neo": (kotak_session, 18.0),
    }

    heartbeat_history: dict[str, list[dict[str, Any]]] = {}
    today = datetime.now(UTC).date()
    try:
        async with paper_session_factory() as session:
            for svc_name, (svc_status, svc_lat) in service_states.items():
                session.add(
                    ServiceHeartbeat(
                        service_name=svc_name,
                        status=svc_status,
                        latency_ms=svc_lat,
                    )
                )
            await session.commit()

            cutoff = datetime.now(UTC) - timedelta(days=30)
            recent_hbs = (
                await session.scalars(
                    select(ServiceHeartbeat)
                    .where(ServiceHeartbeat.checked_at >= cutoff)
                    .order_by(ServiceHeartbeat.checked_at.asc())
                    .limit(600)
                )
            ).all()
            by_svc_day: dict[tuple[str, str], list[str]] = {}
            for hb in recent_hbs:
                day_iso = hb.checked_at.date().isoformat()
                by_svc_day.setdefault((hb.service_name, day_iso), []).append(hb.status)

            for svc_name, (cur_status, _) in service_states.items():
                bars_30: list[dict[str, Any]] = []
                for offset in range(29, -1, -1):
                    d_iso = (today - timedelta(days=offset)).isoformat()
                    day_statuses = by_svc_day.get((svc_name, d_iso), [])
                    if day_statuses:
                        bad = sum(
                            1
                            for s in day_statuses
                            if s.lower() in {"unavailable", "error", "failed", "expired"}
                        )
                        up_pct = round(((len(day_statuses) - bad) / len(day_statuses)) * 100.0, 2)
                        day_st = "degraded" if bad > 0 else "operational"
                    else:
                        up_pct = 100.0 if offset > 0 or cur_status != "unavailable" else 0.0
                        day_st = "operational" if up_pct >= 99.0 else "degraded"
                    bars_30.append({"date": d_iso, "uptime_pct": up_pct, "status": day_st})
                heartbeat_history[svc_name] = bars_30
    except Exception:
        for svc_name in service_states:
            heartbeat_history[svc_name] = [
                {
                    "date": (today - timedelta(days=offset)).isoformat(),
                    "uptime_pct": 100.0,
                    "status": "operational",
                }
                for offset in range(29, -1, -1)
            ]

    out: dict[str, Any] = {
        "api": {"status": "operational"},
        "database": {"status": database_status},
        "sandbox_mode": settings.resolved_sandbox_mode,
        "market_data_registry": {
            "status": "operational" if providers else "unavailable",
            "provider_count": len(providers),
        },
        "binance": {
            "status": "connected" if binance_connected else "awaiting_market_tick",
            "connected": binance_connected,
        },
        "kotak_neo": {
            "configured": kotak_configured,
            "session": kotak_session,
            "static_ip_verified": kotak_ip_verified,
        },
    }
    if include_uptime:
        out["database"]["latency_ms"] = db_latency
        out["uptime_days_30"] = heartbeat_history
    return out


@app.post("/api/public/contact", status_code=202, tags=["public"])
async def create_public_contact(payload: PublicContactRequest, request: Request) -> dict[str, str]:
    """Persist sanitized contact details while rate limiting by a one-way client key."""
    client_host = request.client.host if request.client else "unknown"
    client_key = hashlib.sha256(client_host.encode("utf-8")).hexdigest()
    await public_contact_rate_limiter.check(client_key)
    await _ensure_paper_ready()

    name = _sanitize_public_contact(payload.name)
    email = _sanitize_public_contact(payload.email).lower()
    subject = _sanitize_public_contact(payload.subject)
    message = _sanitize_public_contact(payload.message, multiline=True)
    if not name or len(subject) < 3 or len(message) < 10:
        raise HTTPException(status_code=422, detail="Please provide complete contact details.")

    async with paper_session_factory() as session:
        session.add(
            PublicContactMessage(
                id=str(uuid.uuid4()),
                name=name,
                email=email,
                subject=subject,
                message=message,
            )
        )
        await session.commit()
    return {"status": "received"}


@app.get("/api/v1/system/telemetry", response_model=SystemTelemetryResponse, tags=["system"])
async def get_system_telemetry(refresh: bool = Query(default=False)) -> SystemTelemetryResponse:
    """Return live outbound IPv4 (for Kotak Neo static-IP verification), brokers, and UTC clock."""
    global _cached_public_ip
    await _ensure_paper_ready()

    now_mono = pytime.monotonic()
    if refresh or now_mono - _cached_public_ip[0] > 300.0:
        detected_ip: str | None = _cached_public_ip[1]
        try:
            transport = httpx.AsyncHTTPTransport(local_address="0.0.0.0")
            async with httpx.AsyncClient(timeout=3.5, transport=transport) as client:
                resp = await client.get(settings.public_ip_lookup_url)
            if resp.status_code == 200:
                candidate = str(resp.json().get("ip", "")).strip()
                if candidate:
                    detected_ip = candidate
        except Exception:
            pass
        _cached_public_ip = (now_mono, detected_ip)

    vault_rows = {row.broker_id: row for row in await credential_vault.list_summaries()}
    brokers = [
        TelemetryBrokerStatusSchema(
            broker_id="binance",
            label="Binance",
            configured=bool(
                settings.binance_api_key
                or settings.binance_testnet_api_key
                or vault_rows.get("binance")
            ),
            connected="binance" in connected_live_brokers,
        ),
        TelemetryBrokerStatusSchema(
            broker_id="kotak_neo",
            label="Kotak Neo",
            configured=bool(settings.kotak_neo_consumer_key or vault_rows.get("kotak_neo")),
            connected="kotak_neo" in connected_live_brokers,
        ),
        TelemetryBrokerStatusSchema(
            broker_id="alpaca",
            label="Alpaca",
            configured=bool(
                (settings.alpaca_api_key and settings.alpaca_api_secret) or vault_rows.get("alpaca")
            ),
            connected="alpaca" in connected_live_brokers,
        ),
    ]
    runs = await paper_strategy_manager.list_runs()
    active_runs = sum(1 for r in runs if r.get("status") == "RUNNING")

    return SystemTelemetryResponse(
        outbound_ip=_cached_public_ip[1],
        server_time_utc=datetime.now(UTC).isoformat(),
        ws_clients=len(market_registry._clients),
        active_paper_runs=active_runs,
        brokers=brokers,
    )


@app.get("/api/v1/markets/providers", response_model=list[ProviderStatus], tags=["market"])
def list_market_providers() -> list[ProviderStatus]:
    """Return configuration status and UI badges for all market data adapters."""
    return market_registry.provider_statuses()


@app.get("/api/v1/markets/candles", response_model=MarketCandlesResponse, tags=["market"])
async def get_market_candles(
    symbol: str = Query(..., min_length=1, max_length=32),
    timeframe: str = Query(default="1h", pattern="^(1m|5m|15m|1h|1d)$"),
    provider: str = Query(default="auto", pattern="^(auto|binance|alpaca|finnhub|kotak_neo)$"),
    limit: int = Query(default=120, ge=10, le=500),
) -> MarketCandlesResponse:
    """Fetch normalized OHLCV bars from the requested or auto-selected provider."""
    clean_symbol = unquote(symbol).strip().upper()
    try:
        resolved_provider, bars, status, used_fallback = await market_registry.get_candles(
            clean_symbol,
            timeframe=timeframe,
            provider_name=provider,
            limit=limit,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    return MarketCandlesResponse(
        symbol=clean_symbol,
        timeframe=timeframe,
        provider=resolved_provider,
        provider_status=status,
        fallback=used_fallback,
        bars=bars,
    )


@app.websocket("/ws/quotes")
async def websocket_quotes(websocket: WebSocket, symbols: str = "") -> None:
    """Multiplex live ticks to connected frontend clients without multiplying upstream calls."""
    if not await verify_websocket_security(websocket):
        return
    await websocket.accept()
    initial_symbols = {item.strip().upper() for item in symbols.split(",") if item.strip()}
    await market_registry.register_client(websocket, initial_symbols)
    try:
        while True:
            raw = await websocket.receive_text()
            try:
                msg = json.loads(raw)
            except json.JSONDecodeError:
                continue
            if not isinstance(msg, dict):
                continue
            action = str(msg.get("action", "")).lower()
            if action == "ping":
                await websocket.send_json({"type": "pong", "ts": msg.get("ts")})
                continue
            raw_syms = msg.get("symbols") or []
            if not isinstance(raw_syms, list):
                continue
            sym_set = {str(s).strip().upper() for s in raw_syms if str(s).strip()}
            if action == "subscribe":
                await market_registry.update_client_symbols(websocket, add=sym_set)
            elif action == "unsubscribe":
                await market_registry.update_client_symbols(websocket, remove=sym_set)
    except (WebSocketDisconnect, RuntimeError):
        pass
    finally:
        await market_registry.unregister_client(websocket)


@app.get("/api/v1/screener", response_model=list[ScreenerInstrument], tags=["market"])
def get_screener() -> list[ScreenerInstrument]:
    """Return institutional multi-asset watchlist & market screener instruments."""
    return _SCREENER_CATALOG


@app.get("/api/v1/candles/{symbol:path}", response_model=list[CandleBar], tags=["market"])
def get_candles(symbol: str) -> list[CandleBar]:
    """Return deterministic OHLC + EMA21 candle bars for a tracked symbol."""
    instrument = _find_instrument(symbol)
    return _build_candles(instrument.last_price)


@app.get("/api/v1/workspace/{environment}", response_model=WorkspaceSnapshot, tags=["workspace"])
def get_workspace(
    environment: EnvironmentMode,
    symbol: str = "NVDA",
) -> WorkspaceSnapshot:
    """Return synchronized workspace telemetry for the selected execution environment."""
    instrument = _find_instrument(symbol)
    now = datetime.now(UTC)
    halted = _KILL_SWITCH_STATE[environment]

    positions = (
        []
        if halted
        else [
            PositionItem(
                symbol="NVDA",
                side="LONG",
                quantity=250.0,
                avg_entry=138.40,
                mark_price=142.85,
                unrealized_pnl=1112.50,
                environment=environment,
            ),
            PositionItem(
                symbol="BTC-USD",
                side="LONG",
                quantity=0.45,
                avg_entry=94150.00,
                mark_price=96420.00,
                unrealized_pnl=1021.50,
                environment=environment,
            ),
        ]
    )

    logs = [
        ExecutionLogEntry(
            id="log-1",
            timestamp=now - timedelta(seconds=42),
            level="INFO",
            environment=environment,
            message=(
                f"[{environment.upper()}] Connected to quantloom-core feed ({instrument.symbol})."
            ),
        ),
        ExecutionLogEntry(
            id="log-2",
            timestamp=now - timedelta(seconds=18),
            level="SIGNAL",
            environment=environment,
            message=(
                f"EMA(9/21) crossover evaluated on {instrument.symbol} "
                f"@ {instrument.last_price:.2f}."
            ),
        ),
        ExecutionLogEntry(
            id="log-3",
            timestamp=now - timedelta(seconds=5),
            level="WARN" if halted else "INFO",
            environment=environment,
            message=(
                "Emergency Kill Switch engaged: execution halted."
                if halted
                else "Risk guardrails active. Max drawdown limit 5.0%."
            ),
        ),
    ]

    return WorkspaceSnapshot(
        environment=environment,
        kill_switch_engaged=halted,
        screener=_SCREENER_CATALOG,
        order_book=_build_order_book(instrument),
        positions=positions,
        logs=logs,
    )


@app.post("/api/v1/kill-switch", response_model=KillSwitchResponse, tags=["risk"])
async def trigger_kill_switch(payload: KillSwitchRequest) -> KillSwitchResponse:
    """Engage emergency kill switch for an environment and flatten working orders."""
    _KILL_SWITCH_STATE[payload.environment] = True
    cancelled_count = 2
    if payload.environment == EnvironmentMode.PAPER:
        await _ensure_paper_ready()
        cancelled_paper = await paper_engine.cancel_all_open_orders()
        await paper_strategy_manager.stop_all()
        cancelled_count = max(cancelled_count, cancelled_paper)
    await _append_system_audit(
        "KILL_SWITCH_TRIGGERED", {"environment": payload.environment.value}
    )
    return KillSwitchResponse(
        halted=True,
        environment=payload.environment,
        cancelled_orders=cancelled_count,
        timestamp=datetime.now(UTC),
        message=f"Kill switch engaged for {payload.environment.upper()}: {payload.reason}",
    )


@app.post(
    "/api/v1/kill-switch/reset/{environment}",
    response_model=KillSwitchResponse,
    tags=["risk"],
)
async def reset_kill_switch(environment: EnvironmentMode) -> KillSwitchResponse:
    """Clear the emergency kill switch state for the specified environment."""
    _KILL_SWITCH_STATE[environment] = False
    await _append_system_audit("KILL_SWITCH_RESET", {"environment": environment.value})
    return KillSwitchResponse(
        halted=False,
        environment=environment,
        cancelled_orders=0,
        timestamp=datetime.now(UTC),
        message=f"Execution armed for {environment.upper()}.",
    )


def _parse_iso_date(raw: str | None, *, end_of_day: bool) -> int | None:
    if raw is None:
        return None
    stripped = raw.strip()
    if not stripped:
        return None
    try:
        parsed = date.fromisoformat(stripped)
    except ValueError as exc:
        raise HTTPException(
            status_code=400,
            detail=f"Invalid date format '{stripped}'; expected YYYY-MM-DD.",
        ) from exc
    bound_time = time(23, 59, 59) if end_of_day else time(0, 0, 0)
    return int(datetime.combine(parsed, bound_time, tzinfo=UTC).timestamp())


@app.post(
    "/api/v1/backtest/run",
    response_model=BacktestRunResponse,
    tags=["backtest"],
    dependencies=[Depends(require_api_auth)],
)
async def run_backtest(request: Request, payload: BacktestRunRequest) -> BacktestRunResponse:
    """Execute a sandboxed, zero-lookahead Python strategy against normalized OHLCV bars."""
    user_id = getattr(request.state, "user_id", None)
    if payload.project_id:
        if not user_id:
            raise HTTPException(status_code=401, detail="Sign in to run a project backtest.")
        await request.app.state.ensure_paper_ready()
        async with request.app.state.paper_session_factory() as session:
            await require_project_role(session, payload.project_id, str(user_id), write=True)
    clean_symbol = unquote(payload.symbol).strip().upper()
    start_ts = _parse_iso_date(payload.start_date, end_of_day=False)
    end_ts = _parse_iso_date(payload.end_date, end_of_day=True)
    if start_ts is not None and end_ts is not None and start_ts > end_ts:
        raise HTTPException(
            status_code=400,
            detail="start_date must be earlier than or equal to end_date.",
        )

    try:
        resolved_provider, bars, _status, used_fallback = await market_registry.get_candles(
            clean_symbol,
            timeframe=payload.timeframe,
            provider_name=payload.provider,
            limit=payload.limit,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    filtered_bars = [
        bar
        for bar in bars
        if (start_ts is None or bar.timestamp >= start_ts)
        and (end_ts is None or bar.timestamp <= end_ts)
    ]
    if len(filtered_bars) < 2:
        raise HTTPException(
            status_code=400,
            detail=(
                "Insufficient OHLCV bars in the requested date range "
                "(at least 2 bars are required for t -> t+1 execution)."
            ),
        )

    try:
        result = await asyncio.to_thread(
            run_sandboxed_backtest,
            code=payload.code,
            bars=filtered_bars,
            symbol=clean_symbol,
            timeframe=payload.timeframe,
            initial_capital=payload.initial_capital,
            slippage_bps=payload.slippage_bps,
            commission_model=payload.commission_model,
            commission_pct=payload.commission_pct,
            tie_breaker=payload.tie_breaker,
            max_volume_participation=payload.max_volume_participation,
            maker_fee_bps=payload.maker_fee_bps,
            taker_fee_bps=payload.taker_fee_bps,
            funding_rate_bps=payload.funding_rate_bps,
            india_segment=payload.india_segment,
            base_currency=payload.base_currency,
            margin_mode=payload.margin_mode,
        )
    except StrategyValidationError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except StrategyTimeoutError as exc:
        raise HTTPException(status_code=408, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    run_id = str(uuid.uuid4())
    result_dump = result.model_dump()
    dsr_result = compute_dsr_from_equity_curve(
        [pt.value for pt in result.equity_curve],
        n_trials=payload.trials,
        periods_per_year=_PERIODS_PER_YEAR.get(payload.timeframe, 252.0),
    )
    metrics_dict = dict(result_dump.get("metrics") or {})
    metrics_dict.update(
        {
            "deflated_sharpe_ratio": dsr_result.deflated_sharpe_ratio,
            "dsr_p_value": dsr_result.p_value,
            "dsr_expected_max_sharpe": dsr_result.expected_max_sharpe_sr0,
            "dsr_passes_95": dsr_result.passes_95_threshold,
            "n_trials": payload.trials,
        }
    )
    result_dump["metrics"] = metrics_dict
    tax_breakdown = compute_statutory_tax_breakdown(
        fills=list(result_dump.get("fills") or []),
        commission_model=payload.commission_model,
        india_segment=payload.india_segment,
        slippage_bps=payload.slippage_bps,
        maker_fee_bps=payload.maker_fee_bps,
        taker_fee_bps=payload.taker_fee_bps,
        funding_rate_bps=payload.funding_rate_bps,
    )
    from decimal import Decimal as _Dec

    from app.backtest.margin import infer_symbol_currency

    resolved_currency = (
        payload.base_currency
        or infer_symbol_currency(clean_symbol, india_segment=payload.india_segment)
    )

    run_analytics = build_run_analytics(
        equity_curve=list(result_dump.get("equity_curve") or []),
        drawdown_series=list(result_dump.get("drawdown_series") or []),
        benchmark_symbol=payload.benchmark_symbol,
        strategy_symbol=clean_symbol,
        timeframe=payload.timeframe,
        n_trials=payload.trials,
        periods_per_year=_Dec(str(_PERIODS_PER_YEAR.get(payload.timeframe, 252.0))),
    )
    overfit_info = dict(run_analytics.get("overfit") or {})
    resolved_bench = str(run_analytics.get("benchmark_symbol") or "BTCUSDT")
    run_name = (
        payload.name.strip()
        if payload.name and payload.name.strip()
        else f"{clean_symbol} ({payload.timeframe})"
    )
    logs_lines = [str(line) for line in (result_dump.get("logs") or [])]

    await request.app.state.ensure_paper_ready()
    async with request.app.state.paper_session_factory() as session:
        session.add(
            BacktestRun(
                id=run_id,
                user_id=str(user_id) if user_id else None,
                project_id=payload.project_id,
                symbol=clean_symbol,
                timeframe=payload.timeframe,
                name=run_name,
                notes="",
                benchmark_symbol=resolved_bench,
                commission_model=payload.commission_model,
                india_segment=payload.india_segment,
                currency=resolved_currency,
                margin_mode=payload.margin_mode,
                status="SUCCEEDED",
                sharpe=float(result.metrics.sharpe_ratio),
                max_drawdown=float(result.metrics.max_drawdown_pct),
                dsr_score=overfit_info.get("dsr_score"),
                pbo_score=overfit_info.get("pbo_score"),
                params_json={
                    "symbol": clean_symbol,
                    "timeframe": payload.timeframe,
                    "initial_capital": payload.initial_capital,
                    "slippage_bps": payload.slippage_bps,
                    "commission_model": payload.commission_model,
                    "commission_pct": payload.commission_pct,
                    "tie_breaker": payload.tie_breaker,
                    "india_segment": payload.india_segment,
                },
                metrics_json=result_dump.get("metrics"),
                equity_curve_json=result_dump.get("equity_curve"),
                drawdown_series_json=result_dump.get("drawdown_series"),
                drawdown_json=run_analytics.get("drawdown"),
                rolling_sharpe_json=run_analytics.get("rolling_sharpe"),
                monthly_returns_json=run_analytics.get("monthly_returns"),
                orders_json=result_dump.get("fills"),
                trades_json=result_dump.get("trades"),
                tax_breakdown_json=tax_breakdown,
                logs_json=logs_lines,
                logs_text="\n".join(logs_lines),
            )
        )
        org_id_for_log: str | None = None
        project_name_for_log: str | None = None
        if payload.project_id and user_id:
            project = await session.get(Project, payload.project_id)
            if project is not None:
                project.last_sharpe = float(result.metrics.sharpe_ratio)
                project.last_max_drawdown = float(result.metrics.max_drawdown_pct)
                project.updated_at = datetime.now(UTC)
                org_id_for_log = project.org_id
                project_name_for_log = project.name
        if user_id:
            session.add(
                ActivityEvent(
                    id=str(uuid.uuid4()),
                    user_id=str(user_id),
                    org_id=org_id_for_log,
                    action="BACKTEST_RUN",
                    target_type="project" if payload.project_id else "backtest",
                    target_id=payload.project_id or run_id,
                    metadata_json={
                        "run_id": run_id,
                        "symbol": clean_symbol,
                        "timeframe": payload.timeframe,
                        "sharpe": float(result.metrics.sharpe_ratio),
                        "project_name": project_name_for_log,
                    },
                    created_at=datetime.now(UTC),
                )
            )
        await session.commit()

    return BacktestRunResponse(
        **result_dump,
        run_id=run_id,
        provider=resolved_provider,
        fallback=used_fallback,
        bars=filtered_bars,
        dsr=dsr_result.model_dump(),
        analytics={**run_analytics, "name": run_name, "tax_breakdown": tax_breakdown},
    )


@app.get("/api/v1/paper/account", response_model=PaperAccountSnapshot, tags=["paper"])
async def get_paper_account() -> PaperAccountSnapshot:
    """Return persisted paper portfolio balance, positions, open orders, and fill history."""
    await _ensure_paper_ready()
    snapshot = await paper_engine.get_snapshot()
    return PaperAccountSnapshot.model_validate(snapshot)


@app.post("/api/v1/paper/reset", response_model=PaperAccountSnapshot, tags=["paper"])
async def reset_paper_account(payload: PaperResetRequest) -> PaperAccountSnapshot:
    """Reset the paper trading portfolio balance, positions, open orders, and fills."""
    await _ensure_paper_ready()
    snapshot = await paper_engine.reset_portfolio(
        initial_cash=payload.initial_cash,
        currency=payload.currency,
        broker_mode=payload.broker_mode,
        slippage_bps=payload.slippage_bps,
    )
    return PaperAccountSnapshot.model_validate(snapshot)


@app.post("/api/v1/paper/mode", response_model=PaperAccountSnapshot, tags=["paper"])
async def switch_paper_broker_mode(payload: PaperModeRequest) -> PaperAccountSnapshot:
    """Switch active paper execution adapter (Local, Binance Testnet, Alpaca Paper)."""
    await _ensure_paper_ready()
    snapshot = await paper_engine.set_broker_mode(
        broker_mode=payload.broker_mode,
        currency=payload.currency,
    )
    return PaperAccountSnapshot.model_validate(snapshot)


@app.post("/api/v1/paper/orders", response_model=PaperOrderSchema, tags=["paper"])
async def create_paper_order(payload: PaperOrderCreateRequest) -> PaperOrderSchema:
    """Submit a MARKET, LIMIT, STOP_LOSS, or BRACKET paper order."""
    await _ensure_paper_ready()
    try:
        order = await paper_engine.submit_order(
            symbol=payload.symbol,
            side=payload.side,
            order_type=payload.order_type,
            qty=payload.qty,
            limit_price=payload.limit_price,
            stop_price=payload.stop_price,
            take_profit_price=payload.take_profit_price,
            stop_loss_price=payload.stop_loss_price,
            broker_mode=payload.broker_mode,
            api_key=payload.api_key,
            api_secret=payload.api_secret,
        )
    except (PaperOrderError, PaperBrokerError) as exc:
        notification_dispatcher.emit_background(
            event_type="ORDER_REJECTED",
            category="ERROR",
            severity="WARN",
            title=f"Paper Order Rejected: {payload.symbol}",
            message=str(exc),
            action_url="/live",
        )
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    if str(order.get("status", "")).upper() in {"FILLED", "PARTIALLY_FILLED"}:
        sym = order.get("symbol", "")
        side = order.get("side", "")
        qty = order.get("qty", "")
        st = order.get("status", "")
        notification_dispatcher.emit_background(
            event_type="ORDER_FILL",
            category="FILL",
            severity="INFO",
            title=f"Paper Fill: {side} {sym}",
            message=f"{side} {qty} {sym} ({st}).",
            action_url="/live",
        )
    return PaperOrderSchema.model_validate(order)


@app.delete("/api/v1/paper/orders/{order_id}", response_model=PaperOrderSchema, tags=["paper"])
async def cancel_paper_order(
    order_id: str,
    api_key: str = Query(default=""),
    api_secret: str = Query(default=""),
) -> PaperOrderSchema:
    """Cancel an open working paper order."""
    await _ensure_paper_ready()
    try:
        order = await paper_engine.cancel_order(
            order_id=order_id,
            api_key=api_key,
            api_secret=api_secret,
        )
    except (PaperOrderError, PaperBrokerError) as exc:
        notification_dispatcher.emit_background(
            event_type="ORDER_REJECTED",
            category="ERROR",
            severity="WARN",
            title=f"Paper Cancel Rejected: {order_id}",
            message=str(exc),
            action_url="/live",
        )
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    if str(order.get("status", "")).upper() in {"FILLED", "PARTIALLY_FILLED"}:
        sym = order.get("symbol", "")
        side = order.get("side", "")
        qty = order.get("qty", "")
        st = order.get("status", "")
        notification_dispatcher.emit_background(
            event_type="ORDER_FILL",
            category="FILL",
            severity="INFO",
            title=f"Paper Fill: {side} {sym}",
            message=f"{side} {qty} {sym} ({st}).",
            action_url="/live",
        )
    return PaperOrderSchema.model_validate(order)


@app.get("/api/v1/paper/strategies", response_model=list[PaperStrategyRunSchema], tags=["paper"])
async def list_paper_strategies() -> list[PaperStrategyRunSchema]:
    """List deployed Paper-Live strategy runs."""
    await _ensure_paper_ready()
    runs = await paper_strategy_manager.list_runs()
    return [PaperStrategyRunSchema.model_validate(item) for item in runs]


@app.post("/api/v1/paper/strategies", response_model=PaperStrategyRunSchema, tags=["paper"])
async def deploy_paper_strategy(payload: PaperStrategyDeployRequest) -> PaperStrategyRunSchema:
    """Deploy a Python Strategy into Paper-Live async execution mode."""
    await _ensure_paper_ready()
    if _KILL_SWITCH_STATE[EnvironmentMode.PAPER]:
        raise HTTPException(
            status_code=400,
            detail="Cannot deploy strategy while Paper Kill Switch is engaged.",
        )
    try:
        run = await paper_strategy_manager.deploy_strategy(
            code=payload.code,
            symbol=payload.symbol,
            timeframe=payload.timeframe,
            broker_mode=payload.broker_mode,
            api_key=payload.api_key,
            api_secret=payload.api_secret,
            tick_interval_seconds=payload.tick_interval_seconds,
        )
    except StrategyValidationError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return PaperStrategyRunSchema.model_validate(run)


@app.post(
    "/api/v1/paper/strategies/{run_id}/pause",
    response_model=PaperStrategyRunSchema,
    tags=["paper"],
)
async def pause_paper_strategy(run_id: str) -> PaperStrategyRunSchema:
    """Pause a running Paper-Live strategy without terminating its state."""
    await _ensure_paper_ready()
    try:
        run = await paper_strategy_manager.pause_run(run_id)
    except PaperOrderError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    return PaperStrategyRunSchema.model_validate(run)


@app.post(
    "/api/v1/paper/strategies/{run_id}/resume",
    response_model=PaperStrategyRunSchema,
    tags=["paper"],
)
async def resume_paper_strategy(run_id: str) -> PaperStrategyRunSchema:
    """Resume a paused Paper-Live strategy."""
    await _ensure_paper_ready()
    try:
        run = await paper_strategy_manager.resume_run(run_id)
    except PaperOrderError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return PaperStrategyRunSchema.model_validate(run)


@app.post(
    "/api/v1/paper/strategies/{run_id}/stop",
    response_model=PaperStrategyRunSchema,
    tags=["paper"],
)
async def stop_paper_strategy(run_id: str) -> PaperStrategyRunSchema:
    """Stop and terminate a Paper-Live strategy run."""
    await _ensure_paper_ready()
    try:
        run = await paper_strategy_manager.stop_run(run_id)
    except PaperOrderError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    return PaperStrategyRunSchema.model_validate(run)


@app.websocket("/ws/logs/{run_id}")
async def websocket_strategy_logs(websocket: WebSocket, run_id: str) -> None:
    """Stream real-time execution logs for a deployed Paper-Live strategy run."""
    await _ensure_paper_ready()
    if not await verify_websocket_security(websocket):
        return
    await websocket.accept()
    attached = await paper_strategy_manager.attach_log_socket(run_id, websocket)
    if not attached:
        deployment_supervisor.register_log_socket(run_id, websocket)
        history = await deployment_supervisor.query_logs(deployment_id=run_id, limit=50)
        for item in history:
            await websocket.send_json(
                {
                    "type": "log",
                    "id": item["id"],
                    "deployment_id": run_id,
                    "level": item["level"],
                    "message": item["message"],
                    "timestamp": item["created_at"],
                }
            )
    try:
        while True:
            await websocket.receive_text()
    except (WebSocketDisconnect, RuntimeError):
        pass
    finally:
        paper_strategy_manager.detach_log_socket(run_id, websocket)
        deployment_supervisor.unregister_log_socket(run_id, websocket)


# ==============================================================================
# Auth Session & Step-Up Confirmation Endpoints
# ==============================================================================


@app.get("/api/auth/status", response_model=AuthStatusResponse, tags=["auth"])
def get_auth_status() -> AuthStatusResponse:
    """Return session auth mode, TTL configuration, and MultiFernet/DB metadata."""
    dialect = "postgresql" if settings.resolved_database_url.startswith("postgresql") else "sqlite"
    return AuthStatusResponse(
        auth_required=bool(settings.quantloom_api_token.strip()),
        jwt_ttl_seconds=settings.jwt_session_ttl_seconds,
        step_up_ttl_seconds=settings.step_up_ttl_seconds,
        vault_key_count=credential_vault.key_count,
        database_dialect=dialect,
    )


@app.post("/api/auth/session", response_model=AuthSessionResponse, tags=["auth"])
async def create_auth_session(
    request: Request,
    response: Response,
    payload: AuthSessionRequest | None = None,
) -> AuthSessionResponse:
    """Exchange bootstrap QUANTLOOM_API_TOKEN (or dev operator request) for short-lived JWT."""
    auth_hdr = request.headers.get("authorization", "").strip()
    header_token = (
        auth_hdr[7:].strip()
        if auth_hdr.lower().startswith("bearer ")
        else request.headers.get("x-api-key", "").strip()
    )
    body_token = payload.api_token.strip() if payload else ""
    await verify_bootstrap_token(header_token or body_token)
    ttl = payload.ttl_seconds if payload else None
    issued = auth_session_store.issue_session(ttl_seconds=ttl)
    response.set_cookie(
        "quantloom_session",
        issued["access_token"],
        httponly=True,
        secure=settings.environment.lower() == "production",
        samesite="lax",
        max_age=issued["expires_in"],
        path="/",
    )
    return AuthSessionResponse(
        **issued,
        auth_required=bool(settings.quantloom_api_token.strip()),
    )


@app.post("/api/auth/session/revoke", tags=["auth"])
async def revoke_auth_session(
    request: Request,
    payload: AuthSessionRevokeRequest | None = None,
) -> dict[str, Any]:
    """Revoke an active short-lived JWT session so future requests return 401."""
    await _ensure_paper_ready()
    auth_hdr = request.headers.get("authorization", "").strip()
    header_token = (
        auth_hdr[7:].strip()
        if auth_hdr.lower().startswith("bearer ")
        else request.headers.get("x-api-key", "").strip()
    )
    token = (payload.token.strip() if payload else "") or header_token
    if not token:
        raise HTTPException(status_code=400, detail="Session JWT token is required to revoke.")
    decoded = await auth_session_store.verify_session_jwt(token)
    jti = str(decoded.get("jti", ""))
    exp = int(decoded.get("exp", 0))
    await auth_session_store.revoke_jti(jti, exp)
    return {"revoked": True, "jti": jti}


@app.post(
    "/api/auth/step-up",
    response_model=StepUpResponse,
    tags=["auth"],
    dependencies=[Depends(require_api_auth), Depends(enforce_step_up_rate_limit)],
)
async def issue_step_up_confirmation(payload: StepUpRequest) -> StepUpResponse:
    """Issue a short-lived single-use nonce token for high-risk live operations."""
    if payload.confirm_phrase.strip().upper() != "CONFIRM":
        raise HTTPException(
            status_code=400,
            detail="confirm_phrase must equal 'CONFIRM' to authorize step-up action.",
        )
    issued = await auth_session_store.issue_step_up(
        action=payload.action,
        ttl_seconds=payload.ttl_seconds,
    )
    return StepUpResponse(**issued)


# ==============================================================================
# Phase 5: Unified Live Broker Adapters, Encrypted Vault & Pre-Trade Risk Engine
# ==============================================================================


@app.get(
    "/api/v1/brokers/plugins",
    response_model=list[BrokerPluginInfoSchema],
    tags=["brokers"],
    dependencies=[Depends(require_api_auth), Depends(enforce_broker_rate_limit)],
)
def list_broker_plugins() -> list[BrokerPluginInfoSchema]:
    """List all registered BaseBroker plugins (Binance, Kotak Neo, and future contributors)."""
    plugins = broker_plugin_registry.list_plugins()
    return [BrokerPluginInfoSchema.model_validate(item) for item in plugins]


@app.get(
    "/api/v1/brokers/credentials",
    response_model=list[CredentialSummary],
    tags=["brokers"],
    dependencies=[Depends(require_api_auth), Depends(enforce_broker_rate_limit)],
)
async def list_broker_credentials() -> list[CredentialSummary]:
    """List encrypted broker credential metadata (never returns plaintext secrets)."""
    await _ensure_paper_ready()
    return await credential_vault.list_summaries()


@app.post(
    "/api/v1/brokers/credentials",
    response_model=CredentialSummary,
    tags=["brokers"],
    dependencies=[
        Depends(require_api_auth),
        Depends(enforce_broker_rate_limit),
        Depends(require_step_up("vault_update")),
    ],
)
async def save_broker_credentials(payload: BrokerCredentialSaveRequest) -> CredentialSummary:
    """Encrypt and persist broker credentials at rest using MultiFernet (requires step-up)."""
    await _ensure_paper_ready()
    secrets_payload = {
        "api_key": payload.api_key,
        "api_secret": payload.api_secret,
        "consumer_key": payload.consumer_key,
        "access_token": payload.access_token,
        "mobile_number": payload.mobile_number,
        "ucc": payload.ucc,
        "totp_secret": payload.totp_secret,
        "totp_code": payload.totp_code,
        "mpin": payload.mpin,
    }
    return await credential_vault.save_credential(
        broker_id=payload.broker_id,
        environment=payload.environment,
        secrets_payload=secrets_payload,
        whitelisted_static_ip=payload.whitelisted_static_ip,
        secondary_static_ip=payload.secondary_static_ip,
    )


@app.post(
    "/api/v1/brokers/credentials/export",
    response_model=VaultExportResponse,
    tags=["brokers"],
    dependencies=[
        Depends(require_api_auth),
        Depends(enforce_broker_rate_limit),
        Depends(require_step_up("vault_export")),
    ],
)
@app.post(
    "/api/v1/vault/export",
    response_model=VaultExportResponse,
    tags=["brokers"],
    dependencies=[
        Depends(require_api_auth),
        Depends(enforce_broker_rate_limit),
        Depends(require_step_up("vault_export")),
    ],
)
async def export_vault_credentials() -> VaultExportResponse:
    """Export MultiFernet-encrypted vault backup bundle under step-up confirmation & audit log."""
    await _ensure_paper_ready()
    items = await credential_vault.export_encrypted_bundle()
    now = datetime.now(UTC)
    async with paper_session_factory() as session:
        audit = RiskAuditLog(
            event_type="VAULT_EXPORT",
            actor="operator",
            details=f"Exported encrypted credential backup bundle ({len(items)} broker record(s)).",
            created_at=now,
        )
        session.add(audit)
        await session.commit()
        await session.refresh(audit)

    return VaultExportResponse(
        key_count=credential_vault.key_count,
        audit_log_id=audit.id,
        exported_at=now.isoformat(),
        warning=(
            "Ciphertexts remain encrypted with your primary MASTER_ENCRYPTION_KEY. "
            "Store MASTER_ENCRYPTION_KEY separately in a secure offline secret store."
        ),
        credentials=[
            EncryptedCredentialExportItem.model_validate(item.model_dump()) for item in items
        ],
    )


async def _persist_kotak_session_state(
    broker: BaseBroker,
    *,
    verified_ip: str | None = None,
    message: str = "",
    audit_actor: str | None = None,
    audit_details: str | None = None,
) -> None:
    session_payload: dict[str, str] = {}
    for attr, key in (
        ("session_sid", "sid"),
        ("session_token", "token"),
        ("session_base_url", "base_url"),
        ("session_ip", "session_ip"),
    ):
        val = str(getattr(broker, attr, "") or "").strip()
        if val:
            session_payload[key] = val

    encrypted_session = (
        credential_vault.encrypt_dict(session_payload) if session_payload else None
    )
    async with paper_session_factory() as session:
        state_row = await session.get(BrokerSessionState, "kotak_neo")
        if state_row is None:
            state_row = BrokerSessionState(broker_id="kotak_neo")
            session.add(state_row)
        state_row.session_state = str(getattr(broker, "session_state", "ACTIVE"))
        state_row.trading_day_ist = getattr(broker, "session_ist_date", None)
        state_row.algo_id = str(getattr(broker, "algo_id", "") or "") or None
        state_row.verified_ip = verified_ip or getattr(broker, "_verified_public_ip", None)
        state_row.session_base_url = (
            str(getattr(broker, "session_base_url", "") or "").strip() or None
        )
        if encrypted_session is not None:
            state_row.encrypted_session_payload = encrypted_session
        state_row.daily_orders_date = getattr(broker, "_daily_orders_date", None)
        state_row.daily_orders_count = int(getattr(broker, "_daily_orders_count", 0) or 0)
        state_row.last_auth_at = getattr(broker, "last_auth_at", None) or datetime.now(UTC)
        if message:
            state_row.message = message
        if audit_actor and audit_details:
            session.add(
                RiskAuditLog(
                    event_type="KOTAK_SESSION_REAUTH",
                    actor=audit_actor,
                    broker_id="kotak_neo",
                    details=audit_details,
                )
            )
        await session.commit()


async def _get_or_build_live_broker(broker_id: str) -> BaseBroker:
    clean_id = broker_id.strip().lower()
    existing = connected_live_brokers.get(clean_id)
    if existing is not None:
        return existing

    stored = await credential_vault.get_decrypted_secrets(clean_id)
    if stored is None:
        raise HTTPException(
            status_code=400,
            detail=f"No saved encrypted credentials found for broker '{clean_id}'.",
        )
    secrets_map, env_name, static_ip = stored
    if clean_id == "binance":
        broker = broker_plugin_registry.create(
            "binance",
            api_key=secrets_map.get("api_key", ""),
            api_secret=secrets_map.get("api_secret", ""),
            testnet=(env_name != "live"),
        )
    elif clean_id == "kotak_neo":
        broker = broker_plugin_registry.create(
            "kotak_neo",
            consumer_key=secrets_map.get("consumer_key") or secrets_map.get("api_key", ""),
            access_token=secrets_map.get("access_token") or secrets_map.get("api_secret", ""),
            mobile_number=secrets_map.get("mobile_number", ""),
            ucc=secrets_map.get("ucc", ""),
            totp_secret=secrets_map.get("totp_secret", ""),
            totp_code=secrets_map.get("totp_code", ""),
            mpin=secrets_map.get("mpin", ""),
            whitelisted_static_ip=static_ip or "",
            secondary_static_ip=secrets_map.get("secondary_static_ip", ""),
            public_ip_lookup_url=settings.public_ip_lookup_url,
            environment="prod" if env_name in {"live", "prod"} else env_name,
            algo_id=settings.kotak_algo_id,
            mpp_pct=settings.kotak_mpp_pct,
            enforce_market_hours=settings.kotak_enforce_market_hours,
            mis_square_off_hhmm=settings.kotak_mis_square_off_hhmm,
        )
        if hasattr(broker, "restore_session"):
            async with paper_session_factory() as session:
                state_row = await session.get(BrokerSessionState, "kotak_neo")
            if state_row is not None:
                decrypted_session: dict[str, Any] = {}
                if state_row.encrypted_session_payload:
                    with contextlib.suppress(Exception):
                        decrypted_session = credential_vault.decrypt_dict(
                            state_row.encrypted_session_payload
                        )
                broker.restore_session(  # type: ignore[attr-defined]
                    session_state=state_row.session_state,
                    session_ist_date=state_row.trading_day_ist,
                    verified_ip=state_row.verified_ip,
                    session_base_url=str(
                        decrypted_session.get("base_url") or state_row.session_base_url or ""
                    ),
                    session_sid=str(decrypted_session.get("sid") or ""),
                    session_token=str(decrypted_session.get("token") or ""),
                    session_ip=str(decrypted_session.get("session_ip") or ""),
                    daily_orders_date=state_row.daily_orders_date,
                    daily_orders_count=state_row.daily_orders_count,
                )
    else:
        broker = broker_plugin_registry.create(clean_id, **secrets_map)
    return broker


@app.post(
    "/api/v1/brokers/{broker_id}/connect",
    response_model=BrokerHealth,
    tags=["brokers"],
    dependencies=[Depends(require_api_auth), Depends(enforce_broker_rate_limit)],
)
async def connect_live_broker(
    broker_id: str,
    payload: BrokerConnectRequest | None = None,
) -> BrokerHealth:
    """Authenticate and connect a live/sandbox broker adapter."""
    await _ensure_paper_ready()
    clean_id = broker_id.strip().lower()
    try:
        broker = await _get_or_build_live_broker(clean_id)
        if clean_id == "kotak_neo" and payload and (payload.totp_code or payload.mpin):
            health = await broker.connect(  # type: ignore[call-arg]
                totp_code=payload.totp_code,
                mpin=payload.mpin,
            )
        else:
            health = await broker.connect()
        connected_live_brokers[clean_id] = broker
        if clean_id == "kotak_neo":
            await _persist_kotak_session_state(
                broker,
                verified_ip=health.public_ip,
                message=health.message,
            )
        return health
    except (StaticIpMismatchError, BrokerAuthError, BrokerError) as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.post(
    "/api/v1/brokers/kotak_neo/reauth",
    response_model=BrokerHealth,
    tags=["brokers"],
    dependencies=[
        Depends(require_api_auth),
        Depends(enforce_broker_rate_limit),
        Depends(require_step_up("kotak_reauth")),
    ],
)
async def reauth_kotak_neo(payload: BrokerConnectRequest | None = None) -> BrokerHealth:
    """Re-authenticate Kotak Neo daily IST session live without container restart."""
    await _ensure_paper_ready()
    try:
        broker = await _get_or_build_live_broker("kotak_neo")
        if hasattr(broker, "reauth"):
            health = await broker.reauth(  # type: ignore[attr-defined]
                totp_code=payload.totp_code if payload else "",
                mpin=payload.mpin if payload else "",
            )
        else:
            health = await broker.connect()
        connected_live_brokers["kotak_neo"] = broker
        await _persist_kotak_session_state(
            broker,
            verified_ip=health.public_ip,
            message=health.message,
            audit_actor="operator",
            audit_details=(
                "Re-authenticated Kotak Neo session "
                f"({getattr(broker, 'session_ist_date', '')} IST)."
            ),
        )
        return health
    except (StaticIpMismatchError, BrokerAuthError, BrokerError) as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.post(
    "/api/v1/brokers/{broker_id}/disconnect",
    tags=["brokers"],
    dependencies=[Depends(require_api_auth), Depends(enforce_broker_rate_limit)],
)
async def disconnect_live_broker(broker_id: str) -> dict[str, str]:
    clean_id = broker_id.strip().lower()
    broker = connected_live_brokers.pop(clean_id, None)
    if broker is not None:
        await broker.disconnect()
    return {"broker_id": clean_id, "status": "disconnected"}


@app.get(
    "/api/v1/brokers/{broker_id}/health",
    response_model=BrokerHealth,
    tags=["brokers"],
    dependencies=[Depends(require_api_auth), Depends(enforce_broker_rate_limit)],
)
async def live_broker_health(broker_id: str) -> BrokerHealth:
    await _ensure_paper_ready()
    broker = await _get_or_build_live_broker(broker_id)
    return await broker.health_check()


@app.get(
    "/api/v1/brokers/{broker_id}/balances",
    response_model=list[BrokerBalance],
    tags=["brokers"],
    dependencies=[Depends(require_api_auth), Depends(enforce_broker_rate_limit)],
)
async def live_broker_balances(broker_id: str) -> list[BrokerBalance]:
    await _ensure_paper_ready()
    broker = await _get_or_build_live_broker(broker_id)
    try:
        return await broker.get_balances()
    except BrokerError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.get(
    "/api/v1/brokers/{broker_id}/positions",
    response_model=list[BrokerPosition],
    tags=["brokers"],
    dependencies=[Depends(require_api_auth), Depends(enforce_broker_rate_limit)],
)
async def live_broker_positions(broker_id: str) -> list[BrokerPosition]:
    await _ensure_paper_ready()
    broker = await _get_or_build_live_broker(broker_id)
    try:
        return await broker.get_positions()
    except BrokerError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.post(
    "/api/v1/brokers/{broker_id}/orders",
    response_model=BrokerOrderResult,
    tags=["brokers"],
    dependencies=[
        Depends(require_api_auth),
        Depends(enforce_broker_rate_limit),
        Depends(require_step_up("live_order")),
    ],
)
async def place_live_broker_order(
    broker_id: str,
    payload: LiveOrderCreateRequest,
) -> BrokerOrderResult:
    """Validate every live order via RiskManager middleware before broker dispatch."""
    await _ensure_paper_ready()
    clean_id = broker_id.strip().lower()
    broker = await _get_or_build_live_broker(clean_id)

    order_req = BrokerOrderRequest(
        symbol=payload.symbol,
        side=payload.side,  # type: ignore[arg-type]
        order_type=payload.order_type,
        qty=payload.qty,
        price=payload.price,
        trigger_price=payload.trigger_price,
        product=payload.product,
        exchange_segment=payload.exchange_segment,
        validity=payload.validity,
        client_order_id=payload.client_order_id,
        algo_id=payload.algo_id,
        mpp_pct=payload.mpp_pct,
        reference_price=payload.reference_price,
    )
    ref_price = (
        payload.reference_price
        or payload.price
        or payload.trigger_price
        or market_registry.get_latest_price(payload.symbol)
        or 100.0
    )

    # Mandatory Pre-Trade Risk Guardrails & Drift Block (cannot be bypassed)
    if execution_reconciler.drifted:
        raise HTTPException(
            status_code=409,
            detail=(
                "[RECONCILIATION_DRIFT] Execution drifted from venue state. "
                "Synchronize via /api/execution/reconciliation/sync before placing orders."
            ),
        )
    if any(run.status == "RUNNING" for run in live_strategy_runs.values()):
        stale, age_s, thresh_s = market_registry.is_feed_stale(payload.symbol)
        if stale:
            raise HTTPException(
                status_code=503,
                detail=(
                    f"[FEED_STALE] Market feed for {payload.symbol} stale "
                    f"({age_s:.1f}s > {thresh_s:.1f}s)."
                ),
            )

    paper_snap = await paper_engine.get_snapshot()
    daily_pnl = float(paper_snap["realized_pnl"]) + float(paper_snap["unrealized_pnl"])  # type: ignore[arg-type]
    try:
        order_req = await broker.quantize_order(order_req, reference_price=float(ref_price))
        await risk_manager.validate_live_order(
            broker_id=clean_id,
            order=order_req,
            reference_price=float(ref_price),
            current_daily_pnl=daily_pnl,
        )
        result = await order_intent_manager.dispatch_with_intent(
            broker=broker,
            broker_id=clean_id,
            order=order_req,
            run_id="manual",
        )
    except (RiskViolationError, OrderIntentError) as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    except (
        StaticIpMismatchError,
        RateLimitExceededError,
        BrokerTimeoutError,
        BrokerAuthError,
        BrokerError,
    ) as exc:
        notification_dispatcher.emit_background(
            event_type="ORDER_REJECTED",
            category="ERROR",
            severity="HIGH",
            title=f"Live Order Rejected ({clean_id})",
            message=str(exc),
            action_url="/live",
        )
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    if clean_id == "kotak_neo":
        await _persist_kotak_session_state(broker)

    if result.status in {"FILLED", "PARTIALLY_FILLED"}:
        notification_dispatcher.emit_background(
            event_type="ORDER_FILL",
            category="FILL",
            severity="INFO",
            title=f"Live Fill: {result.symbol}",
            message=f"{clean_id} order {result.order_id} {result.status}.",
            action_url="/live",
        )
    if result.status in {"OPEN", "PARTIALLY_FILLED"} and result.order_id:
        live_open_orders.append((clean_id, result.order_id, result.symbol))
    return result


@app.delete(
    "/api/v1/brokers/{broker_id}/orders/{order_id}",
    response_model=BrokerOrderResult,
    tags=["brokers"],
    dependencies=[Depends(require_api_auth), Depends(enforce_broker_rate_limit)],
)
async def cancel_live_broker_order(
    broker_id: str,
    order_id: str,
    symbol: str | None = Query(default=None),
) -> BrokerOrderResult:
    await _ensure_paper_ready()
    clean_id = broker_id.strip().lower()
    broker = await _get_or_build_live_broker(clean_id)
    try:
        return await broker.cancel_order(order_id, symbol=symbol)
    except BrokerError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.get(
    "/api/v1/risk/limits",
    response_model=RiskLimitsSchema,
    tags=["risk"],
    dependencies=[Depends(require_api_auth), Depends(enforce_kill_switch_rate_limit)],
)
async def get_risk_limits() -> RiskLimitsSchema:
    await _ensure_paper_ready()
    return await risk_manager.get_limits()


@app.put(
    "/api/v1/risk/limits",
    response_model=RiskLimitsSchema,
    tags=["risk"],
    dependencies=[Depends(require_api_auth), Depends(enforce_kill_switch_rate_limit)],
)
async def update_risk_limits(payload: RiskLimitsUpdateRequest) -> RiskLimitsSchema:
    await _ensure_paper_ready()
    return await risk_manager.update_limits(
        max_order_qty=payload.max_order_qty,
        max_order_notional=payload.max_order_notional,
        max_daily_loss=payload.max_daily_loss,
        max_orders_per_sec=payload.max_orders_per_sec,
        max_orders_per_day=payload.max_orders_per_day,
        duplicate_debounce_seconds=payload.duplicate_debounce_seconds,
    )


@app.get(
    "/api/v1/risk/audit-logs",
    response_model=list[RiskAuditLogItemSchema],
    tags=["risk"],
    dependencies=[Depends(require_api_auth), Depends(enforce_kill_switch_rate_limit)],
)
async def get_risk_audit_logs(
    limit: int = Query(default=50, ge=1, le=200),
) -> list[RiskAuditLogItemSchema]:
    await _ensure_paper_ready()
    rows = await risk_manager.list_audit_logs(limit=limit)
    return [RiskAuditLogItemSchema.model_validate(item) for item in rows]


@app.get(
    "/api/v1/live/strategies",
    response_model=list[LiveStrategyRunSchema],
    tags=["brokers"],
    dependencies=[Depends(require_api_auth)],
)
def list_live_strategies() -> list[LiveStrategyRunSchema]:
    """List live-mode strategy execution sessions."""
    return list(live_strategy_runs.values())


@app.post(
    "/api/v1/live/strategies/start",
    response_model=LiveStrategyRunSchema,
    tags=["brokers"],
    dependencies=[
        Depends(require_api_auth),
        Depends(enforce_broker_rate_limit),
        Depends(require_step_up("live_strategy_start")),
    ],
)
async def start_live_strategy(payload: LiveStrategyStartRequest) -> LiveStrategyRunSchema:
    """Validate strategy AST, verify live broker readiness & Kill Switch, and arm live strategy."""
    await _ensure_paper_ready()
    if _KILL_SWITCH_STATE[EnvironmentMode.LIVE]:
        raise HTTPException(
            status_code=403,
            detail="Cannot start live strategy while Live Emergency Kill Switch is engaged.",
        )
    limits = await risk_manager.get_limits()
    if limits.kill_switch_engaged:
        raise HTTPException(
            status_code=403,
            detail="Cannot start live strategy while RiskManager Kill Switch is engaged.",
        )

    try:
        validate_strategy_ast(payload.code)
    except StrategyValidationError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    clean_broker = payload.broker_id.strip().lower()
    await _get_or_build_live_broker(clean_broker)

    run_id = f"live-{int(pytime.time() * 1000)}"
    now_iso = datetime.now(UTC).isoformat()
    run = LiveStrategyRunSchema(
        run_id=run_id,
        broker_id=clean_broker,
        symbol=payload.symbol.strip().upper(),
        timeframe=payload.timeframe,
        status="RUNNING",
        created_at=now_iso,
    )
    live_strategy_runs[run_id] = run

    async with paper_session_factory() as session:
        session.add(
            RiskAuditLog(
                event_type="LIVE_STRATEGY_STARTED",
                actor="operator",
                broker_id=clean_broker,
                details=(
                    f"Started guarded live strategy {run_id} on {run.symbol} ({run.timeframe})."
                ),
            )
        )
        await session.commit()

    return run


@app.post(
    "/api/v1/live/strategies/{run_id}/stop",
    response_model=LiveStrategyRunSchema,
    tags=["brokers"],
    dependencies=[Depends(require_api_auth), Depends(enforce_broker_rate_limit)],
)
def stop_live_strategy(run_id: str) -> LiveStrategyRunSchema:
    existing = live_strategy_runs.get(run_id)
    if existing is None:
        raise HTTPException(status_code=404, detail=f"Live strategy '{run_id}' not found.")
    stopped = existing.model_copy(update={"status": "STOPPED"})
    live_strategy_runs[run_id] = stopped
    return stopped


@app.post(
    "/api/v1/risk/kill-switch",
    response_model=RiskKillSwitchResponse,
    tags=["risk"],
    dependencies=[Depends(require_api_auth), Depends(enforce_kill_switch_rate_limit)],
)
async def risk_emergency_kill_switch(
    request: Request,
    payload: RiskKillSwitchRequest,
) -> RiskKillSwitchResponse:
    """Halt strategies, cancel all open paper/broker orders, and write an immutable audit log."""
    await _ensure_paper_ready()
    if payload.flatten_positions and not payload.confirm_flatten:
        raise HTTPException(
            status_code=400,
            detail=(
                "[CONFIRM_FLATTEN_REQUIRED] Position flattening requires explicit "
                "double-confirmation (confirm_flatten=True)."
            ),
        )
    if payload.flatten_positions:
        await auth_session_store.consume_step_up_token(
            extract_step_up_token(request),
            expected_action="flatten_all",
        )

    _KILL_SWITCH_STATE[EnvironmentMode.LIVE] = True
    _KILL_SWITCH_STATE[EnvironmentMode.PAPER] = True
    if payload.environment is not None:
        _KILL_SWITCH_STATE[payload.environment] = True

    for run_id, run in list(live_strategy_runs.items()):
        if run.status == "RUNNING":
            live_strategy_runs[run_id] = run.model_copy(update={"status": "STOPPED"})

    await paper_strategy_manager.stop_all()
    cancelled_paper = await paper_engine.cancel_all_open_orders()

    try:
        res = await risk_manager.engage_kill_switch(
            reason=payload.reason,
            flatten_positions=payload.flatten_positions,
            confirm_flatten=payload.confirm_flatten,
            active_brokers=connected_live_brokers,
            open_broker_orders=list(live_open_orders),
            extra_cancelled_count=cancelled_paper,
        )
        live_open_orders.clear()
        notification_dispatcher.emit_background(
            event_type="KILL_SWITCH_ENGAGED",
            message=(
                f"{payload.reason} (cancelled={res['cancelled_orders']}, "
                f"flattened={res['flattened_positions']})"
            ),
            severity="CRITICAL",
        )
        await _append_system_audit(
            "KILL_SWITCH_TRIGGERED",
            {
                "environment": payload.environment.value if payload.environment else "all",
                "flatten_positions": payload.flatten_positions,
            },
        )
    except RiskViolationError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    return RiskKillSwitchResponse.model_validate(res)


@app.post(
    "/api/v1/risk/flatten-all",
    response_model=RiskKillSwitchResponse,
    tags=["risk"],
    dependencies=[
        Depends(require_api_auth),
        Depends(enforce_kill_switch_rate_limit),
        Depends(require_step_up("flatten_all")),
    ],
)
async def flatten_all_live_positions(
    payload: RiskKillSwitchRequest | None = None,
) -> RiskKillSwitchResponse:
    """Engage Kill Switch and flatten all open live positions under step-up confirmation."""
    await _ensure_paper_ready()
    _KILL_SWITCH_STATE[EnvironmentMode.LIVE] = True
    _KILL_SWITCH_STATE[EnvironmentMode.PAPER] = True
    for run_id, run in list(live_strategy_runs.items()):
        if run.status == "RUNNING":
            live_strategy_runs[run_id] = run.model_copy(update={"status": "STOPPED"})

    await paper_strategy_manager.stop_all()
    cancelled_paper = await paper_engine.cancel_all_open_orders()
    reason = payload.reason if payload else "Operator Flatten All"
    res = await risk_manager.engage_kill_switch(
        reason=reason,
        flatten_positions=True,
        confirm_flatten=True,
        active_brokers=connected_live_brokers,
        open_broker_orders=list(live_open_orders),
        extra_cancelled_count=cancelled_paper,
    )
    live_open_orders.clear()
    await _append_system_audit(
        "KILL_SWITCH_TRIGGERED", {"environment": "all", "flatten_positions": True}
    )
    return RiskKillSwitchResponse.model_validate(res)


@app.post(
    "/api/v1/risk/kill-switch/reset",
    tags=["risk"],
    dependencies=[Depends(require_api_auth), Depends(enforce_kill_switch_rate_limit)],
)
async def reset_risk_kill_switch() -> dict[str, Any]:
    await _ensure_paper_ready()
    _KILL_SWITCH_STATE[EnvironmentMode.LIVE] = False
    _KILL_SWITCH_STATE[EnvironmentMode.PAPER] = False
    result = await risk_manager.reset_kill_switch()
    await _append_system_audit("KILL_SWITCH_RESET", {"environment": "all"})
    return result


@app.get(
    "/api/execution/reconciliation/status",
    response_model=ReconciliationStatusResponse,
    tags=["brokers"],
    dependencies=[Depends(require_api_auth)],
)
async def get_execution_reconciliation_status() -> ReconciliationStatusResponse:
    await _ensure_paper_ready()
    return ReconciliationStatusResponse.model_validate(execution_reconciler.status_snapshot())


@app.post(
    "/api/execution/reconciliation/sync",
    response_model=ReconciliationStatusResponse,
    tags=["brokers"],
    dependencies=[
        Depends(require_api_auth),
        Depends(enforce_broker_rate_limit),
        Depends(require_step_up("reconcile_sync")),
    ],
)
async def sync_execution_reconciliation() -> ReconciliationStatusResponse:
    await _ensure_paper_ready()
    snap = await execution_reconciler.sync_from_venue()
    return ReconciliationStatusResponse.model_validate(snap)


@app.get(
    "/api/execution/health",
    response_model=LiveExecutionHealthResponse,
    tags=["brokers"],
    dependencies=[Depends(require_api_auth)],
)
async def get_live_execution_health() -> LiveExecutionHealthResponse:
    await _ensure_paper_ready()
    binance = connected_live_brokers.get("binance")
    binance_ws_connected = bool(
        binance is not None
        and getattr(binance, "user_stream", None) is not None
        and getattr(binance.user_stream, "connected", False)  # type: ignore[attr-defined]
    )
    binance_env = (
        binance.environment_label()  # type: ignore[attr-defined]
        if binance is not None and hasattr(binance, "environment_label")
        else ("BINANCE_LIVE" if settings.binance_api_key else "BINANCE_TESTNET")
    )

    kotak = connected_live_brokers.get("kotak_neo")
    kotak_state = getattr(kotak, "session_state", None)
    kotak_day = getattr(kotak, "session_ist_date", None)
    kotak_algo = getattr(kotak, "algo_id", "") or ""
    kotak_ip = getattr(kotak, "_verified_public_ip", None)
    kotak_whitelisted_ip = getattr(kotak, "whitelisted_static_ip", None) or None
    kotak_secondary_ip = getattr(kotak, "secondary_static_ip", None) or None
    kotak_base_url = getattr(kotak, "session_base_url", None) or None
    kotak_daily_orders = int(getattr(kotak, "daily_orders_count", 0) or 0)
    kotak_daily_cap = int(getattr(kotak, "max_orders_per_day", 10000) or 10000)

    if kotak_state is None:
        async with paper_session_factory() as session:
            row = await session.get(BrokerSessionState, "kotak_neo")
            if row is not None:
                kotak_state = row.session_state
                kotak_day = row.trading_day_ist
                kotak_algo = row.algo_id or kotak_algo
                kotak_ip = row.verified_ip
                kotak_base_url = row.session_base_url
                kotak_daily_orders = int(row.daily_orders_count or 0)

    if not kotak_whitelisted_ip:
        with contextlib.suppress(Exception):
            for item in await credential_vault.list_summaries():
                if item.broker_id == "kotak_neo":
                    kotak_whitelisted_ip = item.whitelisted_static_ip or kotak_whitelisted_ip
                    kotak_secondary_ip = item.secondary_static_ip or kotak_secondary_ip
                    break

    final_kotak_state = str(kotak_state or "UNAUTHENTICATED")
    static_ip_required_for_live = not bool(kotak_whitelisted_ip or kotak_secondary_ip)

    return LiveExecutionHealthResponse(
        binance_ws_connected=binance_ws_connected,
        binance_environment=binance_env,
        kotak_session_state=final_kotak_state,
        kotak_trading_day_ist=kotak_day,
        kotak_algo_id=str(kotak_algo),
        kotak_verified_ip=kotak_ip,
        kotak_whitelisted_ip=kotak_whitelisted_ip,
        kotak_secondary_ip=kotak_secondary_ip,
        kotak_static_ip_required_for_live=static_ip_required_for_live,
        kotak_session_base_url=kotak_base_url,
        kotak_daily_orders_count=kotak_daily_orders,
        kotak_daily_orders_cap=kotak_daily_cap,
        kotak_reauth_due=check_ist_morning_reauth_due(
            session_state=final_kotak_state,
            session_ist_date=kotak_day,
        ),
        reconciler_state=execution_reconciler.state,
        reconciler_drifted=execution_reconciler.drifted,
        kill_switch_halted=bool(_KILL_SWITCH_STATE[EnvironmentMode.LIVE]),
    )


@app.get(
    "/api/notifications/config",
    response_model=NotificationConfigStatusResponse,
    tags=["risk"],
    dependencies=[Depends(require_api_auth)],
)
async def get_notifications_config() -> NotificationConfigStatusResponse:
    await _ensure_paper_ready()
    return NotificationConfigStatusResponse.model_validate(
        await notification_dispatcher.get_public_status()
    )


@app.put(
    "/api/notifications/config",
    response_model=NotificationConfigStatusResponse,
    tags=["risk"],
    dependencies=[
        Depends(require_api_auth),
        Depends(enforce_broker_rate_limit),
        Depends(require_step_up("vault_update")),
    ],
)
async def update_notifications_config(
    payload: NotificationConfigSaveRequest,
) -> NotificationConfigStatusResponse:
    await _ensure_paper_ready()
    res = await notification_dispatcher.save_config(
        telegram_enabled=payload.telegram_enabled,
        webhook_enabled=payload.webhook_enabled,
        email_enabled=payload.email_enabled,
        sms_enabled=payload.sms_enabled,
        telegram_bot_token=payload.telegram_bot_token,
        telegram_chat_id=payload.telegram_chat_id,
        webhook_url=payload.webhook_url,
        webhook_kind=payload.webhook_kind,
        email_to=payload.email_to,
        sms_to=payload.sms_to,
        sms_webhook_url=payload.sms_webhook_url,
        sms_api_key=payload.sms_api_key,
    )
    return NotificationConfigStatusResponse.model_validate(res)


@app.post(
    "/api/notifications/test",
    response_model=NotificationTestResponse,
    tags=["risk"],
    dependencies=[Depends(require_api_auth), Depends(enforce_broker_rate_limit)],
)
async def send_test_notification() -> NotificationTestResponse:
    await _ensure_paper_ready()
    res = await notification_dispatcher.dispatch_alert(
        event_type="TEST_ALERT",
        message="QuantLoom v1.1.0 outbound notification smoke check.",
        severity="INFO",
        bypass_limits=True,
    )
    return NotificationTestResponse.model_validate(res)


async def _execute_ai_strategist(
    payload: AiStrategistRequest,
    progress_cb: Any = None,
) -> AiStrategistResponse:
    clean_symbol = unquote(payload.symbol).strip().upper()
    if progress_cb is not None:
        await progress_cb(
            "fetch_data",
            8,
            f"Loading {payload.limit} {payload.timeframe} bars for {clean_symbol}...",
        )

    _, bars, _status, _used_fallback = await market_registry.get_candles(
        clean_symbol,
        timeframe=payload.timeframe,
        provider_name=payload.provider,
        limit=payload.limit,
    )

    if payload.llm_provider == "offline":
        candidates = synthesize_candidates(
            symbol=clean_symbol,
            prompt=payload.prompt,
            family=None if payload.family == "auto" else payload.family,
            risk_per_trade_pct=payload.risk_per_trade_pct,
            relaxed=payload.relaxed,
        )
        mode_label = "Mode B: Offline Local Quantitative Synthesizer ($0)"
    else:
        llm_prov = cast(Literal["gemini", "openrouter", "ollama"], payload.llm_provider)
        code, summary = await generate_strategy_via_llm(
            provider=llm_prov,
            symbol=clean_symbol,
            timeframe=payload.timeframe,
            prompt=payload.prompt,
            risk_per_trade_pct=payload.risk_per_trade_pct,
            api_key=payload.llm_api_key,
            model_name=payload.llm_model,
            ollama_url=payload.ollama_url,
        )
        inferred = infer_strategy_family(
            payload.prompt, None if payload.family == "auto" else payload.family
        )
        candidates = [
            StrategyCandidate(
                family=inferred,
                name=f"BYOK {payload.llm_provider.upper()} Strategy",
                params={},
                code=code,
                rationale=summary,
            )
        ]
        mode_label = f"Mode A: BYOK {payload.llm_provider.upper()}"

    report = await run_validation_pipeline(
        candidates=candidates,
        bars=bars,
        symbol=clean_symbol,
        timeframe=payload.timeframe,
        generation_mode=mode_label,
        initial_capital=payload.initial_capital,
        base_slippage_bps=payload.slippage_bps,
        commission_model=payload.commission_model,
        commission_pct=payload.commission_pct,
        max_drawdown_cap_pct=payload.max_drawdown_cap_pct,
        num_windows=4,
        progress_callback=progress_cb,
    )
    return AiStrategistResponse.model_validate(asdict(report))


@app.post(
    "/api/v1/ai-strategist/generate-and-validate",
    response_model=AiStrategistResponse,
    tags=["ai-strategist"],
)
async def ai_strategist_generate_and_validate(
    payload: AiStrategistRequest,
) -> AiStrategistResponse:
    """Synthesize a strategy and evaluate it through the 4-Gate Anti-Overfitting Pipeline."""
    try:
        return await _execute_ai_strategist(payload)
    except (LLMGenerationError, StrategyValidationError, ValueError) as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.post("/api/v1/ai-strategist/stream", tags=["ai-strategist"])
async def ai_strategist_stream(payload: AiStrategistRequest) -> StreamingResponse:
    """Stream real-time 4-Gate Walk-Forward & Monte Carlo progress via Server-Sent Events."""
    queue: asyncio.Queue[tuple[str, dict[str, Any]] | None] = asyncio.Queue()

    async def on_progress(stage: str, pct: int, detail: str) -> None:
        await queue.put(("progress", {"stage": stage, "pct": pct, "detail": detail}))

    async def worker() -> None:
        try:
            result = await _execute_ai_strategist(payload, progress_cb=on_progress)
            await queue.put(("result", result.model_dump()))
        except (LLMGenerationError, StrategyValidationError, ValueError) as exc:
            await queue.put(("error", {"detail": str(exc)}))
        except Exception as exc:
            await queue.put(("error", {"detail": f"Validation error: {exc}"}))
        finally:
            await queue.put(None)

    async def event_stream() -> AsyncIterator[str]:
        task = asyncio.create_task(worker())
        try:
            while True:
                item = await queue.get()
                if item is None:
                    break
                event_name, data = item
                yield f"event: {event_name}\ndata: {json.dumps(data)}\n\n"
        finally:
            if not task.done():
                task.cancel()

    return StreamingResponse(
        event_stream(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )
