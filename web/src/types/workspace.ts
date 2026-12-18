/**
 * QuantLoom v2.0 workspace contracts (Phase 5).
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

/** `/api/health` liveness payload (Phase 1 contract, extended in Phase 2). */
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
// Phase 8: Indian F&O chain analytics (mirrors modules/derivatives/analytics.py)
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
