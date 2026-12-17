/**
 * Market data hook: REST history + live `/ws/market` ticks.
 *
 * History is loaded through `fetchBars` and normalized into chart-ready bars
 * (Unix seconds, strictly ascending, deduplicated). Live ticks arrive from the
 * shared `marketSocket` and are pushed to `subscribeTick` listeners so
 * `MarketChart` can call `series.update(...)` instead of replacing the dataset.
 */

import { useCallback, useEffect, useRef, useState } from "react";

import { fetchBars } from "../services/apiClient";
import { marketSocket } from "../services/wsClient";
import type { ChartBar, Provenance, RawBar, TickPayload, Timeframe } from "../types/workspace";

/** Seconds per timeframe, used to bucket live ticks into candles. */
export function timeframeSeconds(timeframe: Timeframe): number {
  switch (timeframe) {
    case "1m":
      return 60;
    case "5m":
      return 300;
    case "15m":
      return 900;
    case "1h":
      return 3_600;
    case "4h":
      return 14_400;
    case "1d":
      return 86_400;
    default:
      return 86_400;
  }
}

/**
 * Normalize raw REST bars for Lightweight Charts.
 *
 * ISO timestamps become `UTCTimestamp` values in **seconds**, the result is
 * sorted ascending and deduplicated by timestamp (last value wins).
 */
export function toChartBars(raw: RawBar[]): ChartBar[] {
  const byTime = new Map<number, ChartBar>();
  for (const bar of raw) {
    const parsed = Date.parse(bar.timestamp);
    if (!Number.isFinite(parsed)) continue;
    const time = Math.floor(parsed / 1000);
    byTime.set(time, {
      time,
      open: bar.open,
      high: bar.high,
      low: bar.low,
      close: bar.close,
      volume: Number.isFinite(bar.volume) ? bar.volume : 0,
    });
  }
  return [...byTime.values()].sort((a, b) => a.time - b.time);
}

/** Extract a usable tick from a `/ws/market` payload. */
export function parseTick(payload: Record<string, unknown>): TickPayload | null {
  const price = payload.price ?? payload.ltp ?? payload.last_price;
  if (typeof price !== "number" || !Number.isFinite(price)) return null;
  const tick: TickPayload = { ...payload, price };
  if (typeof payload.change_pct === "number") tick.change_pct = payload.change_pct;
  if (typeof payload.timestamp === "number") tick.timestamp = payload.timestamp;
  if (typeof payload.volume === "number") tick.volume = payload.volume;
  if (typeof payload.source === "string") tick.source = payload.source;
  return tick;
}

export interface UseMarketDataOptions {
  limit?: number;
}

export interface UseMarketDataResult {
  bars: ChartBar[];
  provenance: Provenance | null;
  warnings: string[];
  loading: boolean;
  error: string | null;
  live: boolean;
  lastTick: TickPayload | null;
  reload: () => void;
  subscribeTick: (listener: (tick: TickPayload) => void) => () => void;
}

export function useMarketData(
  canonicalId: string,
  timeframe: Timeframe,
  adjusted: boolean,
  options: UseMarketDataOptions = {},
): UseMarketDataResult {
  const limit = options.limit ?? 400;
  const [bars, setBars] = useState<ChartBar[]>([]);
  const [provenance, setProvenance] = useState<Provenance | null>(null);
  const [warnings, setWarnings] = useState<string[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [live, setLive] = useState(false);
  const [lastTick, setLastTick] = useState<TickPayload | null>(null);
  const [reloadToken, setReloadToken] = useState(0);

  const tickListeners = useRef(new Set<(tick: TickPayload) => void>());

  const subscribeTick = useCallback((listener: (tick: TickPayload) => void) => {
    tickListeners.current.add(listener);
    return () => {
      tickListeners.current.delete(listener);
    };
  }, []);

  const reload = useCallback(() => {
    setReloadToken((token) => token + 1);
  }, []);

  useEffect(() => {
    const controller = new AbortController();
    let active = true;

    setLoading(true);
    setError(null);

    fetchBars(canonicalId, timeframe, limit, adjusted, controller.signal)
      .then((envelope) => {
        if (!active) return;
        setBars(toChartBars(envelope.data));
        setProvenance(envelope.provenance);
        setWarnings(envelope.warnings);
        setLoading(false);
      })
      .catch((cause: unknown) => {
        if (!active || controller.signal.aborted) return;
        const message =
          cause instanceof Error ? cause.message : "Market data could not be loaded.";
        setError(message);
        setBars([]);
        setProvenance(null);
        setWarnings([]);
        setLoading(false);
      });

    return () => {
      active = false;
      controller.abort();
    };
  }, [canonicalId, timeframe, limit, adjusted, reloadToken]);

  useEffect(() => {
    setLive(false);
    setLastTick(null);
    if (!canonicalId) return;

    return marketSocket.subscribe(canonicalId, (message) => {
      if (message.op === "tick") {
        const tick = parseTick(message.payload);
        if (!tick) return;
        setLive(true);
        setLastTick(tick);
        for (const listener of tickListeners.current) listener(tick);
        return;
      }
      if (message.op === "error") {
        setLive(false);
      }
    });
  }, [canonicalId]);

  return {
    bars,
    provenance,
    warnings,
    loading,
    error,
    live,
    lastTick,
    reload,
    subscribeTick,
  };
}
