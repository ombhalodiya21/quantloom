from datetime import datetime
from enum import StrEnum
from typing import Any

from pydantic import BaseModel, Field

from .backtest.strategy import BacktestResult
from .market_data.base import OHLCVBar, ProviderStatus


class EnvironmentMode(StrEnum):
    BACKTEST = "backtest"
    PAPER = "paper"
    LIVE = "live"


class HealthResponse(BaseModel):
    status: str = "ok"
    engine: str = "quantloom-core"
    sandbox_mode: str = "DEV_SUBPROCESS_MODE"


class PublicContactRequest(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    email: str = Field(
        min_length=6,
        max_length=254,
        pattern=r"^[A-Za-z0-9.!#$%&'*+/=?^_`{|}~-]+@[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?(?:\.[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?)+$",
    )
    subject: str = Field(min_length=3, max_length=160)
    message: str = Field(min_length=10, max_length=5000)


class ScreenerInstrument(BaseModel):
    symbol: str
    name: str
    asset_class: str
    last_price: float
    change_pct: float
    volume: str
    signal: str


class CandleBar(BaseModel):
    time: int
    open: float
    high: float
    low: float
    close: float
    ema21: float


class OrderBookLevel(BaseModel):
    price: float
    size: float
    total: float


class OrderBookSnapshot(BaseModel):
    symbol: str
    spread: float
    bids: list[OrderBookLevel]
    asks: list[OrderBookLevel]


class PositionItem(BaseModel):
    symbol: str
    side: str
    quantity: float
    avg_entry: float
    mark_price: float
    unrealized_pnl: float
    environment: EnvironmentMode


class ExecutionLogEntry(BaseModel):
    id: str
    timestamp: datetime
    level: str
    environment: EnvironmentMode
    message: str


class WorkspaceSnapshot(BaseModel):
    environment: EnvironmentMode
    kill_switch_engaged: bool
    screener: list[ScreenerInstrument]
    order_book: OrderBookSnapshot
    positions: list[PositionItem]
    logs: list[ExecutionLogEntry]


class KillSwitchRequest(BaseModel):
    environment: EnvironmentMode
    reason: str = Field(default="Operator emergency halt", min_length=1, max_length=200)


class KillSwitchResponse(BaseModel):
    halted: bool
    environment: EnvironmentMode
    cancelled_orders: int
    timestamp: datetime
    message: str


class MarketCandlesResponse(BaseModel):
    symbol: str
    timeframe: str
    provider: str
    provider_status: ProviderStatus
    fallback: bool = False
    bars: list[OHLCVBar]


class BacktestRunRequest(BaseModel):
    project_id: str | None = None
    symbol: str = Field(..., min_length=1, max_length=32)
    timeframe: str = Field(default="1h", pattern="^(1m|5m|15m|1h|1d)$")
    provider: str = Field(default="auto", pattern="^(auto|binance|alpaca|finnhub|kotak_neo)$")
    start_date: str | None = Field(default=None, description="Optional ISO date YYYY-MM-DD")
    end_date: str | None = Field(default=None, description="Optional ISO date YYYY-MM-DD")
    initial_capital: float = Field(default=100000.0, gt=0.0, le=100_000_000.0)
    slippage_bps: float = Field(default=5.0, ge=0.0, le=500.0)
    commission_model: str = Field(
        default="binance_spot",
        pattern="^(binance_spot|binance_perp|kotak_neo_equity|kotak_neo_fno|custom)$",
    )
    commission_pct: float = Field(default=0.1, ge=0.0, le=5.0)
    tie_breaker: str = Field(default="worst_case", pattern="^(worst_case|ohlc_heuristic)$")
    max_volume_participation: float = Field(default=0.05, gt=0.0, le=1.0)
    maker_fee_bps: float | None = Field(default=None, ge=0.0, le=500.0)
    taker_fee_bps: float | None = Field(default=None, ge=0.0, le=500.0)
    funding_rate_bps: float = Field(default=0.0, ge=-100.0, le=100.0)
    india_segment: str | None = Field(
        default=None,
        pattern="^(NSE_EQ_CNC|NSE_EQ_MIS|NFO_FUT|NFO_OPT)$",
    )
    base_currency: str | None = Field(
        default=None,
        pattern="^(USD|INR|USDT|EUR|GBP|SGD)$",
    )
    margin_mode: str = Field(
        default="CASH",
        pattern="^(CASH|MIS_INTRADAY|NFO_SPAN|BINANCE_PERP)$",
    )
    limit: int = Field(default=250, ge=20, le=500)
    trials: int = Field(default=1, ge=1, le=100_000)
    name: str | None = Field(default=None, max_length=160)
    benchmark_symbol: str | None = Field(default=None, max_length=32)
    code: str = Field(..., min_length=10, max_length=50_000)


class BacktestRunResponse(BacktestResult):
    run_id: str | None = None
    provider: str
    fallback: bool = False
    bars: list[OHLCVBar]
    dsr: dict[str, Any] | None = None
    analytics: dict[str, Any] | None = None


class PaperBrokerStatusItem(BaseModel):
    mode: str
    label: str
    configured: bool
    endpoint: str


class PaperPositionSchema(BaseModel):
    symbol: str
    side: str
    qty: float
    avg_entry_price: float
    mark_price: float
    unrealized_pnl: float
    realized_pnl: float


class PaperOrderSchema(BaseModel):
    id: str
    portfolio_id: str
    broker_mode: str
    external_order_id: str | None = None
    symbol: str
    side: str
    order_type: str
    qty: float
    filled_qty: float
    limit_price: float | None = None
    stop_price: float | None = None
    take_profit_price: float | None = None
    stop_loss_price: float | None = None
    bracket_group_id: str | None = None
    status: str
    avg_fill_price: float | None = None
    reason: str | None = None
    created_at: str


class PaperFillSchema(BaseModel):
    id: str
    order_id: str
    symbol: str
    side: str
    order_type: str
    qty: float
    fill_price: float
    commission: float
    slippage_cost: float
    realized_pnl: float
    broker_mode: str
    executed_at: str


class PaperAccountSnapshot(BaseModel):
    portfolio_id: str
    name: str
    broker_mode: str
    currency: str
    initial_cash: float
    cash_balance: float
    equity: float
    unrealized_pnl: float
    realized_pnl: float
    slippage_bps: float
    positions: list[PaperPositionSchema]
    open_orders: list[PaperOrderSchema]
    fills: list[PaperFillSchema]
    broker_statuses: list[PaperBrokerStatusItem]


class PaperOrderCreateRequest(BaseModel):
    symbol: str = Field(..., min_length=1, max_length=32)
    side: str = Field(..., pattern="^(BUY|SELL|buy|sell)$")
    order_type: str = Field(
        default="MARKET",
        pattern="^(MARKET|LIMIT|STOP_LOSS|BRACKET|market|limit|stop_loss|bracket)$",
    )
    qty: float = Field(..., gt=0.0, le=10_000_000.0)
    limit_price: float | None = Field(default=None, gt=0.0)
    stop_price: float | None = Field(default=None, gt=0.0)
    take_profit_price: float | None = Field(default=None, gt=0.0)
    stop_loss_price: float | None = Field(default=None, gt=0.0)
    broker_mode: str | None = Field(
        default=None,
        pattern="^(quantloom_local|binance_testnet|alpaca_paper)$",
    )
    api_key: str = Field(default="")
    api_secret: str = Field(default="")


class PaperResetRequest(BaseModel):
    initial_cash: float = Field(default=100000.0, gt=0.0, le=100_000_000.0)
    currency: str = Field(default="USD", pattern="^(USD|INR)$")
    broker_mode: str = Field(
        default="quantloom_local",
        pattern="^(quantloom_local|binance_testnet|alpaca_paper)$",
    )
    slippage_bps: float = Field(default=5.0, ge=0.0, le=500.0)


class PaperModeRequest(BaseModel):
    broker_mode: str = Field(..., pattern="^(quantloom_local|binance_testnet|alpaca_paper)$")
    currency: str | None = Field(default=None, pattern="^(USD|INR)$")


class PaperStrategyDeployRequest(BaseModel):
    symbol: str = Field(..., min_length=1, max_length=32)
    timeframe: str = Field(default="1m", pattern="^(1m|5m|15m|1h|1d)$")
    broker_mode: str = Field(
        default="quantloom_local",
        pattern="^(quantloom_local|binance_testnet|alpaca_paper)$",
    )
    code: str = Field(..., min_length=10, max_length=50_000)
    api_key: str = Field(default="")
    api_secret: str = Field(default="")
    tick_interval_seconds: float = Field(default=2.0, ge=0.2, le=60.0)


class PaperStrategyLogItem(BaseModel):
    id: str
    run_id: str
    timestamp: str
    level: str
    message: str


class PaperStrategyRunSchema(BaseModel):
    run_id: str
    portfolio_id: str
    symbol: str
    timeframe: str
    broker_mode: str
    status: str
    logs: list[PaperStrategyLogItem] = []


class BrokerPluginInfoSchema(BaseModel):
    broker_id: str
    display_name: str
    asset_classes: list[str]
    supports_testnet: bool
    requires_static_ip: bool


class BrokerCredentialSaveRequest(BaseModel):
    broker_id: str = Field(..., min_length=2, max_length=32)
    environment: str = Field(default="testnet", pattern="^(testnet|live|prod)$")
    api_key: str = Field(default="")
    api_secret: str = Field(default="")
    consumer_key: str = Field(default="")
    access_token: str = Field(default="")
    mobile_number: str = Field(default="")
    ucc: str = Field(default="")
    totp_secret: str = Field(default="")
    totp_code: str = Field(default="")
    mpin: str = Field(default="")
    whitelisted_static_ip: str | None = Field(default=None)
    secondary_static_ip: str | None = Field(default=None)


class BrokerConnectRequest(BaseModel):
    totp_code: str = Field(default="")
    mpin: str = Field(default="")


class LiveOrderCreateRequest(BaseModel):
    symbol: str = Field(..., min_length=1, max_length=40)
    side: str = Field(..., pattern="^(BUY|SELL)$")
    order_type: str = Field(default="LIMIT")
    qty: float = Field(..., gt=0.0)
    price: float | None = Field(default=None, gt=0.0)
    trigger_price: float | None = Field(default=None, gt=0.0)
    product: str = Field(default="CNC")
    exchange_segment: str = Field(default="nse_cm")
    validity: str = Field(default="DAY")
    client_order_id: str | None = None
    reference_price: float | None = Field(default=None, gt=0.0)
    algo_id: str | None = None
    mpp_pct: float | None = Field(default=None, ge=0.0, le=20.0)


class RiskLimitsUpdateRequest(BaseModel):
    max_order_qty: float | None = Field(default=None, gt=0.0)
    max_order_notional: float | None = Field(default=None, gt=0.0)
    max_daily_loss: float | None = Field(default=None, gt=0.0)
    max_orders_per_sec: int | None = Field(default=None, ge=1, le=100)
    max_orders_per_day: int | None = Field(default=None, ge=1, le=100000)
    duplicate_debounce_seconds: float | None = Field(default=None, ge=0.0, le=60.0)


class RiskKillSwitchRequest(BaseModel):
    reason: str = Field(default="Operator emergency halt", min_length=1, max_length=200)
    flatten_positions: bool = False
    confirm_flatten: bool = False
    environment: EnvironmentMode | None = None


class RiskKillSwitchResponse(BaseModel):
    halted: bool
    cancelled_orders: int
    flattened_positions: int
    audit_log_id: int
    timestamp: str
    message: str


class RiskAuditLogItemSchema(BaseModel):
    id: int
    event_type: str
    actor: str
    broker_id: str | None = None
    details: str
    cancelled_orders: int
    flattened_positions: int
    created_at: str


class TelemetryBrokerStatusSchema(BaseModel):
    broker_id: str
    label: str
    configured: bool
    connected: bool


class SystemTelemetryResponse(BaseModel):
    outbound_ip: str | None = None
    server_time_utc: str
    ws_clients: int
    active_paper_runs: int
    brokers: list[TelemetryBrokerStatusSchema]


class AiStrategistRequest(BaseModel):
    symbol: str = Field(default="BTCUSDT", min_length=1, max_length=32)
    timeframe: str = Field(default="1h", pattern="^(1m|5m|15m|1h|1d)$")
    provider: str = Field(default="auto", pattern="^(auto|binance|alpaca|finnhub|kotak_neo)$")
    family: str = Field(
        default="auto",
        pattern="^(auto|regime_trend|volatility_mean_reversion|compression_breakout|multifactor_vol_target)$",
    )
    prompt: str = Field(
        default=(
            "Generate an institutional trend-following strategy with explicit ATR risk control."
        ),
        min_length=3,
        max_length=1500,
    )
    llm_provider: str = Field(default="offline", pattern="^(offline|gemini|openrouter|ollama)$")
    llm_api_key: str = Field(default="", max_length=512)
    llm_model: str = Field(default="", max_length=128)
    ollama_url: str = Field(default="", max_length=256)
    initial_capital: float = Field(default=100000.0, gt=0)
    risk_per_trade_pct: float = Field(default=1.0, ge=0.25, le=2.0)
    max_drawdown_cap_pct: float = Field(default=15.0, ge=2.0, le=50.0)
    slippage_bps: float = Field(default=5.0, ge=0.0, le=200.0)
    commission_model: str = Field(
        default="binance_spot",
        pattern="^(binance_spot|kotak_neo_equity|kotak_neo_fno|alpaca_paper|custom)$",
    )
    commission_pct: float = Field(default=0.1, ge=0.0, le=5.0)
    relaxed: bool = False
    limit: int = Field(default=900, ge=200, le=1000)


class AiWindowResultSchema(BaseModel):
    window_index: int
    is_bars: int
    oos_bars: int
    selected_candidate: str
    is_return_pct: float
    oos_return_pct: float
    oos_trades: int
    oos_sharpe: float


class AiGateCheckSchema(BaseModel):
    gate_id: str
    label: str
    status: str
    observed: str
    threshold: str
    explanation: str


class AiStrategistResponse(BaseModel):
    verdict: str
    strategy_name: str
    strategy_family: str
    generation_mode: str
    code: str
    rationale: str
    oos_win_rate_pct: float
    oos_expectancy_usd: float
    oos_profit_factor: float
    oos_sharpe_ratio: float
    oos_sortino_ratio: float
    oos_max_drawdown_pct: float
    oos_total_return_pct: float
    oos_trade_count: int
    wfo_efficiency: float
    mc_drawdown_95_pct: float
    mc_drawdown_median_pct: float
    mc_probability_of_ruin_pct: float
    mc_median_return_pct: float
    windows: list[AiWindowResultSchema]
    gates: list[AiGateCheckSchema]
    suggestions: list[str]
    oos_deflated_sharpe_ratio: float = 0.0
    oos_dsr_passes_95: bool = False
    dsr_trials_evaluated: int = 1
    disclaimer: str


class AuthSessionRequest(BaseModel):
    api_token: str = Field(default="")
    ttl_seconds: int | None = Field(default=None, ge=1, le=86400)


class AuthSessionResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    jti: str
    expires_in: int
    expires_at: str
    auth_required: bool


class AuthSessionRevokeRequest(BaseModel):
    token: str = Field(default="")


class AuthStatusResponse(BaseModel):
    auth_required: bool
    jwt_ttl_seconds: int
    step_up_ttl_seconds: int
    vault_key_count: int
    database_dialect: str


class StepUpRequest(BaseModel):
    action: str = Field(..., min_length=1, max_length=64)
    confirm_phrase: str = Field(default="CONFIRM", min_length=1, max_length=64)
    ttl_seconds: int | None = Field(default=None, ge=1, le=600)


class StepUpResponse(BaseModel):
    step_up_token: str
    action: str
    nonce: str
    expires_in: int
    expires_at: str


class LiveStrategyStartRequest(BaseModel):
    broker_id: str = Field(..., min_length=2, max_length=32)
    symbol: str = Field(..., min_length=1, max_length=32)
    timeframe: str = Field(default="1m", pattern="^(1m|5m|15m|1h|1d)$")
    code: str = Field(..., min_length=10, max_length=50_000)


class LiveStrategyRunSchema(BaseModel):
    run_id: str
    broker_id: str
    symbol: str
    timeframe: str
    status: str
    created_at: str


class EncryptedCredentialExportItem(BaseModel):
    broker_id: str
    environment: str
    api_key_masked: str
    encrypted_payload: str
    whitelisted_static_ip: str | None = None
    updated_at: str


class VaultExportResponse(BaseModel):
    key_count: int
    audit_log_id: int
    exported_at: str
    warning: str
    credentials: list[EncryptedCredentialExportItem]


class ReconciliationDiscrepancySchema(BaseModel):
    broker_id: str
    kind: str
    symbol: str
    detail: str


class ReconciliationStatusResponse(BaseModel):
    state: str
    drifted: bool
    last_checked_at: str | None = None
    discrepancies: list[ReconciliationDiscrepancySchema] = Field(default_factory=list)
    paused_runs: list[str] = Field(default_factory=list)


class NotificationConfigSaveRequest(BaseModel):
    telegram_enabled: bool = False
    webhook_enabled: bool = False
    email_enabled: bool = False
    sms_enabled: bool = False
    telegram_bot_token: str = ""
    telegram_chat_id: str = ""
    webhook_url: str = ""
    webhook_kind: str = "generic"
    email_to: str = ""
    sms_to: str = ""
    sms_webhook_url: str = ""
    sms_api_key: str = ""


class NotificationConfigStatusResponse(BaseModel):
    telegram_enabled: bool
    webhook_enabled: bool
    email_enabled: bool = False
    sms_enabled: bool = False
    telegram_configured: bool
    webhook_configured: bool
    email_configured: bool = False
    sms_configured: bool = False
    telegram_chat_id_masked: str | None = None
    webhook_url_masked: str | None = None
    webhook_kind: str = "generic"
    email_to: str = ""
    sms_to: str = ""


class NotificationTestResponse(BaseModel):
    sent: bool
    skipped_reason: str | None = None
    message: str = ""
    deliveries: list[dict[str, Any]] = Field(default_factory=list)


class LiveExecutionHealthResponse(BaseModel):
    binance_ws_connected: bool
    binance_environment: str
    kotak_session_state: str
    kotak_trading_day_ist: str | None = None
    kotak_algo_id: str = ""
    kotak_verified_ip: str | None = None
    kotak_whitelisted_ip: str | None = None
    kotak_secondary_ip: str | None = None
    kotak_static_ip_required_for_live: bool = True
    kotak_session_base_url: str | None = None
    kotak_daily_orders_count: int = 0
    kotak_daily_orders_cap: int = 10000
    kotak_reauth_due: bool
    reconciler_state: str
    reconciler_drifted: bool
    kill_switch_halted: bool
