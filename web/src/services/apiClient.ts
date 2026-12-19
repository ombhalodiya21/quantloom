/**
 * Typed REST client for the QuantLoom FastAPI backend.
 *
 * Every call uses a relative `/api/...` path so the Vite dev proxy (and the
 * production static mount) resolves it. Data-bearing responses are unwrapped
 * from the mandatory `{ data, provenance, warnings }` envelope and non-2xx
 * responses raise a typed `ApiRequestError` built from the error envelope.
 */

import type {
  ApiErrorEnvelope,
  ApiResponse,
  AssetClass,
  CalendarStatusMap,
  CatalystItem,
  DeliveryFlowItem,
  FeedMode,
  FiiDiiDay,
  FundamentalsPayload,
  HealthPayload,
  Instrument,
  MacroCalendarEvent,
  MacroCalendarParams,
  MacroDriverItem,
  MacroNewsParams,
  MacroRefreshSummary,
  OptionChainPayload,
  OptionSnapshotEntry,
  PayoffSimulationRequest,
  PayoffSimulationResult,
  PeerRow,
  Provenance,
  RawBar,
  StrategyPresetMeta,
  Timeframe,
  WatchlistItem,
} from "../types/workspace";

/** Typed failure raised for any non-2xx or malformed API response. */
export class ApiRequestError extends Error {
  readonly code: string;
  readonly status: number;
  readonly retryable: boolean;

  constructor(code: string, message: string, status: number, retryable: boolean) {
    super(message);
    this.name = "ApiRequestError";
    this.code = code;
    this.status = status;
    this.retryable = retryable;
  }
}

type QueryValue = string | number | boolean | null | undefined;

/** Build a query string, skipping `null`/`undefined`/empty values. */
export function buildQuery(params: Record<string, QueryValue>): string {
  const search = new URLSearchParams();
  for (const [key, value] of Object.entries(params)) {
    if (value === null || value === undefined) continue;
    if (typeof value === "string" && value.trim() === "") continue;
    search.set(key, String(value));
  }
  const serialized = search.toString();
  return serialized ? `?${serialized}` : "";
}

function requestInit(init?: RequestInit): RequestInit {
  const headers = new Headers(init?.headers);
  if (!headers.has("Accept")) headers.set("Accept", "application/json");
  if (init?.body !== undefined && !headers.has("Content-Type")) {
    headers.set("Content-Type", "application/json");
  }
  return { ...init, headers };
}

async function readJson(response: Response): Promise<unknown> {
  try {
    return (await response.json()) as unknown;
  } catch {
    return null;
  }
}

function isErrorEnvelope(value: unknown): value is ApiErrorEnvelope {
  if (typeof value !== "object" || value === null) return false;
  const candidate = value as { error?: unknown };
  return typeof candidate.error === "object" && candidate.error !== null;
}

/**
 * Perform a request and unwrap the mandatory success envelope.
 */
export async function requestApi<T>(
  path: string,
  init?: RequestInit,
): Promise<ApiResponse<T>> {
  const response = await fetch(path, requestInit(init));
  const payload = await readJson(response);

  if (!response.ok) {
    const detail = isErrorEnvelope(payload) ? payload.error : null;
    throw new ApiRequestError(
      detail?.code ?? "REQUEST_FAILED",
      detail?.message ?? `Request failed with status ${response.status}.`,
      response.status,
      detail?.retryable ?? response.status >= 500,
    );
  }

  if (typeof payload !== "object" || payload === null) {
    throw new ApiRequestError(
      "INVALID_ENVELOPE",
      "Server returned a non-JSON response.",
      response.status,
      false,
    );
  }

  const envelope = payload as Partial<ApiResponse<T>>;
  if (!("data" in envelope) || !("provenance" in envelope)) {
    throw new ApiRequestError(
      "INVALID_ENVELOPE",
      "Server response is missing the QuantLoom data envelope.",
      response.status,
      false,
    );
  }

  return {
    data: envelope.data as T,
    provenance: envelope.provenance as Provenance,
    warnings: Array.isArray(envelope.warnings) ? envelope.warnings : [],
  };
}

/** `GET /api/health` — raw liveness payload (no data envelope). */
export async function fetchHealth(signal?: AbortSignal): Promise<HealthPayload> {
  const response = await fetch("/api/health", requestInit({ signal }));
  const payload = await readJson(response);
  if (!response.ok || typeof payload !== "object" || payload === null) {
    throw new ApiRequestError(
      "HEALTH_UNAVAILABLE",
      `Health check failed with status ${response.status}.`,
      response.status,
      true,
    );
  }
  return payload as HealthPayload;
}

/** `GET /api/market/instruments` — canonical registry lookup / search. */
export function fetchInstruments(
  assetClass?: AssetClass | null,
  q?: string,
  signal?: AbortSignal,
): Promise<ApiResponse<Instrument[]>> {
  const query = buildQuery({ asset_class: assetClass ?? undefined, q: q ?? undefined });
  return requestApi<Instrument[]>(`/api/market/instruments${query}`, { signal });
}

/** `GET /api/market/bars` — normalized OHLCV history for one instrument. */
export function fetchBars(
  canonicalId: string,
  timeframe: Timeframe,
  limit = 300,
  adjusted = false,
  signal?: AbortSignal,
): Promise<ApiResponse<RawBar[]>> {
  const query = buildQuery({
    canonical_id: canonicalId,
    timeframe,
    limit,
    adjusted,
  });
  return requestApi<RawBar[]>(`/api/market/bars${query}`, { signal });
}

/** `GET /api/calendar/status` — per asset class market open flags. */
export function fetchCalendarStatus(signal?: AbortSignal): Promise<ApiResponse<CalendarStatusMap>> {
  return requestApi<CalendarStatusMap>("/api/calendar/status", { signal });
}

/** `GET /api/system/feed-mode` — active feed routing mode. */
export async function getFeedMode(signal?: AbortSignal): Promise<FeedMode> {
  const envelope = await requestApi<{ mode: FeedMode }>("/api/system/feed-mode", { signal });
  return envelope.data.mode;
}

/** `POST /api/system/feed-mode` — switch between free and BYO-API feeds. */
export async function setFeedMode(mode: FeedMode): Promise<FeedMode> {
  const envelope = await requestApi<{ mode: FeedMode }>("/api/system/feed-mode", {
    method: "POST",
    body: JSON.stringify({ mode }),
  });
  return envelope.data.mode;
}

/** `GET /api/state/watchlists` — local SQLite watchlist (local mode only). */
export function fetchWatchlist(signal?: AbortSignal): Promise<ApiResponse<WatchlistItem[]>> {
  return requestApi<WatchlistItem[]>("/api/state/watchlists", { signal });
}

/** `POST /api/state/watchlists` — upsert one watchlist row (local mode only). */
export function addWatchlistItem(item: WatchlistItem): Promise<ApiResponse<WatchlistItem>> {
  return requestApi<WatchlistItem>("/api/state/watchlists", {
    method: "POST",
    body: JSON.stringify(item),
  });
}

/** `DELETE /api/state/watchlists/{canonical_id}` (local mode only). */
export function removeWatchlistItem(canonicalId: string): Promise<ApiResponse<unknown>> {
  return requestApi<unknown>(`/api/state/watchlists/${encodeURIComponent(canonicalId)}`, {
    method: "DELETE",
  });
}

// ---------------------------------------------------------------------------
// Indian F&O chain + cash-market flow
// ---------------------------------------------------------------------------

/** `GET /api/fno/chain` — enriched option chain with OI/GEX analytics. */
export function fetchOptionChain(
  underlying: string,
  expiry?: string | null,
  signal?: AbortSignal,
): Promise<ApiResponse<OptionChainPayload>> {
  const query = buildQuery({ underlying, expiry: expiry ?? undefined });
  return requestApi<OptionChainPayload>(`/api/fno/chain${query}`, { signal });
}

/** `GET /api/fno/snapshots` — archived intraday option-chain timestamps. */
export function fetchOptionSnapshots(
  underlying: string,
  tradeDate?: string | null,
  signal?: AbortSignal,
): Promise<ApiResponse<OptionSnapshotEntry[]>> {
  const query = buildQuery({
    underlying,
    trade_date: tradeDate ?? undefined,
  });
  return requestApi<OptionSnapshotEntry[]>(`/api/fno/snapshots${query}`, { signal });
}

/** `GET /api/india/flow/delivery` — delivery-% spikes vs 20-day baseline. */
export function fetchDeliveryFlow(
  minSpike = 1.5,
  limit = 30,
  signal?: AbortSignal,
): Promise<ApiResponse<DeliveryFlowItem[]>> {
  const query = buildQuery({ min_spike: minSpike, limit });
  return requestApi<DeliveryFlowItem[]>(`/api/india/flow/delivery${query}`, { signal });
}

/** `GET /api/india/flow/fii-dii` — FII / DII cash-market activity history. */
export function fetchFiiDiiFlow(
  days = 20,
  signal?: AbortSignal,
): Promise<ApiResponse<FiiDiiDay[]>> {
  const query = buildQuery({ days });
  return requestApi<FiiDiiDay[]>(`/api/india/flow/fii-dii${query}`, { signal });
}

// ---------------------------------------------------------------------------
// Macro pulse, news wire, filings calendar, and fundamentals
// ---------------------------------------------------------------------------

/** `GET /api/macro/pulse` — cross-asset Global Macro Driver Strip. */
export function fetchMacroPulse(
  extended = false,
  signal?: AbortSignal,
): Promise<ApiResponse<MacroDriverItem[]>> {
  const query = buildQuery({ extended: extended ? true : undefined });
  return requestApi<MacroDriverItem[]>(`/api/macro/pulse${query}`, { signal });
}

/** `GET /api/macro/news` — deduplicated filings, macro events, earnings, and news. */
export function fetchMacroNews(
  params: MacroNewsParams = {},
  signal?: AbortSignal,
): Promise<ApiResponse<CatalystItem[]>> {
  const query = buildQuery({
    canonical_id: params.canonical_id ?? undefined,
    category: params.category ?? undefined,
    impact: params.impact ?? undefined,
    q: params.q ?? undefined,
    limit: params.limit,
  });
  return requestApi<CatalystItem[]>(`/api/macro/news${query}`, { signal });
}

/** `GET /api/macro/calendar` — upcoming macro and central-bank events. */
export function fetchMacroCalendar(
  params: MacroCalendarParams = {},
  signal?: AbortSignal,
): Promise<ApiResponse<MacroCalendarEvent[]>> {
  const query = buildQuery({
    region: params.region ?? undefined,
    impact: params.impact ?? undefined,
    days_ahead: params.days_ahead,
  });
  return requestApi<MacroCalendarEvent[]>(`/api/macro/calendar${query}`, { signal });
}

/** `POST /api/macro/refresh` — ingest enabled RSS, SEC EDGAR, and FRED updates. */
export function triggerMacroRefresh(): Promise<ApiResponse<MacroRefreshSummary>> {
  return requestApi<MacroRefreshSummary>("/api/macro/refresh", { method: "POST" });
}

/**
 * `GET /api/fundamentals/{canonical_id}` — normalized statements, ratios,
 * forensic flags, valuation bands, and ownership for one equity.
 */
export function fetchFundamentals(
  canonicalId: string,
  refresh = false,
  signal?: AbortSignal,
): Promise<ApiResponse<FundamentalsPayload>> {
  const query = buildQuery({ refresh: refresh ? true : undefined });
  return requestApi<FundamentalsPayload>(
    `/api/fundamentals/${encodeURIComponent(canonicalId)}${query}`,
    { signal },
  );
}

/** `GET /api/fundamentals/{canonical_id}/peers` — same-sector peer rows. */
export function fetchFundamentalPeers(
  canonicalId: string,
  signal?: AbortSignal,
): Promise<ApiResponse<PeerRow[]>> {
  return requestApi<PeerRow[]>(
    `/api/fundamentals/${encodeURIComponent(canonicalId)}/peers`,
    { signal },
  );
}

// ---------------------------------------------------------------------------
// Multi-leg payoff & expiration-day margin simulator
// ---------------------------------------------------------------------------

/** `GET /api/fno/payoff/presets` — supported one-click strategy templates. */
export function fetchPayoffPresets(
  signal?: AbortSignal,
): Promise<ApiResponse<StrategyPresetMeta[]>> {
  return requestApi<StrategyPresetMeta[]>("/api/fno/payoff/presets", { signal });
}

/** `POST /api/fno/payoff/simulate` — payoff curve, Greeks, margin, and costs. */
export function simulatePayoff(
  request: PayoffSimulationRequest,
  signal?: AbortSignal,
): Promise<ApiResponse<PayoffSimulationResult>> {
  return requestApi<PayoffSimulationResult>("/api/fno/payoff/simulate", {
    method: "POST",
    body: JSON.stringify(request),
    signal,
  });
}
