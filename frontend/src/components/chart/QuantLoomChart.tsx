'use client'

import { useEffect, useMemo, useRef, useState } from 'react'
import {
  CandlestickSeries,
  createChart,
  createSeriesMarkers,
  HistogramSeries,
  LineSeries,
  type ISeriesApi,
  type ISeriesMarkersPluginApi,
  type IPriceLine,
  type SeriesMarker,
  type Time,
} from 'lightweight-charts'
import { Camera, ChevronDown, History, SlidersHorizontal } from 'lucide-react'
import type {
  CurvePoint,
  ExecutionMarker,
  LiveTick,
  MarketProviderName,
  MarketTimeframe,
  OHLCVBar,
  ProviderStatus,
} from '@/lib/types'
import {
  computeReplayTelemetry,
  findNextSignalCursor,
  findPrevSignalCursor,
  normalizeReplayCursor,
  sliceReplayWindow,
  type ReplaySpeed,
} from '@/lib/marketReplay.mjs'
import { getThemeToken, getThemeTokenAlpha } from '@/lib/themePalette'
import { useTheme } from '../ThemeProvider'
import {
  computeBollingerBands,
  computeEMA,
  computeRSI,
  computeSMA,
  computeVWAP,
} from './indicators'
import { MarketReplayToolbar } from './MarketReplayToolbar'
import { SnapshotModal } from '../trading/SnapshotModal'

export type ChartTimeframe = MarketTimeframe | '4h'
export interface ChartPriceLine {
  id: string
  label: string
  price: number
  colorToken: string
}

interface QuantLoomChartProps {
  symbol: string
  bars: OHLCVBar[]
  timeframe: MarketTimeframe
  onTimeframeChange: (tf: MarketTimeframe) => void
  provider: MarketProviderName
  onProviderChange: (provider: MarketProviderName) => void
  providerStatus: ProviderStatus | null
  latestTick: LiveTick | null
  markers?: ExecutionMarker[]
  loading?: boolean
  chartTimeframe?: ChartTimeframe
  onChartTimeframeChange?: (timeframe: ChartTimeframe) => void
  priceLines?: ChartPriceLine[]
  replayEquityCurve?: CurvePoint[]
  replayInitialCapital?: number | null
}

const TIMEFRAMES: ChartTimeframe[] = ['1m', '5m', '15m', '1h', '4h', '1d']
const TIMEFRAME_SECONDS: Record<ChartTimeframe, number> = {
  '1m': 60,
  '5m': 300,
  '15m': 900,
  '1h': 3600,
  '4h': 14400,
  '1d': 86400,
}

const PROVIDERS: { value: MarketProviderName; label: string }[] = [
  { value: 'auto', label: 'Auto' },
  { value: 'binance', label: 'Binance' },
  { value: 'alpaca', label: 'Alpaca' },
  { value: 'finnhub', label: 'Finnhub' },
  { value: 'kotak_neo', label: 'Kotak Neo' },
]

// Deterministic theme palette helpers prevent DOM data-theme timing lag on toggles.

export function QuantLoomChart({
  symbol,
  bars,
  timeframe,
  onTimeframeChange,
  provider,
  onProviderChange,
  providerStatus,
  latestTick,
  markers = [],
  loading = false,
  chartTimeframe,
  onChartTimeframeChange,
  priceLines = [],
  replayEquityCurve = [],
  replayInitialCapital = null,
}: QuantLoomChartProps) {
  const { theme } = useTheme()
  const displayTimeframe: ChartTimeframe = chartTimeframe ?? timeframe
  const containerRef = useRef<HTMLDivElement | null>(null)
  const chartRef = useRef<ReturnType<typeof createChart> | null>(null)
  const candleSeriesRef = useRef<ISeriesApi<'Candlestick', Time> | null>(null)
  const smaSeriesRef = useRef<ISeriesApi<'Line', Time> | null>(null)
  const emaSeriesRef = useRef<ISeriesApi<'Line', Time> | null>(null)
  const vwapSeriesRef = useRef<ISeriesApi<'Line', Time> | null>(null)
  const bbUpperSeriesRef = useRef<ISeriesApi<'Line', Time> | null>(null)
  const bbLowerSeriesRef = useRef<ISeriesApi<'Line', Time> | null>(null)
  const rsiSeriesRef = useRef<ISeriesApi<'Line', Time> | null>(null)
  const volumeSeriesRef = useRef<ISeriesApi<'Histogram', Time> | null>(null)
  const markersPluginRef = useRef<ISeriesMarkersPluginApi<Time> | null>(null)
  const priceLinesRef = useRef<IPriceLine[]>([])
  const lastBarRef = useRef<OHLCVBar | null>(null)
  const fitDoneForDatasetRef = useRef<string>('')

  const [overlays, setOverlays] = useState({
    sma: true,
    ema: true,
    vwap: false,
    bb: false,
    rsi: false,
    volume: true,
  })
  const [snapshotOpen, setSnapshotOpen] = useState(false)
  const [indicatorsOpen, setIndicatorsOpen] = useState(false)
  const indicatorsMenuRef = useRef<HTMLDivElement | null>(null)
  const [replayActive, setReplayActive] = useState(false)
  const [replayPlaying, setReplayPlaying] = useState(false)
  const [replaySpeed, setReplaySpeed] = useState<ReplaySpeed>(2)
  const [replayCursor, setReplayCursor] = useState<number>(1)

  useEffect(() => {
    if (!indicatorsOpen) return undefined
    const handleOutside = (event: MouseEvent) => {
      if (
        indicatorsMenuRef.current &&
        !indicatorsMenuRef.current.contains(event.target as Node)
      ) {
        setIndicatorsOpen(false)
      }
    }
    const handleEsc = (event: KeyboardEvent) => {
      if (event.key === 'Escape') setIndicatorsOpen(false)
    }
    document.addEventListener('mousedown', handleOutside)
    document.addEventListener('keydown', handleEsc)
    return () => {
      document.removeEventListener('mousedown', handleOutside)
      document.removeEventListener('keydown', handleEsc)
    }
  }, [indicatorsOpen])

  const activeIndicatorCount = Object.values(overlays).filter(Boolean).length

  const sortedBars = useMemo(() => {
    const seen = new Set<number>()
    const unique = [...bars]
      .sort((a, b) => a.timestamp - b.timestamp)
      .filter((bar) => {
        if (seen.has(bar.timestamp)) return false
        seen.add(bar.timestamp)
        return true
      })
    if (displayTimeframe !== '4h') return unique
    const groups = new Map<number, OHLCVBar[]>()
    for (const bar of unique) {
      const bucket = Math.floor(bar.timestamp / TIMEFRAME_SECONDS['4h']) * TIMEFRAME_SECONDS['4h']
      groups.set(bucket, [...(groups.get(bucket) ?? []), bar])
    }
    return [...groups.entries()].map(([timestamp, group]) => ({
      timestamp,
      open: group[0].open,
      high: Math.max(...group.map((bar) => bar.high)),
      low: Math.min(...group.map((bar) => bar.low)),
      close: group[group.length - 1].close,
      volume: group.reduce((total, bar) => total + bar.volume, 0),
    }))
  }, [bars, displayTimeframe])

  const safeReplayCursor = normalizeReplayCursor(replayCursor, sortedBars.length)

  const replaySlice = useMemo(
    () =>
      replayActive
        ? sliceReplayWindow(sortedBars, markers, safeReplayCursor)
        : {
            visibleBars: sortedBars,
            visibleMarkers: markers,
            cursor: sortedBars.length,
            currentBar: sortedBars.at(-1) ?? null,
            currentTime: sortedBars.at(-1)?.timestamp ?? 0,
          },
    [replayActive, sortedBars, markers, safeReplayCursor],
  )

  const activeBars = replaySlice.visibleBars
  const activeMarkers = replaySlice.visibleMarkers

  const replayTelemetry = useMemo(
    () =>
      computeReplayTelemetry(
        sortedBars,
        markers,
        safeReplayCursor,
        replayEquityCurve,
        replayInitialCapital,
      ),
    [sortedBars, markers, safeReplayCursor, replayEquityCurve, replayInitialCapital],
  )

  const prevSignalCursor = useMemo(
    () => findPrevSignalCursor(sortedBars, markers, safeReplayCursor),
    [sortedBars, markers, safeReplayCursor],
  )
  const nextSignalCursor = useMemo(
    () => findNextSignalCursor(sortedBars, markers, safeReplayCursor),
    [sortedBars, markers, safeReplayCursor],
  )

  const hasBars = sortedBars.length > 0

  useEffect(() => {
    if (!replayActive || !replayPlaying || sortedBars.length === 0) return undefined
    const tickMs = Math.max(40, Math.round(720 / replaySpeed))
    const timer = window.setInterval(() => {
      setReplayCursor((prev) => {
        const clamped = normalizeReplayCursor(prev, sortedBars.length)
        if (clamped >= sortedBars.length) {
          setReplayPlaying(false)
          return sortedBars.length
        }
        return clamped + 1
      })
    }, tickMs)
    return () => window.clearInterval(timer)
  }, [replayActive, replayPlaying, replaySpeed, sortedBars.length])

  useEffect(() => {
    const container = containerRef.current
    if (!container || !hasBars) return undefined

    const bg = getThemeToken(theme, '--bg-canvas')
    const grid = getThemeToken(theme, '--border-subtle')
    const textColor = getThemeToken(theme, '--text-muted')
    const borderColor = getThemeToken(theme, '--border-subtle')
    const blue = getThemeToken(theme, '--accent-blue')
    const elevated = getThemeToken(theme, '--bg-elevated')
    const emerald = getThemeToken(theme, '--accent-emerald')
    const crimson = getThemeToken(theme, '--accent-crimson')

    const chart = createChart(container, {
      autoSize: false,
      width: container.clientWidth || 640,
      height: container.clientHeight || 340,
      layout: {
        background: { color: bg },
        textColor,
        attributionLogo: true,
      },
      grid: {
        vertLines: { color: grid },
        horzLines: { color: grid },
      },
      rightPriceScale: {
        borderColor,
        scaleMargins: { top: 0.08, bottom: 0.1 },
      },
      timeScale: {
        borderColor,
        timeVisible: displayTimeframe !== '1d',
        secondsVisible: false,
      },
      crosshair: {
        vertLine: { color: blue, labelBackgroundColor: elevated },
        horzLine: { color: blue, labelBackgroundColor: elevated },
      },
    })
    chartRef.current = chart

    const candleSeries = chart.addSeries(
      CandlestickSeries,
      {
        upColor: emerald,
        downColor: crimson,
        borderUpColor: emerald,
        borderDownColor: crimson,
        wickUpColor: emerald,
        wickDownColor: crimson,
      },
      0,
    )
    candleSeriesRef.current = candleSeries

    smaSeriesRef.current = overlays.sma
      ? chart.addSeries(
          LineSeries,
          { color: getThemeToken(theme, '--accent-amber'), lineWidth: 2, priceLineVisible: false },
          0,
        )
      : null

    emaSeriesRef.current = overlays.ema
      ? chart.addSeries(
          LineSeries,
          { color: blue, lineWidth: 2, priceLineVisible: false },
          0,
        )
      : null

    vwapSeriesRef.current = overlays.vwap
      ? chart.addSeries(
          LineSeries,
          {
            color: getThemeToken(theme, '--accent-cyan'),
            lineWidth: 2,
            lineStyle: 2,
            priceLineVisible: false,
          },
          0,
        )
      : null

    if (overlays.bb) {
      bbUpperSeriesRef.current = chart.addSeries(
        LineSeries,
        {
          color: getThemeToken(theme, '--accent-indigo'),
          lineWidth: 1,
          lineStyle: 2,
          priceLineVisible: false,
        },
        0,
      )
      bbLowerSeriesRef.current = chart.addSeries(
        LineSeries,
        {
          color: getThemeToken(theme, '--accent-indigo'),
          lineWidth: 1,
          lineStyle: 2,
          priceLineVisible: false,
        },
        0,
      )
    } else {
      bbUpperSeriesRef.current = null
      bbLowerSeriesRef.current = null
    }

    if (overlays.rsi) {
      const rsiPane = chart.addPane()
      const rsiPaneIdx = rsiPane.paneIndex()
      const rsiSeries = chart.addSeries(
        LineSeries,
        {
          color: getThemeToken(theme, '--accent-amber'),
          lineWidth: 1,
          priceLineVisible: false,
        },
        rsiPaneIdx,
      )
      rsiSeries.createPriceLine({
        price: 70,
        color: getThemeTokenAlpha(theme, '--accent-crimson', 0.45),
        lineWidth: 1,
        lineStyle: 2,
        axisLabelVisible: true,
        title: 'OB',
      })
      rsiSeries.createPriceLine({
        price: 30,
        color: getThemeTokenAlpha(theme, '--accent-emerald', 0.45),
        lineWidth: 1,
        lineStyle: 2,
        axisLabelVisible: true,
        title: 'OS',
      })
      rsiSeriesRef.current = rsiSeries
      rsiPane.setHeight?.(80)
    } else {
      rsiSeriesRef.current = null
    }

    if (overlays.volume) {
      const volumePane = chart.addPane()
      const volumePaneIdx = volumePane.paneIndex()
      const volumeSeries = chart.addSeries(
        HistogramSeries,
        {
          priceFormat: { type: 'volume' },
          priceScaleId: '',
          priceLineVisible: false,
          lastValueVisible: false,
        },
        volumePaneIdx,
      )
      volumeSeriesRef.current = volumeSeries
      volumePane.setHeight?.(85)
    } else {
      volumeSeriesRef.current = null
    }

    const plugin = createSeriesMarkers(candleSeries, [])
    markersPluginRef.current = plugin

    const observer = new ResizeObserver((entries) => {
      const entry = entries[0]
      if (!entry) return
      const width = Math.floor(entry.contentRect.width)
      const height = Math.floor(entry.contentRect.height)
      if (width > 0 && height > 0) {
        chart.resize(width, height, true)
      }
    })
    observer.observe(container)

    return () => {
      observer.disconnect()
      chartRef.current = null
      candleSeriesRef.current = null
      smaSeriesRef.current = null
      emaSeriesRef.current = null
      vwapSeriesRef.current = null
      bbUpperSeriesRef.current = null
      bbLowerSeriesRef.current = null
      rsiSeriesRef.current = null
      volumeSeriesRef.current = null
      markersPluginRef.current = null
      fitDoneForDatasetRef.current = ''
      chart.remove()
    }
  }, [hasBars, timeframe, displayTimeframe, theme, overlays])

  useEffect(() => {
    const candleSeries = candleSeriesRef.current
    if (!candleSeries || activeBars.length === 0) return

    candleSeries.setData(
      activeBars.map((bar) => ({
        time: bar.timestamp as Time,
        open: bar.open,
        high: bar.high,
        low: bar.low,
        close: bar.close,
      })),
    )
    lastBarRef.current = activeBars.at(-1) ?? null

    if (smaSeriesRef.current) {
      smaSeriesRef.current.setData(
        computeSMA(activeBars, 20).map((pt) => ({ time: pt.time as Time, value: pt.value })),
      )
    }
    if (emaSeriesRef.current) {
      emaSeriesRef.current.setData(
        computeEMA(activeBars, 21).map((pt) => ({ time: pt.time as Time, value: pt.value })),
      )
    }
    if (vwapSeriesRef.current) {
      vwapSeriesRef.current.setData(
        computeVWAP(activeBars).map((pt) => ({ time: pt.time as Time, value: pt.value })),
      )
    }
    if (bbUpperSeriesRef.current && bbLowerSeriesRef.current) {
      const bb = computeBollingerBands(activeBars, 20, 2)
      bbUpperSeriesRef.current.setData(
        bb.map((pt) => ({ time: pt.time as Time, value: pt.upper })),
      )
      bbLowerSeriesRef.current.setData(
        bb.map((pt) => ({ time: pt.time as Time, value: pt.lower })),
      )
    }
    if (rsiSeriesRef.current) {
      rsiSeriesRef.current.setData(
        computeRSI(activeBars, 14).map((pt) => ({ time: pt.time as Time, value: pt.value })),
      )
    }
    if (volumeSeriesRef.current) {
      volumeSeriesRef.current.setData(
        activeBars.map((bar) => ({
          time: bar.timestamp as Time,
          value: bar.volume,
          color:
            bar.close >= bar.open
              ? getThemeTokenAlpha(theme, '--accent-emerald', 0.48)
              : getThemeTokenAlpha(theme, '--accent-crimson', 0.48),
        })),
      )
    }

    const datasetKey = `${symbol}:${displayTimeframe}:${sortedBars.length}`
    if (!replayActive && fitDoneForDatasetRef.current !== datasetKey) {
      chartRef.current?.timeScale().fitContent()
      fitDoneForDatasetRef.current = datasetKey
    } else if (replayActive && activeBars.length <= 2) {
      chartRef.current?.timeScale().fitContent()
    }
  }, [activeBars, displayTimeframe, replayActive, sortedBars.length, symbol, theme, overlays])

  useEffect(() => {
    const series = candleSeriesRef.current
    if (!series) return
    priceLinesRef.current.forEach((line) => series.removePriceLine(line))
    priceLinesRef.current = priceLines.filter((line) => Number.isFinite(line.price) && line.price > 0).map((line) => series.createPriceLine({
      price: line.price,
      title: line.label,
      color: getThemeToken(theme, line.colorToken),
      lineWidth: 1,
      lineStyle: 2,
      axisLabelVisible: true,
      axisLabelColor: getThemeToken(theme, line.colorToken),
    }))
    return () => {
      priceLinesRef.current.forEach((line) => series.removePriceLine(line))
      priceLinesRef.current = []
    }
  }, [priceLines, sortedBars, theme, overlays])

  // Apply Buy/Sell execution markers via v5 markers plugin
  useEffect(() => {
    const plugin = markersPluginRef.current
    if (!plugin) return
    const formatted: SeriesMarker<Time>[] = [...activeMarkers]
      .sort((a, b) => a.time - b.time)
      .map((m) => ({
        time: m.time as Time,
        position: m.side === 'buy' ? 'belowBar' : 'aboveBar',
        color: getThemeToken(theme, m.side === 'buy' ? '--accent-emerald' : '--accent-crimson'),
        shape: m.side === 'buy' ? 'arrowUp' : 'arrowDown',
        text: m.text ?? m.side.toUpperCase(),
      }))
    plugin.setMarkers(formatted)
  }, [activeMarkers, activeBars, theme, overlays])

  // Real-time tick updates via series.update()
  useEffect(() => {
    if (replayActive || !latestTick || !candleSeriesRef.current || !lastBarRef.current) return
    const prevBar = lastBarRef.current
    const step = TIMEFRAME_SECONDS[displayTimeframe]
    const tickBucket = Math.floor(latestTick.timestamp / step) * step
    const barTime = Math.max(prevBar.timestamp, tickBucket)

    const nextBar: OHLCVBar =
      barTime === prevBar.timestamp
        ? {
            timestamp: barTime,
            open: prevBar.open,
            high: Math.max(prevBar.high, latestTick.price),
            low: Math.min(prevBar.low, latestTick.price),
            close: latestTick.price,
            volume: prevBar.volume,
          }
        : {
            timestamp: barTime,
            open: prevBar.close,
            high: Math.max(prevBar.close, latestTick.price),
            low: Math.min(prevBar.close, latestTick.price),
            close: latestTick.price,
            volume: 1,
          }

    lastBarRef.current = nextBar
    candleSeriesRef.current.update({
      time: nextBar.timestamp as Time,
      open: nextBar.open,
      high: nextBar.high,
      low: nextBar.low,
      close: nextBar.close,
    })

    if (volumeSeriesRef.current) {
      volumeSeriesRef.current.update({
        time: nextBar.timestamp as Time,
        value: nextBar.volume,
        color:
          nextBar.close >= nextBar.open
            ? getThemeTokenAlpha(theme, '--accent-emerald', 0.48)
            : getThemeTokenAlpha(theme, '--accent-crimson', 0.48),
      })
    }
  }, [replayActive, latestTick, timeframe, displayTimeframe, theme])

  const displayPrice = replayActive
    ? replaySlice.currentBar?.close
    : (latestTick?.price ?? sortedBars.at(-1)?.close)
  const decimals = displayPrice !== undefined && displayPrice < 10 ? 4 : 2

  const handleToggleReplay = () => {
    if (replayActive) {
      setReplayPlaying(false)
      setReplayActive(false)
      fitDoneForDatasetRef.current = ''
      return
    }
    const startCursor = Math.max(1, Math.floor(sortedBars.length * 0.25) || 1)
    setReplayCursor(startCursor)
    setReplayPlaying(false)
    setReplayActive(true)
  }

  return (
    <div data-chart-theme={theme} className="flex h-full min-h-0 min-w-0 flex-col bg-[var(--ql-bg)]">
      {/* Compact Single-Row Chart Toolbar */}
      <div className="flex h-9 min-w-0 shrink-0 items-center justify-between gap-2 border-b border-[var(--border-subtle)] bg-[var(--bg-surface)] px-2.5 text-xs">
        <div className="flex min-w-0 flex-1 items-center gap-2 overflow-x-auto whitespace-nowrap">
          <span className="shrink-0 font-display font-semibold text-[var(--text-primary)]">{symbol}</span>
          <span className="font-mono font-semibold tabular-nums text-[var(--accent-cyan)]">
            {displayPrice !== undefined ? displayPrice.toFixed(decimals) : '--'}
          </span>

          {/* Timeframe Toggles */}
          <div
            role="group"
            aria-label="Chart timeframe"
            className="inline-flex items-center gap-0.5 font-mono text-[11px]"
          >
            {TIMEFRAMES.map((tf) => (
              <button
                key={tf}
                type="button"
                onClick={() => {
                  if (onChartTimeframeChange) onChartTimeframeChange(tf)
                  else if (tf !== '4h') onTimeframeChange(tf)
                }}
                disabled={!onChartTimeframeChange && tf === '4h'}
                className={`rounded px-1.5 py-0.5 transition ${
                  displayTimeframe === tf
                    ? 'bg-[var(--bg-elevated)] font-semibold text-[var(--accent-blue)]'
                    : 'text-[var(--text-muted)] hover:text-[var(--text-primary)] disabled:cursor-not-allowed disabled:opacity-40'
                }`}
              >
                {tf === '1h' ? '1H' : tf === '4h' ? '4H' : tf === '1d' ? '1D' : tf}
              </button>
            ))}
          </div>

          {/* Progressive Disclosure Indicator Dropdown */}
          <div ref={indicatorsMenuRef} className="relative">
            <button
              type="button"
              aria-expanded={indicatorsOpen}
              onClick={() => setIndicatorsOpen((prev) => !prev)}
              className={`inline-flex items-center gap-1 rounded border px-2 py-0.5 font-mono text-[11px] transition ${
                indicatorsOpen
                  ? 'border-[var(--accent-blue)] bg-[var(--bg-canvas)] text-[var(--text-primary)]'
                  : 'border-[var(--border-subtle)] bg-[var(--bg-canvas)] text-[var(--text-muted)] hover:border-[var(--accent-blue)] hover:text-[var(--text-primary)]'
              }`}
            >
              <SlidersHorizontal className="h-3 w-3" />
              <span>Indicators ({activeIndicatorCount})</span>
              <ChevronDown className="h-3 w-3" />
            </button>

            {indicatorsOpen && (
              <div className="absolute left-0 top-7 z-40 w-48 rounded-md border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-2 shadow-lg">
                <p className="mb-1.5 px-1 font-mono text-[10px] uppercase tracking-wider text-[var(--text-muted)]">
                  Chart Overlays &amp; Panes
                </p>
                {(
                  [
                    { key: 'sma', label: 'SMA (20)', dot: 'var(--accent-amber)' },
                    { key: 'ema', label: 'EMA (21)', dot: 'var(--accent-blue)' },
                    { key: 'vwap', label: 'VWAP Session', dot: 'var(--accent-cyan)' },
                    { key: 'bb', label: 'Bollinger (20,2)', dot: 'var(--accent-indigo)' },
                    { key: 'rsi', label: 'RSI Pane (14)', dot: 'var(--accent-amber)' },
                    { key: 'volume', label: 'Volume Pane', dot: 'var(--accent-emerald)' },
                  ] as const
                ).map((item) => (
                  <label
                    key={item.key}
                    className="flex cursor-pointer items-center justify-between rounded px-1.5 py-1 font-mono text-[11px] text-[var(--text-primary)] hover:bg-[var(--bg-elevated)]"
                  >
                    <span className="inline-flex items-center gap-2">
                      <span
                        className="h-1.5 w-1.5 rounded-full"
                        style={{ backgroundColor: item.dot }}
                      />
                      <span>{item.label}</span>
                    </span>
                    <input
                      type="checkbox"
                      checked={overlays[item.key]}
                      onChange={() =>
                        setOverlays((prev) => ({ ...prev, [item.key]: !prev[item.key] }))
                      }
                    />
                  </label>
                ))}
              </div>
            )}
          </div>
        </div>

        {/* Provider Switcher + Replay + Snapshot */}
        <div className="flex shrink-0 items-center gap-1.5 whitespace-nowrap">
          {providerStatus?.badge && (
            <span className="hidden xl:inline-block rounded border border-[color-mix(in_srgb,var(--accent-amber)_50%,transparent)] bg-[color-mix(in_srgb,var(--accent-amber)_15%,transparent)] px-1.5 py-0.5 font-mono text-[10px] font-semibold text-[var(--accent-amber)]">
              {providerStatus.badge}
            </span>
          )}
          <select
            aria-label="Market data provider"
            value={provider}
            onChange={(e) => onProviderChange(e.target.value as MarketProviderName)}
            className="h-6 max-w-[92px] rounded border border-[var(--ql-border)] bg-[var(--ql-bg)] px-1.5 font-mono text-[11px] text-[var(--ql-text)] outline-none focus:border-[var(--accent-blue)]"
          >
            {PROVIDERS.map((p) => (
              <option key={p.value} value={p.value}>
                {p.label}
              </option>
            ))}
          </select>
          <button
            type="button"
            onClick={handleToggleReplay}
            disabled={sortedBars.length === 0}
            aria-label="Toggle Market Replay"
            title="Synchronized bar-by-bar Market Replay"
            className={`inline-flex h-6 items-center gap-1 rounded border px-1.5 font-mono text-[10px] transition ${
              replayActive
                ? 'border-[var(--accent-blue)] bg-[color-mix(in_srgb,var(--accent-blue)_15%,transparent)] text-[var(--accent-blue)]'
                : 'border-[var(--border-subtle)] text-[var(--text-muted)] hover:text-[var(--text-primary)] disabled:opacity-40'
            }`}
          >
            <History className="h-3.5 w-3.5 shrink-0" />
            <span className="hidden 2xl:inline">Replay</span>
          </button>
          <button type="button" onClick={() => setSnapshotOpen(true)} title="Capture chart snapshot" aria-label="Capture chart snapshot" className="inline-flex h-6 items-center gap-1 rounded border border-[var(--border-subtle)] px-1.5 font-mono text-[10px] text-[var(--text-muted)] hover:text-[var(--text-primary)]"><Camera className="h-3.5 w-3.5 shrink-0" /><span className="hidden 2xl:inline">Snapshot</span></button>
        </div>
      </div>

      {replayActive && sortedBars.length > 0 && (
        <MarketReplayToolbar
          playing={replayPlaying}
          speed={replaySpeed}
          telemetry={replayTelemetry}
          symbol={symbol}
          hasPrevSignal={prevSignalCursor < safeReplayCursor}
          hasNextSignal={nextSignalCursor > safeReplayCursor}
          onTogglePlay={() => {
            if (safeReplayCursor >= sortedBars.length) {
              setReplayCursor(1)
            }
            setReplayPlaying((prev) => !prev)
          }}
          onStepBack={() => {
            setReplayPlaying(false)
            setReplayCursor((prev) => normalizeReplayCursor(prev - 1, sortedBars.length))
          }}
          onStepForward={() => {
            setReplayPlaying(false)
            setReplayCursor((prev) => normalizeReplayCursor(prev + 1, sortedBars.length))
          }}
          onPrevSignal={() => {
            setReplayPlaying(false)
            setReplayCursor(prevSignalCursor)
          }}
          onNextSignal={() => {
            setReplayPlaying(false)
            setReplayCursor(nextSignalCursor)
          }}
          onResetStart={() => {
            setReplayPlaying(false)
            setReplayCursor(1)
          }}
          onScrub={(nextCursor) => {
            setReplayPlaying(false)
            setReplayCursor(normalizeReplayCursor(nextCursor, sortedBars.length))
          }}
          onSpeedChange={setReplaySpeed}
          onExit={() => {
            setReplayPlaying(false)
            setReplayActive(false)
            fitDoneForDatasetRef.current = ''
          }}
        />
      )}

      {/* Chart Canvas */}
      <div className="relative min-h-[260px] flex-1 w-full">
        {loading && (
          <div className="absolute inset-0 z-10 flex flex-col justify-between bg-[var(--ql-bg)]/85 p-4 backdrop-blur-[1px]">
            <div className="flex items-center justify-between font-mono text-xs text-[var(--ql-muted)]">
              <span>Loading {symbol} ({timeframe}) OHLCV stream...</span>
              <span className="h-2 w-20 animate-pulse rounded bg-[var(--ql-border)]" />
            </div>
            <div className="flex flex-1 items-end gap-2 py-6">
              {[42, 68, 55, 76, 62, 84, 58, 72, 90, 64, 78, 86].map((h, i) => (
                <div
                  key={i}
                  style={{ height: `${h}%` }}
                  className="flex-1 animate-pulse rounded-t bg-[var(--ql-surface)]"
                />
              ))}
            </div>
          </div>
        )}
        <div ref={containerRef} className="h-full w-full" />
      </div>
      <SnapshotModal open={snapshotOpen} onClose={() => setSnapshotOpen(false)} symbol={symbol} bars={sortedBars} theme={theme} />
    </div>
  )
}
