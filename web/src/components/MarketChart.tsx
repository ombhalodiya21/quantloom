/**
 * Command Center market chart.
 *
 * TradingView Lightweight Charts v5.4 (`addSeries` API, `attributionLogo` on).
 * The chart instance is created exactly once per mount; theme changes re-theme
 * through `applyOptions`, history loads through `setData`, and `/ws/market`
 * ticks are applied with `series.update` so the visible range never resets.
 */

import {
  CandlestickSeries,
  ColorType,
  HistogramSeries,
  createChart,
} from "lightweight-charts";
import type {
  CandlestickData,
  HistogramData,
  IChartApi,
  ISeriesApi,
  Time,
  UTCTimestamp,
} from "lightweight-charts";
import { useEffect, useMemo, useRef, useState } from "react";

import { useMarketData } from "../hooks/useMarketData";
import type { Theme } from "../hooks/useTheme";
import type { ChartBar, TickPayload, Timeframe } from "../types/workspace";
import { ProvenanceBadge } from "./ProvenanceBadge";

const TIMEFRAMES: readonly Timeframe[] = ["1m", "5m", "15m", "1h", "4h", "1d"];

export interface ChartPalette {
  background: string;
  text: string;
  grid: string;
  border: string;
  up: string;
  down: string;
  upVolume: string;
  downVolume: string;
}

const CHART_PALETTES: Record<Theme, ChartPalette> = {
  dark: {
    background: "#070b14",
    text: "#94a3b8",
    grid: "#131c2e",
    border: "#1e293b",
    up: "#34d399",
    down: "#fb7185",
    upVolume: "rgba(52, 211, 153, 0.35)",
    downVolume: "rgba(251, 113, 133, 0.35)",
  },
  light: {
    background: "#ffffff",
    text: "#475569",
    grid: "#e2e8f0",
    border: "#cbd5e1",
    up: "#047857",
    down: "#be123c",
    upVolume: "rgba(4, 120, 87, 0.28)",
    downVolume: "rgba(190, 18, 60, 0.28)",
  },
};

/** Palette used for chart canvases and series colors. */
export function chartPalette(theme: Theme): ChartPalette {
  return CHART_PALETTES[theme];
}

const axisTimeFormatter = new Intl.DateTimeFormat(undefined, {
  hour: "2-digit",
  minute: "2-digit",
  hour12: false,
});

const crosshairTimeFormatter = new Intl.DateTimeFormat(undefined, {
  month: "short",
  day: "2-digit",
  hour: "2-digit",
  minute: "2-digit",
  hour12: false,
});

function formatAxisTime(time: Time): string {
  if (typeof time !== "number") return String(time);
  return axisTimeFormatter.format(new Date(time * 1000));
}

function formatCrosshairTime(time: Time): string {
  if (typeof time !== "number") return String(time);
  return crosshairTimeFormatter.format(new Date(time * 1000));
}

function toCandle(bar: ChartBar): CandlestickData<UTCTimestamp> {
  return {
    time: bar.time as UTCTimestamp,
    open: bar.open,
    high: bar.high,
    low: bar.low,
    close: bar.close,
  };
}

function toVolume(bar: ChartBar, palette: ChartPalette): HistogramData<UTCTimestamp> {
  return {
    time: bar.time as UTCTimestamp,
    value: bar.volume,
    color: bar.close >= bar.open ? palette.upVolume : palette.downVolume,
  };
}

function formatNumber(value: number, digits = 2): string {
  return value.toLocaleString(undefined, {
    minimumFractionDigits: digits,
    maximumFractionDigits: digits,
  });
}

function formatVolume(value: number): string {
  if (!Number.isFinite(value)) return "—";
  if (value >= 1_000_000_000) return `${(value / 1_000_000_000).toFixed(2)}B`;
  if (value >= 1_000_000) return `${(value / 1_000_000).toFixed(2)}M`;
  if (value >= 1_000) return `${(value / 1_000).toFixed(2)}K`;
  return value.toFixed(0);
}

export interface MarketChartProps {
  canonicalId: string;
  symbol: string;
  timeframe: Timeframe;
  onTimeframeChange: (timeframe: Timeframe) => void;
  adjusted: boolean;
  onAdjustedChange: (adjusted: boolean) => void;
  theme: Theme;
}

export function MarketChart({
  canonicalId,
  symbol,
  timeframe,
  onTimeframeChange,
  adjusted,
  onAdjustedChange,
  theme,
}: MarketChartProps) {
  const containerRef = useRef<HTMLDivElement | null>(null);
  const chartRef = useRef<IChartApi | null>(null);
  const candleRef = useRef<ISeriesApi<"Candlestick"> | null>(null);
  const volumeRef = useRef<ISeriesApi<"Histogram"> | null>(null);
  const lastBarRef = useRef<ChartBar | null>(null);
  const volumeByTime = useRef(new Map<number, number>());
  const paletteRef = useRef<ChartPalette>(chartPalette(theme));
  paletteRef.current = chartPalette(theme);

  const [hovered, setHovered] = useState<ChartBar | null>(null);

  const data = useMarketData(canonicalId, timeframe, adjusted);
  const { bars, subscribeTick } = data;

  // Create the chart exactly once per mount.
  useEffect(() => {
    const container = containerRef.current;
    if (!container) return;

    const palette = paletteRef.current;
    const chart = createChart(container, {
      autoSize: true,
      layout: {
        background: { type: ColorType.Solid, color: palette.background },
        textColor: palette.text,
        attributionLogo: true,
      },
      grid: {
        vertLines: { color: palette.grid },
        horzLines: { color: palette.grid },
      },
      rightPriceScale: {
        borderColor: palette.border,
        scaleMargins: { top: 0.08, bottom: 0.28 },
      },
      timeScale: {
        borderColor: palette.border,
        timeVisible: true,
        secondsVisible: false,
        tickMarkFormatter: (time: Time) => formatAxisTime(time),
      },
      localization: {
        timeFormatter: (time: Time) => formatCrosshairTime(time),
      },
    });

    const candles = chart.addSeries(CandlestickSeries, {
      upColor: palette.up,
      downColor: palette.down,
      borderUpColor: palette.up,
      borderDownColor: palette.down,
      wickUpColor: palette.up,
      wickDownColor: palette.down,
      priceLineVisible: false,
    });

    const volume = chart.addSeries(HistogramSeries, {
      priceFormat: { type: "volume" },
      priceScaleId: "volume",
      lastValueVisible: false,
      priceLineVisible: false,
    });
    volume.priceScale().applyOptions({ scaleMargins: { top: 0.82, bottom: 0 } });

    chart.subscribeCrosshairMove((param) => {
      if (!param.time || !param.seriesData) {
        setHovered(null);
        return;
      }
      const candle = param.seriesData.get(candles) as CandlestickData<Time> | undefined;
      if (!candle || candle.open === undefined) {
        setHovered(null);
        return;
      }
      const time = typeof param.time === "number" ? param.time : Number(param.time);
      setHovered({
        time,
        open: candle.open,
        high: candle.high,
        low: candle.low,
        close: candle.close,
        volume: volumeByTime.current.get(time) ?? 0,
      });
    });

    chartRef.current = chart;
    candleRef.current = candles;
    volumeRef.current = volume;

    return () => {
      chartRef.current = null;
      candleRef.current = null;
      volumeRef.current = null;
      chart.remove();
    };
  }, []);

  // Re-theme the existing chart without recreating it.
  useEffect(() => {
    const chart = chartRef.current;
    if (!chart) return;
    const palette = chartPalette(theme);

    chart.applyOptions({
      layout: {
        background: { type: ColorType.Solid, color: palette.background },
        textColor: palette.text,
        attributionLogo: true,
      },
      grid: {
        vertLines: { color: palette.grid },
        horzLines: { color: palette.grid },
      },
      rightPriceScale: { borderColor: palette.border },
      timeScale: { borderColor: palette.border },
    });

    candleRef.current?.applyOptions({
      upColor: palette.up,
      downColor: palette.down,
      borderUpColor: palette.up,
      borderDownColor: palette.down,
      wickUpColor: palette.up,
      wickDownColor: palette.down,
    });
  }, [theme]);

  // Replace the dataset only when the history actually changes.
  useEffect(() => {
    const candles = candleRef.current;
    const volume = volumeRef.current;
    if (!candles || !volume) return;

    const palette = paletteRef.current;
    candles.setData(bars.map(toCandle));
    volume.setData(bars.map((bar) => toVolume(bar, palette)));

    volumeByTime.current = new Map(bars.map((bar) => [bar.time, bar.volume]));
    lastBarRef.current = bars.length > 0 ? bars[bars.length - 1] : null;
    setHovered(null);
    chartRef.current?.timeScale().fitContent();
  }, [bars, theme]);

  // Apply live ticks incrementally.
  useEffect(() => {
    return subscribeTick((tick: TickPayload) => {
      const candles = candleRef.current;
      if (!candles) return;

      const last = lastBarRef.current;
      const tickTime = typeof tick.timestamp === "number" ? Math.floor(tick.timestamp) : null;
      const time =
        tickTime !== null
          ? Math.max(tickTime, last?.time ?? tickTime)
          : (last?.time ?? Math.floor(Date.now() / 1000));

      const price = tick.price;
      const bar: ChartBar =
        last && time <= last.time
          ? {
              time: last.time,
              open: last.open,
              high: Math.max(last.high, price),
              low: Math.min(last.low, price),
              close: price,
              volume: last.volume + (tick.volume ?? 0),
            }
          : {
              time,
              open: price,
              high: price,
              low: price,
              close: price,
              volume: tick.volume ?? 0,
            };

      lastBarRef.current = bar;
      candles.update(toCandle(bar));
      volumeRef.current?.update(toVolume(bar, paletteRef.current));
      volumeByTime.current.set(bar.time, bar.volume);
      setHovered(null);
    });
  }, [subscribeTick]);

  const readout = hovered ?? lastBarRef.current ?? null;
  const changePct = useMemo(() => {
    if (!readout || readout.open === 0) return null;
    return ((readout.close - readout.open) / readout.open) * 100;
  }, [readout]);

  const hasBars = bars.length > 0;
  const empty = !data.loading && !data.error && !hasBars;

  return (
    <section
      aria-labelledby="market-chart-heading"
      className="flex min-h-0 flex-col rounded-2xl border border-[var(--ql-border)] bg-[var(--ql-surface)]"
    >
      <div className="flex flex-wrap items-start justify-between gap-3 border-b border-[var(--ql-border)] px-4 py-3">
        <div className="min-w-0">
          <div className="flex flex-wrap items-center gap-2">
            <h2 id="market-chart-heading" className="text-base font-semibold tracking-tight">
              {symbol}
            </h2>
            <span
              data-testid="active-symbol"
              className="tabular-nums rounded border border-[var(--ql-border)] px-1.5 py-0.5 text-[11px] text-[var(--ql-subtle)]"
            >
              {canonicalId}
            </span>
            <ProvenanceBadge provenance={data.provenance} live={data.live} />
          </div>
          <p className="mt-1 text-[11px] text-[var(--ql-subtle)]">
            Candlesticks + volume · Lightweight Charts v5 · live `/ws/market` stream
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <div
            role="group"
            aria-label="Chart timeframe"
            className="inline-flex overflow-hidden rounded-lg border border-[var(--ql-border)]"
          >
            {TIMEFRAMES.map((item) => {
              const active = item === timeframe;
              return (
                <button
                  key={item}
                  type="button"
                  aria-pressed={active}
                  onClick={() => onTimeframeChange(item)}
                  className={`px-2 py-1 text-[11px] font-semibold transition-colors focus:outline-none focus-visible:ring-2 focus-visible:ring-[var(--ql-focus-ring)] ${
                    active
                      ? "bg-[var(--ql-accent-soft)] text-[var(--ql-accent)]"
                      : "text-[var(--ql-muted)] hover:bg-[var(--ql-surface-muted)] hover:text-[var(--ql-fg)]"
                  }`}
                >
                  {item}
                </button>
              );
            })}
          </div>

          <button
            type="button"
            role="switch"
            aria-checked={adjusted}
            aria-label="Adjusted for corporate actions"
            onClick={() => onAdjustedChange(!adjusted)}
            className={`inline-flex items-center gap-1.5 rounded-lg border px-2 py-1 text-[11px] font-semibold transition-colors focus:outline-none focus-visible:ring-2 focus-visible:ring-[var(--ql-focus-ring)] ${
              adjusted
                ? "border-[var(--ql-accent)] bg-[var(--ql-accent-soft)] text-[var(--ql-accent)]"
                : "border-[var(--ql-border)] text-[var(--ql-muted)] hover:text-[var(--ql-fg)]"
            }`}
          >
            Adjusted
          </button>
        </div>
      </div>

      {data.warnings.length > 0 ? (
        <ul className="border-b border-[var(--ql-border)] bg-[var(--ql-amber-soft)] px-4 py-2 text-[11px] leading-5 text-[var(--ql-amber)]">
          {data.warnings.map((warning) => (
            <li key={warning}>{warning}</li>
          ))}
        </ul>
      ) : null}

      <dl className="flex flex-wrap items-center gap-x-5 gap-y-1 border-b border-[var(--ql-border)] px-4 py-2 text-[11px]">
        <ReadoutCell label="O" value={readout ? formatNumber(readout.open) : "—"} />
        <ReadoutCell label="H" value={readout ? formatNumber(readout.high) : "—"} />
        <ReadoutCell label="L" value={readout ? formatNumber(readout.low) : "—"} />
        <ReadoutCell label="C" value={readout ? formatNumber(readout.close) : "—"} />
        <ReadoutCell label="V" value={readout ? formatVolume(readout.volume) : "—"} />
        {changePct !== null ? (
          <div className="flex items-baseline gap-1.5">
            <dt className="text-[var(--ql-subtle)]">Chg</dt>
            <dd
              className={`tabular-nums font-semibold ${
                changePct >= 0 ? "text-[var(--ql-success)]" : "text-[var(--ql-danger)]"
              }`}
            >
              {changePct >= 0 ? "+" : "−"}
              {Math.abs(changePct).toFixed(2)}%
            </dd>
          </div>
        ) : null}
      </dl>

      <div className="relative min-h-[320px] flex-1">
        <div ref={containerRef} data-testid="market-chart-canvas" className="h-[420px] w-full" />

        {data.loading ? (
          <div className="absolute inset-0 flex items-center justify-center bg-[var(--ql-surface)]/80 text-xs text-[var(--ql-muted)]">
            Loading {timeframe} bars for {symbol}…
          </div>
        ) : null}

        {data.error ? (
          <div className="absolute inset-0 flex flex-col items-center justify-center gap-2 bg-[var(--ql-surface)]/90 px-6 text-center">
            <p className="text-sm font-semibold text-[var(--ql-danger)]">
              Market data unavailable
            </p>
            <p className="max-w-sm text-xs leading-5 text-[var(--ql-muted)]">{data.error}</p>
            <button
              type="button"
              onClick={data.reload}
              className="rounded-lg border border-[var(--ql-border)] px-2.5 py-1 text-xs font-medium hover:border-[var(--ql-accent)] hover:text-[var(--ql-accent)] focus:outline-none focus-visible:ring-2 focus-visible:ring-[var(--ql-focus-ring)]"
            >
              Retry
            </button>
          </div>
        ) : null}

        {empty ? (
          <div className="absolute inset-0 flex flex-col items-center justify-center gap-1 bg-[var(--ql-surface)]/90 px-6 text-center">
            <p className="text-sm font-semibold">No bars returned</p>
            <p className="max-w-sm text-xs leading-5 text-[var(--ql-muted)]">
              {canonicalId} has no {timeframe} history in the current feed. Try another
              timeframe or switch the feed tier in the broker drawer.
            </p>
          </div>
        ) : null}
      </div>
    </section>
  );
}

function ReadoutCell({ label, value }: { label: string; value: string }) {
  return (
    <div className="flex items-baseline gap-1.5">
      <dt className="text-[var(--ql-subtle)]">{label}</dt>
      <dd className="tabular-nums font-semibold">{value}</dd>
    </div>
  );
}
