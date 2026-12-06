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
import { Camera } from 'lucide-react'
import type {
  ExecutionMarker,
  LiveTick,
  MarketProviderName,
  MarketTimeframe,
  OHLCVBar,
  ProviderStatus,
} from '@/lib/types'
import { useTheme } from '../ThemeProvider'
import { computeEMA, computeSMA, computeVWAP } from './indicators'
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

function themeColor(token: string): string {
  return getComputedStyle(document.documentElement).getPropertyValue(token).trim()
}

function colorWithAlpha(token: string, alpha: number): string {
  const color = themeColor(token)
  const match = color.match(/^#([\da-f]{3}|[\da-f]{6})$/i)
  if (!match) return color
  const digits = match[1].length === 3 ? [...match[1]].map((part) => part + part).join('') : match[1]
  const channels = [0, 2, 4].map((offset) => parseInt(digits.slice(offset, offset + 2), 16))
  return `rgba(${channels.join(', ')}, ${alpha})`
}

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
}: QuantLoomChartProps) {
  const { theme } = useTheme()
  const displayTimeframe: ChartTimeframe = chartTimeframe ?? timeframe
  const containerRef = useRef<HTMLDivElement | null>(null)
  const candleSeriesRef = useRef<ISeriesApi<'Candlestick', Time> | null>(null)
  const volumeSeriesRef = useRef<ISeriesApi<'Histogram', Time> | null>(null)
  const markersPluginRef = useRef<ISeriesMarkersPluginApi<Time> | null>(null)
  const priceLinesRef = useRef<IPriceLine[]>([])
  const lastBarRef = useRef<OHLCVBar | null>(null)

  const [overlays, setOverlays] = useState({
    sma: true,
    ema: true,
    vwap: false,
    volume: true,
  })
  const [snapshotOpen, setSnapshotOpen] = useState(false)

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

  useEffect(() => {
    const container = containerRef.current
    if (!container || sortedBars.length === 0) return undefined

    const bg = themeColor('--bg-canvas')
    const grid = themeColor('--border-subtle')
    const textColor = themeColor('--text-muted')
    const borderColor = themeColor('--border-subtle')
    const blue = themeColor('--accent-blue')
    const elevated = themeColor('--bg-elevated')
    const emerald = themeColor('--accent-emerald')
    const crimson = themeColor('--accent-crimson')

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
    candleSeries.setData(
      sortedBars.map((bar) => ({
        time: bar.timestamp as Time,
        open: bar.open,
        high: bar.high,
        low: bar.low,
        close: bar.close,
      })),
    )
    candleSeriesRef.current = candleSeries
    lastBarRef.current = sortedBars.at(-1) ?? null

    if (overlays.sma) {
      const smaData = computeSMA(sortedBars, 20)
      if (smaData.length > 0) {
        chart
          .addSeries(
            LineSeries,
            {
              color: themeColor('--accent-amber'),
              lineWidth: 2,
              priceLineVisible: false,
            },
            0,
          )
          .setData(smaData.map((pt) => ({ time: pt.time as Time, value: pt.value })))
      }
    }

    if (overlays.ema) {
      const emaData = computeEMA(sortedBars, 21)
      if (emaData.length > 0) {
        chart
          .addSeries(
            LineSeries,
            {
              color: blue,
              lineWidth: 2,
              priceLineVisible: false,
            },
            0,
          )
          .setData(emaData.map((pt) => ({ time: pt.time as Time, value: pt.value })))
      }
    }

    if (overlays.vwap) {
      const vwapData = computeVWAP(sortedBars)
      if (vwapData.length > 0) {
        chart
          .addSeries(
            LineSeries,
            {
              color: themeColor('--accent-cyan'),
              lineWidth: 2,
              lineStyle: 2,
              priceLineVisible: false,
            },
            0,
          )
          .setData(vwapData.map((pt) => ({ time: pt.time as Time, value: pt.value })))
      }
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
      volumeSeries.setData(
        sortedBars.map((bar) => ({
          time: bar.timestamp as Time,
          value: bar.volume,
          color:
            bar.close >= bar.open
              ? colorWithAlpha('--accent-emerald', 0.48)
              : colorWithAlpha('--accent-crimson', 0.48),
        })),
      )
      volumeSeriesRef.current = volumeSeries
      volumePane.setHeight?.(85)
    } else {
      volumeSeriesRef.current = null
    }

    const plugin = createSeriesMarkers(candleSeries, [])
    markersPluginRef.current = plugin

    chart.timeScale().fitContent()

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
      candleSeriesRef.current = null
      volumeSeriesRef.current = null
      markersPluginRef.current = null
      chart.remove()
    }
  }, [sortedBars, timeframe, displayTimeframe, theme, overlays])

  useEffect(() => {
    const series = candleSeriesRef.current
    if (!series) return
    priceLinesRef.current.forEach((line) => series.removePriceLine(line))
    priceLinesRef.current = priceLines.filter((line) => Number.isFinite(line.price) && line.price > 0).map((line) => series.createPriceLine({
      price: line.price,
      title: line.label,
      color: themeColor(line.colorToken),
      lineWidth: 1,
      lineStyle: 2,
      axisLabelVisible: true,
      axisLabelColor: themeColor(line.colorToken),
    }))
    return () => {
      priceLinesRef.current.forEach((line) => series.removePriceLine(line))
      priceLinesRef.current = []
    }
  }, [priceLines, sortedBars, theme])

  // Apply Buy/Sell execution markers via v5 markers plugin
  useEffect(() => {
    const plugin = markersPluginRef.current
    if (!plugin) return
    const formatted: SeriesMarker<Time>[] = [...markers]
      .sort((a, b) => a.time - b.time)
      .map((m) => ({
        time: m.time as Time,
        position: m.side === 'buy' ? 'belowBar' : 'aboveBar',
        color: themeColor(m.side === 'buy' ? '--accent-emerald' : '--accent-crimson'),
        shape: m.side === 'buy' ? 'arrowUp' : 'arrowDown',
        text: m.text ?? m.side.toUpperCase(),
      }))
    plugin.setMarkers(formatted)
  }, [markers, sortedBars])

  // Real-time tick updates via series.update()
  useEffect(() => {
    if (!latestTick || !candleSeriesRef.current || !lastBarRef.current) return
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
            ? colorWithAlpha('--accent-emerald', 0.48)
            : colorWithAlpha('--accent-crimson', 0.48),
      })
    }
  }, [latestTick, timeframe, displayTimeframe])

  const displayPrice = latestTick?.price ?? sortedBars.at(-1)?.close
  const decimals = displayPrice !== undefined && displayPrice < 10 ? 4 : 2

  return (
    <div data-chart-theme={theme} className="flex h-full flex-col bg-[var(--ql-bg)]">
      {/* Chart Toolbar */}
      <div className="flex flex-wrap items-center justify-between gap-2 border-b border-[var(--ql-border)] bg-[var(--ql-surface)] px-3 py-1.5 text-xs">
        <div className="flex flex-wrap items-center gap-2.5">
          <span className="font-display font-semibold text-[var(--ql-text)]">{symbol}</span>
          <span className="font-mono font-semibold text-[var(--accent-cyan)]">
            {displayPrice !== undefined ? displayPrice.toFixed(decimals) : '--'}
          </span>

          {/* Timeframe Toggles */}
          <div
            role="group"
            aria-label="Chart timeframe"
            className="inline-flex items-center rounded border border-[var(--ql-border)] bg-[var(--ql-bg)] p-0.5 font-mono text-[11px]"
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
                    ? 'bg-[var(--accent-blue)] text-[var(--text-on-accent)]'
                    : 'text-[var(--ql-muted)] hover:text-[var(--ql-text)] disabled:cursor-not-allowed disabled:opacity-40'
                }`}
              >
                {tf === '1h' ? '1H' : tf === '4h' ? '4H' : tf === '1d' ? '1D' : tf}
              </button>
            ))}
          </div>

          {/* Indicator Overlay Toggles */}
          <div className="hidden sm:flex items-center gap-1 font-mono text-[11px]">
            {(
              [
                { key: 'sma', label: 'SMA', dot: 'var(--accent-amber)' },
                { key: 'ema', label: 'EMA', dot: 'var(--accent-blue)' },
                { key: 'vwap', label: 'VWAP', dot: 'var(--accent-cyan)' },
                { key: 'volume', label: 'VOL', dot: 'var(--accent-emerald)' },
              ] as const
            ).map((item) => {
              const active = overlays[item.key]
              return (
                <button
                  key={item.key}
                  type="button"
                  onClick={() =>
                    setOverlays((prev) => ({ ...prev, [item.key]: !prev[item.key] }))
                  }
                  className={`inline-flex items-center gap-1 rounded border px-1.5 py-0.5 transition ${
                    active
                      ? 'border-[var(--ql-border)] bg-[var(--ql-bg)] text-[var(--ql-text)]'
                      : 'border-transparent text-[var(--ql-muted)] opacity-60 hover:opacity-100'
                  }`}
                >
                  <span
                    className="h-1.5 w-1.5 rounded-full"
                    style={{ backgroundColor: item.dot }}
                  />
                  <span>{item.label}</span>
                </button>
              )
            })}
          </div>
        </div>

        {/* Provider Switcher + Badge */}
        <div className="flex items-center gap-2">
          {providerStatus?.badge && (
            <span className="rounded border border-[color-mix(in_srgb,var(--accent-amber)_50%,transparent)] bg-[color-mix(in_srgb,var(--accent-amber)_15%,transparent)] px-2 py-0.5 font-mono text-[10px] font-semibold text-[var(--accent-amber)]">
              {providerStatus.badge}
            </span>
          )}
          <select
            aria-label="Market data provider"
            value={provider}
            onChange={(e) => onProviderChange(e.target.value as MarketProviderName)}
            className="rounded border border-[var(--ql-border)] bg-[var(--ql-bg)] px-2 py-0.5 font-mono text-[11px] text-[var(--ql-text)] outline-none focus:border-[var(--accent-blue)]"
          >
            {PROVIDERS.map((p) => (
              <option key={p.value} value={p.value}>
                {p.label}
              </option>
            ))}
          </select>
          <button type="button" onClick={() => setSnapshotOpen(true)} title="Capture chart snapshot" aria-label="Capture chart snapshot" className="inline-flex items-center gap-1 rounded border border-[var(--border-subtle)] px-2 py-1 font-mono text-[10px] text-[var(--text-muted)] hover:text-[var(--text-primary)]"><Camera className="h-3.5 w-3.5" /><span className="hidden sm:inline">Snapshot</span></button>
        </div>
      </div>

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
