'use client'

import Link from 'next/link'
import { useParams } from 'next/navigation'
import { useCallback, useEffect, useRef, useState } from 'react'
import { CandlestickSeries, ColorType, createChart, type UTCTimestamp } from 'lightweight-charts'
import { ArrowLeft, Download } from 'lucide-react'
import { useTheme } from '@/components/ThemeProvider'
import { getDatasetExportUrl, previewDataset } from '@/lib/api'
import type { DatasetPreviewResponse, MarketTimeframe } from '@/lib/types'

function readCss(name: string, fallback: string): string {
  if (typeof window === 'undefined') return fallback
  return getComputedStyle(document.documentElement).getPropertyValue(name).trim() || fallback
}

export default function DatasetDetailPage() {
  const params = useParams<{ datasetId: string }>()
  const datasetId = String(params?.datasetId || '')
  const { theme } = useTheme()

  const [preview, setPreview] = useState<DatasetPreviewResponse | null>(null)
  const [symbol, setSymbol] = useState('')
  const [timeframe, setTimeframe] = useState<MarketTimeframe>('1h')
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)
  const chartHostRef = useRef<HTMLDivElement | null>(null)

  const loadPreview = useCallback(async () => {
    if (!datasetId) return
    setLoading(true)
    setError(null)
    try {
      const data = await previewDataset(datasetId, {
        symbol: symbol || undefined,
        timeframe,
        limit: 200,
      })
      setPreview(data)
      if (!symbol && data.symbol) setSymbol(data.symbol)
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Unable to preview dataset.')
    } finally {
      setLoading(false)
    }
  }, [datasetId, symbol, timeframe])

  useEffect(() => {
    void loadPreview()
  }, [loadPreview])

  useEffect(() => {
    const host = chartHostRef.current
    if (!host || !preview?.bars.length) return

    const surface = readCss('--bg-surface', theme === 'dark' ? '#101318' : '#FFFFFF')
    const muted = readCss('--text-muted', theme === 'dark' ? '#8A94A6' : '#475569')
    const border = readCss('--border-subtle', theme === 'dark' ? '#1E242D' : '#DCE2EA')
    const upColor = readCss('--accent-emerald', '#10B981')
    const downColor = readCss('--accent-crimson', '#EF4444')

    const chart = createChart(host, {
      layout: { background: { type: ColorType.Solid, color: surface }, textColor: muted },
      grid: { vertLines: { color: border }, horzLines: { color: border } },
      width: host.clientWidth,
      height: 300,
      timeScale: { borderColor: border, timeVisible: true },
      rightPriceScale: { borderColor: border },
    })
    const series = chart.addSeries(CandlestickSeries, {
      upColor,
      downColor,
      borderVisible: false,
      wickUpColor: upColor,
      wickDownColor: downColor,
    })
    series.setData(
      preview.bars.map((b) => ({
        time: b.timestamp as UTCTimestamp,
        open: b.open,
        high: b.high,
        low: b.low,
        close: b.close,
      })),
    )
    chart.timeScale().fitContent()

    const observer = new ResizeObserver(() => {
      if (host) chart.applyOptions({ width: host.clientWidth })
    })
    observer.observe(host)
    return () => {
      observer.disconnect()
      chart.remove()
    }
  }, [preview, theme])

  const ds = preview?.dataset
  const activeSym = preview?.symbol || symbol || 'BTCUSDT'

  return (
    <div className="mx-auto max-w-[1440px] space-y-6 px-4 py-10 sm:px-8">
      <Link
        href="/data"
        className="inline-flex items-center gap-1.5 text-xs text-[var(--text-muted)] hover:text-[var(--accent-blue)]"
      >
        <ArrowLeft className="h-3.5 w-3.5" />
        Back to Data Marketplace
      </Link>

      {error && (
        <div className="rounded-lg border border-[var(--accent-amber)] bg-[var(--bg-surface)] px-4 py-3 text-xs text-[var(--accent-amber)]">
          {error}
        </div>
      )}

      {ds && (
        <header className="flex flex-wrap items-end justify-between gap-4 rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-5">
          <div>
            <span className="font-mono text-[10px] uppercase tracking-wider text-[var(--accent-emerald)]">
              {ds.asset_class} • {ds.byok_badge}
            </span>
            <h1 className="mt-1 text-2xl font-bold">{ds.name}</h1>
            <p className="mt-1 text-xs text-[var(--text-muted)]">{ds.description}</p>
          </div>

          <div className="flex flex-wrap items-center gap-2 text-xs">
            <select
              aria-label="Select symbol"
              value={activeSym}
              onChange={(e) => setSymbol(e.target.value)}
              className="rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-2.5 py-1.5 font-mono"
            >
              {ds.symbols.map((sym) => (
                <option key={sym} value={sym}>
                  {sym}
                </option>
              ))}
            </select>
            <select
              aria-label="Select timeframe"
              value={timeframe}
              onChange={(e) => setTimeframe(e.target.value as MarketTimeframe)}
              className="rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-2.5 py-1.5 font-mono"
            >
              {(['1m', '5m', '15m', '1h', '1d'] as const).map((tf) => (
                <option key={tf} value={tf}>
                  {tf}
                </option>
              ))}
            </select>
            <a
              href={getDatasetExportUrl(datasetId, 'csv', activeSym, timeframe)}
              className="inline-flex items-center gap-1 rounded bg-[var(--accent-blue)] px-3 py-1.5 font-semibold text-white"
            >
              <Download className="h-3.5 w-3.5" />
              CSV
            </a>
            <a
              href={getDatasetExportUrl(datasetId, 'json', activeSym, timeframe)}
              className="inline-flex items-center gap-1 rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-3 py-1.5 font-medium"
            >
              <Download className="h-3.5 w-3.5" />
              JSON
            </a>
          </div>
        </header>
      )}

      <div className="grid gap-5 lg:grid-cols-12">
        <section className="rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-4 lg:col-span-8">
          <div className="mb-3 flex items-center justify-between text-xs">
            <h2 className="font-semibold">OHLCV Preview ({activeSym})</h2>
            {preview && (
              <span className="font-mono text-[11px] tabular-nums text-[var(--text-muted)]">
                {preview.bar_count} bars {preview.fallback ? '(Deterministic Fallback)' : '(Live Feed)'}
              </span>
            )}
          </div>
          {loading ? (
            <div className="grid h-[300px] place-items-center text-xs text-[var(--text-muted)]">
              Loading market bars…
            </div>
          ) : (
            <div ref={chartHostRef} className="w-full" />
          )}
        </section>

        {ds && (
          <section className="rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-4 lg:col-span-4">
            <h2 className="text-sm font-semibold">Dataset Schema</h2>
            <table className="mt-3 w-full border-collapse text-left font-mono text-xs">
              <thead className="border-b border-[var(--border-subtle)] text-[var(--text-muted)]">
                <tr>
                  <th className="py-1.5">Field</th>
                  <th className="py-1.5">Type</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-[var(--border-subtle)]">
                {ds.schema_fields.map((col) => (
                  <tr key={col.name}>
                    <td className="py-2 font-semibold text-[var(--accent-blue)]">{col.name}</td>
                    <td className="py-2 text-[var(--text-muted)]">{col.type}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </section>
        )}
      </div>

      {preview && preview.bars.length > 0 && (
        <section className="overflow-x-auto rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-surface)]">
          <table className="w-full border-collapse text-left font-mono text-xs tabular-nums">
            <thead className="border-b border-[var(--border-subtle)] bg-[var(--bg-elevated)] text-[10px] uppercase text-[var(--text-muted)]">
              <tr>
                <th className="px-3 py-2.5">UTC Timestamp</th>
                <th className="px-3 py-2.5 text-right">Open</th>
                <th className="px-3 py-2.5 text-right">High</th>
                <th className="px-3 py-2.5 text-right">Low</th>
                <th className="px-3 py-2.5 text-right">Close</th>
                <th className="px-3 py-2.5 text-right">Volume</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-[var(--border-subtle)]">
              {preview.bars.slice(-15).reverse().map((bar) => (
                <tr key={bar.timestamp} className="hover:bg-[var(--bg-elevated)]">
                  <td className="px-3 py-2 text-[var(--text-muted)]">
                    {new Date(bar.timestamp * 1000).toISOString().replace('T', ' ').slice(0, 16)}
                  </td>
                  <td className="px-3 py-2 text-right">{bar.open}</td>
                  <td className="px-3 py-2 text-right">{bar.high}</td>
                  <td className="px-3 py-2 text-right">{bar.low}</td>
                  <td className="px-3 py-2 text-right font-semibold">{bar.close}</td>
                  <td className="px-3 py-2 text-right text-[var(--text-muted)]">{bar.volume}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </section>
      )}
    </div>
  )
}
