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
