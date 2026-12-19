/**
 * QuantLoom v3.0 workspace contracts.
 *
 * These types mirror `docs/API_CONTRACTS.md` (REST envelope + `/ws/market`
 * frames) and the Pydantic records in `core/contracts.py`. Keep them in sync
 * whenever a backend contract changes.
 */

/** The eight Decision OS scopes exposed by the TopBar pill switcher. */
export type AssetScope =
  | "india_equity"
  | "india_fno"
  | "global_index"
  | "commodity"
  | "forex"
  | "us_equity"
  | "crypto"
  | "macro_news";

/** Asset classes that map 1:1 to the backend `AssetClass` enum. */
export type AssetClass = Exclude<AssetScope, "macro_news">;

/** The five workflow tabs of the unified Decision OS shell. */
export type WorkflowTab = "macro" | "flow" | "command" | "validation" | "journal";

/** Supported OHLCV bar resolutions. */
export type Timeframe = "1m" | "5m" | "15m" | "1h" | "4h" | "1d";

/** `QUANTLOOM_MODE` deployment mode. */
export type DeploymentMode = "local" | "public";

/** Feed routing mode returned by `/api/system/feed-mode`. */
export type FeedMode = "free" | "byo_api";

/** Provenance tier enum from the REST envelope contract. */
export type ProvenanceTier = "free" | "byo_api" | "cache";

/** Freshness enum from the REST envelope contract. */
export type Freshness = "live" | "delayed" | "cached" | "stale";

/** Provenance badge labels defined in `docs/BRAND_AND_UI.md` section 5. */
export type ProvenanceLabel = "LIVE_WS" | "DELAYED" | "CACHED" | "STALE";

/** `provenance` object of every successful `/api/*` response. */
export interface Provenance {
  source: string;
  tier: ProvenanceTier;
  freshness: Freshness;
  fetched_at: string;
  latency_ms: number;
}

/** Mandatory success envelope for every data-bearing `/api/*` response. */
export interface ApiResponse<T> {
  data: T;
  provenance: Provenance;
  warnings: string[];
}

/** Mandatory non-2xx error envelope. */
export interface ApiErrorEnvelope {
  error: {
    code: string;
    message: string;
    retryable: boolean;
  };
}

/** Normalized instrument returned by `/api/market/instruments`. */
export interface Instrument {
  canonical_id: string;
  symbol: string;
  venue: string;
  asset_class: AssetClass;
  name: string;
  currency: string | null;
  timezone: string | null;
  tick_size: number | null;
  lot_size: number | null;
  isin: string | null;
  active: boolean;
}

/** Raw OHLCV bar as serialized by `/api/market/bars` (ISO timestamps). */
export interface RawBar {
  canonical_id: string;
  timeframe: string;
  timestamp: string;
  open: number;
  high: number;
  low: number;
  close: number;
  volume: number;
  vwap: number | null;
  open_interest: number | null;
  turnover: number | null;
  source: string | null;
}

/** Chart-ready bar: `time` is a `UTCTimestamp` in Unix seconds. */
export interface ChartBar {
  time: number;
  open: number;
  high: number;
  low: number;
  close: number;
  volume: number;
}

/** A symbol pinned in the local SQLite or browser IndexedDB watchlist. */
export interface WatchlistItem {
  canonical_id: string;
  symbol: string;
  asset_class: AssetClass | null;
  added_at: string;
  notes?: string | null;
}

/** `/api/health` liveness payload. */
export interface HealthPayload {
  status: string;
  version: string;
  mode: DeploymentMode;
  auth_required: boolean;
  broker_execution_enabled: boolean;
  user_db_enabled?: boolean;
  r2_enabled?: boolean;
  duckdb_version?: string;
  active_ws_channels?: string[];
  active_ws_connections?: number;
}

/** `/api/calendar/status` payload: asset class -> market open flag. */
export type CalendarStatusMap = Partial<Record<AssetScope, boolean>>;

/** Normalized tick payload carried by a `/ws/market` `tick` frame. */
export interface TickPayload {
  price: number;
  change_pct?: number;
  timestamp?: number;
  source?: string;
  volume?: number;
  [key: string]: unknown;
}

/** Server -> client frame for `/ws/market` (all four keys always present). */
export interface WsServerMessage {
  op: "tick" | "alert" | "pong" | "error";
  channel: string;
  payload: Record<string, unknown>;
  ts: string;
}

/** Client -> server frame for `/ws/market`. */
export interface WsClientMessage {
  op: "subscribe" | "unsubscribe" | "ping";
  channels: string[];
}

/** Active symbol displayed by the Command Center workspace. */
export interface ActiveInstrument {
  canonicalId: string;
  symbol: string;
  name?: string;
  venue?: string;
  assetClass: AssetClass;
}

// ---------------------------------------------------------------------------
// Indian F&O chain analytics (mirrors modules/derivatives/analytics.py)
// ---------------------------------------------------------------------------

/** Option leg side as exposed by the chain endpoints. */
export type OptionType = "CE" | "PE";

/** OI/price quadrant label for a single option leg. */
export type BuildupLabel =
  | "Long Buildup"
  | "Short Buildup"
  | "Long Unwinding"
  | "Short Covering"
  | "Neutral";

/** One CE or PE leg of a strike in the API-facing option chain. */
export interface OptionLegView {
  canonical_id: string;
  strike: number;
  option_type: OptionType;
  ltp: number | null;
  bid: number | null;
  ask: number | null;
  volume: number | null;
  open_interest: number | null;
  oi_change: number | null;
  price_change: number | null;
  iv: number | null;
  delta: number | null;
  gamma: number | null;
  theta: number | null;
  vega: number | null;
  buildup: BuildupLabel;
}

/** Strike-grouped CE + PE row consumed by the option-chain table. */
export interface OptionChainRow {
  strike: number;
  is_atm: boolean;
  ce: OptionLegView | null;
  pe: OptionLegView | null;
  call_buildup: BuildupLabel | null;
  put_buildup: BuildupLabel | null;
}

/** Per-strike open interest and dealer gamma exposure point. */
export interface GexStrikePoint {
  strike: number;
  call_oi: number;
  put_oi: number;
  call_gex: number;
  put_gex: number;
  net_gex: number;
}

/** `/api/fno/chain` payload: summary metrics, GEX points, and chain rows. */
export interface OptionChainPayload {
  underlying: string;
  expiry_date: string;
  spot: number;
  lot_size: number;
  atm_strike: number;
  atm_straddle_price: number;
  expected_move_pct: number;
  pcr_oi: number;
  pcr_volume: number;
  max_pain: number;
  iv_skew_25d: number | null;
  total_ce_oi: number;
  total_pe_oi: number;
  total_ce_volume: number;
  total_pe_volume: number;
  call_wall_strike: number | null;
  put_wall_strike: number | null;
  zero_gamma_flip: number | null;
  total_net_gex: number;
  rows: OptionChainRow[];
  available_expiries: string[];
  gex_points: GexStrikePoint[];
  source: string;
  delayed: boolean;
  snapshot_ts: string | null;
}

/** `/api/fno/snapshots` entry (one archived timestamp per snapshot). */
export interface OptionSnapshotEntry {
  canonical_id: string;
  snapshot_ts: string;
}

/** `/api/india/flow/delivery` item: delivery metric with 20-day baseline. */
export interface DeliveryFlowItem {
  canonical_id: string;
  symbol: string;
  trade_date: string;
  close: number;
  traded_qty: number;
  deliverable_qty: number;
  delivery_pct: number;
  avg_20d_delivery_pct: number;
  spike_ratio: number;
  turnover_cr: number;
  is_spike: boolean;
}

/** `/api/india/flow/fii-dii` day: FII / DII cash-market net activity (₹ Cr). */
export interface FiiDiiDay {
  trade_date: string;
  fii_net_cr: number;
  dii_net_cr: number;
  fii_buy_cr: number | null;
  fii_sell_cr: number | null;
  dii_buy_cr: number | null;
  dii_sell_cr: number | null;
  source: string;
}

// ---------------------------------------------------------------------------
// Macro pulse, news wire, filings calendar, and fundamentals
// ---------------------------------------------------------------------------

/** Impact ranking shared by macro news and calendar events. */
export type MacroImpact = "low" | "medium" | "high";

/** One item in the Global Macro Driver Strip (`/api/macro/pulse`). */
export interface MacroDriverItem {
  canonical_id: string;
  symbol: string;
  label: string;
  name: string;
  value: number | null;
  change_pct: number | null;
  delta: number | null;
  unit: string | null;
  asset_class: AssetClass | null;
  tradable: boolean;
  freshness: Freshness | "missing";
  source: string;
  as_of: string | null;
  provenance: Provenance;
}

/** Deduplicated catalyst/news/filing row (`/api/macro/news`). */
export interface CatalystItem {
  id: string;
  canonical_ids: string[];
  category: string;
  title: string;
  summary: string | null;
  occurred_at: string;
  source: string | null;
  source_url: string | null;
  impact: MacroImpact;
  region: string | null;
  feed_id: string | null;
  attachment_url: string | null;
  payload?: Record<string, unknown>;
}

/** Upcoming macro/central-bank event (`/api/macro/calendar`). */
export interface MacroCalendarEvent {
  event_id: string;
  date_utc: string;
  region: "INDIA" | "US" | "GLOBAL" | string;
  title: string;
  category: string;
  impact: MacroImpact;
  previous: string | null;
  forecast: string | null;
  actual: string | null;
  countdown_hours: number;
  countdown_days: number;
}

/** Result payload for `POST /api/macro/refresh`. */
export interface MacroRefreshSummary {
  ingested_count: number;
  sources_ok: number;
  warnings: string[];
}

/** Query parameters for `GET /api/macro/news`. */
export interface MacroNewsParams {
  canonical_id?: string | null;
  category?: string | null;
  impact?: string | null;
  q?: string | null;
  limit?: number;
}

/** Query parameters for `GET /api/macro/calendar`. */
export interface MacroCalendarParams {
  region?: string | null;
  impact?: string | null;
  days_ahead?: number;
}

// ---------------------------------------------------------------------------
// Fundamentals, forensic quality, valuation bands, peers
// ---------------------------------------------------------------------------

export type PeriodType = "annual" | "quarterly";
export type ForensicSeverity = "pass" | "watch" | "red_flag" | "na";
export type ValuationMetric = "PE" | "EV_EBITDA";
export type ValuationZone = "undervalued" | "fair" | "stretched" | "na";

/** One normalized annual or quarterly statement period. */
export interface FinancialPeriod {
  period_end: string;
  period_type: PeriodType;
  currency: string;
  revenue: number | null;
  ebit: number | null;
  ebitda: number | null;
  net_income: number | null;
  eps: number | null;
  operating_cash_flow: number | null;
  capex: number | null;
  free_cash_flow: number | null;
  total_assets: number | null;
  current_liabilities: number | null;
  total_debt: number | null;
  cash_and_equivalents: number | null;
  shareholders_equity: number | null;
  accounts_receivable: number | null;
  interest_expense: number | null;
  shares_outstanding: number | null;
}

/** Derived quality/profitability ratios. */
export interface KeyRatios {
  roe_pct: number | null;
  roce_pct: number | null;
  debt_to_equity: number | null;
  interest_coverage: number | null;
  fcf_conversion_pct: number | null;
  cfo_to_pat_pct: number | null;
  revenue_cagr_3y_pct: number | null;
  pat_cagr_3y_pct: number | null;
}

/** One deterministic forensic-accounting quality check. */
export interface ForensicFlag {
  code: string;
  label: string;
  severity: ForensicSeverity;
  value_display: string;
  explanation: string;
}

/** Historical valuation distribution for the latest P/E or EV/EBITDA. */
export interface ValuationBand {
  metric: ValuationMetric;
  current: number | null;
  min_val: number | null;
  median: number | null;
  max_val: number | null;
  minus_1sd: number | null;
  plus_1sd: number | null;
  percentile_rank: number | null;
  zone: ValuationZone;
}

/** Insider/promoter and institutional ownership summary. */
export interface OwnershipSummary {
  promoter_or_insider_pct: number | null;
  institutional_pct: number | null;
  recent_insider_filings_count: number;
  note: string;
}

/** Full fundamentals + forensic quality payload. */
export interface FundamentalsPayload {
  canonical_id: string;
  sector: string | null;
  currency: string | null;
  supported: boolean;
  note: string | null;
  annual_periods: FinancialPeriod[];
  quarterly_periods: FinancialPeriod[];
  key_ratios: KeyRatios;
  forensic_flags: ForensicFlag[];
  valuation_bands: ValuationBand[];
  ownership_summary: OwnershipSummary;
}

/** One row of the same-sector peer comparison table. */
export interface PeerRow {
  canonical_id: string;
  symbol: string;
  name: string;
  sector: string | null;
  currency: string | null;
  is_active: boolean;
  supported: boolean;
  as_of: string | null;
  cached: boolean;
  roe_pct: number | null;
  roce_pct: number | null;
  debt_to_equity: number | null;
  cfo_to_pat_pct: number | null;
  revenue_cagr_3y_pct: number | null;
  pat_cagr_3y_pct: number | null;
  pe: number | null;
  ev_ebitda: number | null;
  pe_zone: ValuationZone;
  ev_ebitda_zone: ValuationZone;
}

// ---------------------------------------------------------------------------
// Multi-leg payoff & expiry-day margin simulator
// ---------------------------------------------------------------------------

/** Option/futures instrument type for a strategy leg. */
export type StrategyInstrumentType = "CE" | "PE" | "FUT";

/** Buy/sell direction for a strategy leg. */
export type StrategyAction = "BUY" | "SELL";

/** One editable leg of a multi-leg F&O strategy. */
export interface StrategyLeg {
  leg_id: string;
  instrument_type: StrategyInstrumentType;
  action: StrategyAction;
  strike: number | null;
  expiry: string;
  lots: number;
  lot_size: number | null;
  entry_price: number;
  iv: number | null;
  enabled: boolean;
}

/** Transparent 2026 margin estimate (always tagged `is_estimate: true`). */
export interface MarginEstimate {
  upfront_premium_required: number;
  net_credit_received: number;
  estimated_base_span_elm: number;
  expiry_day_extra_elm: number;
  calendar_benefit_lost_on_expiry: boolean;
  total_estimated_margin: number;
  margin_warnings: string[];
  is_estimate: boolean;
  disclaimer: string;
}

/** Round-trip 2026 transaction-cost preview. */
export interface CostPreview {
  brokerage: number;
  stt: number;
  exchange_charges: number;
  sebi_charges: number;
  stamp_duty: number;
  gst: number;
  total_charges: number;
  assume_square_off: boolean;
  notes: string[];
  disclaimer: string;
}

/** One spot-grid point of the expiry and What-If payoff curves. */
export interface PayoffPoint {
  spot: number;
  expiry_pnl: number;
  t_plus_pnl: number;
}

/** Net portfolio Greeks at the What-If spot. */
export interface NetGreeks {
  delta: number;
  gamma: number;
  theta_daily: number;
  vega: number;
}

/** Request body for `POST /api/fno/payoff/simulate`. */
export interface PayoffSimulationRequest {
  underlying: string;
  spot: number;
  legs: StrategyLeg[];
  spot_shift_pct?: number;
  iv_shift_pct?: number;
  days_forward?: number;
  risk_free_rate?: number;
  evaluation_date?: string | null;
  call_wall?: number | null;
  put_wall?: number | null;
  default_iv?: number;
}

/** Response payload for `POST /api/fno/payoff/simulate`. */
export interface PayoffSimulationResult {
  underlying: string;
  spot: number;
  shifted_spot: number;
  nearest_expiry: string;
  grid: PayoffPoint[];
  breakevens: number[];
  max_profit: number | null;
  max_loss: number | null;
  unlimited_profit: boolean;
  unlimited_loss: boolean;
  max_profit_display: string;
  max_loss_display: string;
  risk_reward_ratio: number | null;
  net_cost_adjusted_max_profit: number | null;
  net_cost_adjusted_max_loss: number | null;
  total_charges: number;
  net_greeks: NetGreeks;
  pop_pct: number;
  pop_net_pct: number;
  margin: MarginEstimate;
  costs: CostPreview;
  warnings: string[];
  call_wall: number | null;
  put_wall: number | null;
  resolved_legs: StrategyLeg[];
  is_estimate: boolean;
}

/** One-click strategy preset metadata from `GET /api/fno/payoff/presets`. */
export interface StrategyPresetMeta {
  id: string;
  name: string;
  bias: string;
  risk_profile: string;
  description: string;
}
