'use client'

import Link from 'next/link'
import { useParams, useSearchParams } from 'next/navigation'
import { Suspense, useCallback, useEffect, useRef, useState } from 'react'
import { CandlestickSeries, ColorType, createChart, type UTCTimestamp } from 'lightweight-charts'
import {
  Activity,
  ArrowLeft,
  Check,
  Code2,
  Copy,
  Download,
  ShieldCheck,
} from 'lucide-react'
import { useTheme } from '@/components/ThemeProvider'
import { getDatasetExportUrl, previewDataset } from '@/lib/api'
import type { DatasetPreviewResponse, MarketTimeframe } from '@/lib/types'

function readCss(name: string, fallback: string): string {
  if (typeof window === 'undefined') return fallback
  return getComputedStyle(document.documentElement).getPropertyValue(name).trim() || fallback
}

function badgeTone(badge: string): string {
  if (badge === 'INSTITUTIONAL A+') {
    return 'bg-[color-mix(in_srgb,var(--accent-emerald)_15%,transparent)] text-[var(--accent-emerald)]'
  }
  if (badge === 'VERIFIED') {
    return 'bg-[color-mix(in_srgb,var(--accent-blue)_15%,transparent)] text-[var(--accent-blue)]'
  }
  if (badge === 'STALE') {
    return 'bg-[color-mix(in_srgb,var(--accent-crimson)_15%,transparent)] text-[var(--accent-crimson)]'
  }
  return 'bg-[color-mix(in_srgb,var(--accent-amber)_15%,transparent)] text-[var(--accent-amber)]'
}

function DatasetDetailInner() {
  const params = useParams<{ datasetId: string }>()
  const searchParams = useSearchParams()
  const datasetId = String(params?.datasetId || '')
  const initialSym = searchParams.get('symbol') || ''
  const { theme } = useTheme()

  const [preview, setPreview] = useState<DatasetPreviewResponse | null>(null)
  const [symbol, setSymbol] = useState(initialSym)
  const [timeframe, setTimeframe] = useState<MarketTimeframe>('1h')
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)
  const [copiedSnippet, setCopiedSnippet] = useState(false)
  const chartHostRef = useRef<HTMLDivElement | null>(null)

  const loadPreview = useCallback(async () => {
    if (!datasetId) return
    setLoading(true)
    setError(null)
    try {
      const data = await previewDataset(datasetId, {
        symbol: symbol || undefined,
        timeframe,
        limit: 300,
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
  const quality = preview?.quality
  const optionsChain = preview?.options_chain
  const futuresMetrics = preview?.futures_metrics
  const fundamentals = preview?.fundamentals
  const sentiment = preview?.sentiment

  function handleCopyPythonSnippet() {
    const snippet = [
      'import pandas as pd',
      'from quantloom_data import ql_data  # QuantLoom Notebook Helper',
      '',
      `df = ql_data.load("${datasetId}", symbol="${activeSym}", timeframe="${timeframe}")`,
      '# Or load direct Apache Parquet stream:',
      `# df = pd.read_parquet("http://127.0.0.1:8000${getDatasetExportUrl(datasetId, 'parquet', activeSym, timeframe)}")`,
      'print(df.tail())',
    ].join('\n')
    void navigator.clipboard.writeText(snippet)
    setCopiedSnippet(true)
    window.setTimeout(() => setCopiedSnippet(false), 2000)
  }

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
              href={getDatasetExportUrl(datasetId, 'parquet', activeSym, timeframe)}
              className="inline-flex items-center gap-1 rounded bg-[var(--accent-blue)] px-3 py-1.5 font-semibold text-white hover:opacity-90"
            >
              <Download className="h-3.5 w-3.5" />
              Parquet
            </a>
            <a
              href={getDatasetExportUrl(datasetId, 'csv', activeSym, timeframe)}
              className="inline-flex items-center gap-1 rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-3 py-1.5 font-medium"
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
            <button
              type="button"
              onClick={handleCopyPythonSnippet}
              className="inline-flex items-center gap-1.5 rounded border border-[var(--accent-blue)] bg-[color-mix(in_srgb,var(--accent-blue)_12%,transparent)] px-3 py-1.5 font-mono text-xs font-medium text-[var(--accent-blue)] hover:opacity-90"
            >
              {copiedSnippet ? <Check className="h-3.5 w-3.5" /> : <Copy className="h-3.5 w-3.5" />}
              {copiedSnippet ? 'Copied ql_data!' : 'Copy ql_data Snippet'}
            </button>
          </div>
        </header>
      )}

      {quality && (
        <section className="rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-4">
          <div className="flex flex-wrap items-center justify-between gap-2 border-b border-[var(--border-subtle)] pb-3">
            <h2 className="flex items-center gap-2 text-sm font-semibold">
              <ShieldCheck className="h-4 w-4 text-[var(--accent-emerald)]" />
              Data Quality &amp; Availability Audit
            </h2>
            <span
              className={`inline-flex items-center gap-1 rounded px-2.5 py-0.5 font-mono text-xs font-semibold ${badgeTone(
                quality.quality_badge,
              )}`}
            >
              <Activity className="h-3.5 w-3.5" />
              {quality.quality_badge}
            </span>
          </div>
          <div className="mt-3 grid gap-3 sm:grid-cols-2 lg:grid-cols-5">
            <div className="rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-canvas)] p-3 font-mono tabular-nums">
              <p className="text-[10px] uppercase text-[var(--text-muted)]">Coverage</p>
              <p className="mt-1 text-lg font-bold text-[var(--accent-emerald)]">
                {quality.coverage_pct.toFixed(2)}%
              </p>
            </div>
            <div className="rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-canvas)] p-3 font-mono tabular-nums">
              <p className="text-[10px] uppercase text-[var(--text-muted)]">Missing Bars</p>
              <p className="mt-1 text-lg font-bold">{quality.missing_bars_count}</p>
            </div>
            <div className="rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-canvas)] p-3 font-mono tabular-nums">
              <p className="text-[10px] uppercase text-[var(--text-muted)]">Zero-Vol Bars</p>
              <p className="mt-1 text-lg font-bold">{quality.zero_volume_bars}</p>
            </div>
            <div className="rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-canvas)] p-3 font-mono tabular-nums">
              <p className="text-[10px] uppercase text-[var(--text-muted)]">&gt;15σ Outliers</p>
              <p className="mt-1 text-lg font-bold">{quality.outlier_spikes_count}</p>
            </div>
            <div className="rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-canvas)] p-3 font-mono tabular-nums">
              <p className="text-[10px] uppercase text-[var(--text-muted)]">Staleness</p>
              <p className="mt-1 text-lg font-bold">{quality.staleness_seconds}s</p>
            </div>
          </div>
        </section>
      )}

      <div className="grid gap-5 lg:grid-cols-12">
        <section className="rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-4 lg:col-span-8">
          <div className="mb-3 flex items-center justify-between text-xs">
            <h2 className="font-semibold">OHLCV Preview ({activeSym})</h2>
            {preview && (
              <span className="font-mono text-[11px] tabular-nums text-[var(--text-muted)]">
                {preview.bar_count} bars{' '}
                {preview.fallback ? '(Deterministic Fallback)' : '(Live Feed)'}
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
          <section className="space-y-4 rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-4 lg:col-span-4">
            <h2 className="text-sm font-semibold">Dataset Schema</h2>
            <table className="w-full border-collapse text-left font-mono text-xs">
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

            <div className="rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-canvas)] p-3 font-mono text-[11px]">
              <p className="mb-1.5 flex items-center gap-1.5 text-[10px] uppercase text-[var(--text-muted)]">
                <Code2 className="h-3.5 w-3.5 text-[var(--accent-blue)]" />
                Research Python Loader
              </p>
              <code className="block whitespace-pre-wrap text-[11px]">
                {`df = ql_data.load("${datasetId}", symbol="${activeSym}", timeframe="${timeframe}")`}
              </code>
            </div>
          </section>
        )}
      </div>

      {optionsChain && (
        <section className="rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-4">
          <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
            <div>
              <h2 className="text-sm font-semibold">
                NFO Options Chain &amp; Black-Scholes Greeks ({activeSym})
              </h2>
              <p className="text-xs text-[var(--text-muted)]">
                Expiry {optionsChain.expiry} • Spot {optionsChain.spot.toFixed(2)}
              </p>
            </div>
            <div className="flex gap-3 font-mono text-xs tabular-nums">
              <span className="rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-2.5 py-1">
                PCR (OI): <strong>{optionsChain.pcr_oi.toFixed(3)}</strong>
              </span>
              {optionsChain.pcr_volume != null && (
                <span className="rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-2.5 py-1">
                  PCR (Vol): <strong>{optionsChain.pcr_volume.toFixed(3)}</strong>
                </span>
              )}
            </div>
          </div>
          <div className="overflow-x-auto">
            <table className="w-full border-collapse text-right font-mono text-xs tabular-nums">
              <thead className="border-b border-[var(--border-subtle)] bg-[var(--bg-elevated)] text-[10px] uppercase text-[var(--text-muted)]">
                <tr>
                  <th className="px-2 py-2">Call OI</th>
                  <th className="px-2 py-2">Call IV%</th>
                  <th className="px-2 py-2">Call Δ</th>
                  <th className="px-2 py-2">Call LTP</th>
                  <th className="px-2 py-2 text-center text-[var(--accent-blue)]">Strike</th>
                  <th className="px-2 py-2">Put LTP</th>
                  <th className="px-2 py-2">Put Δ</th>
                  <th className="px-2 py-2">Put IV%</th>
                  <th className="px-2 py-2">Put OI</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-[var(--border-subtle)]">
                {optionsChain.rows.map((r) => (
                  <tr key={r.strike} className="hover:bg-[var(--bg-elevated)]">
                    <td className="px-2 py-1.5">{r.call_oi.toLocaleString()}</td>
                    <td className="px-2 py-1.5 text-[var(--text-muted)]">{r.call_iv}</td>
                    <td className="px-2 py-1.5">{r.call_delta.toFixed(3)}</td>
                    <td className="px-2 py-1.5 font-semibold text-[var(--accent-emerald)]">
                      {r.call_ltp.toFixed(2)}
                    </td>
                    <td className="bg-[var(--bg-canvas)] px-3 py-1.5 text-center font-bold">
                      {r.strike}
                    </td>
                    <td className="px-2 py-1.5 font-semibold text-[var(--accent-crimson)]">
                      {r.put_ltp.toFixed(2)}
                    </td>
                    <td className="px-2 py-1.5">{r.put_delta.toFixed(3)}</td>
                    <td className="px-2 py-1.5 text-[var(--text-muted)]">{r.put_iv}</td>
                    <td className="px-2 py-1.5">{r.put_oi.toLocaleString()}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </section>
      )}

      {futuresMetrics && (
        <section className="rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-4">
          <h2 className="text-sm font-semibold">Futures Funding Rate &amp; Open Interest</h2>
          <div className="mt-3 grid gap-3 sm:grid-cols-3 font-mono tabular-nums">
            <div className="rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-canvas)] p-3">
              <p className="text-[10px] uppercase text-[var(--text-muted)]">8h Funding Rate</p>
              <p className="mt-1 text-lg font-bold text-[var(--accent-emerald)]">
                {futuresMetrics.funding_rate_pct.toFixed(4)}%
              </p>
            </div>
            <div className="rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-canvas)] p-3">
              <p className="text-[10px] uppercase text-[var(--text-muted)]">Open Interest</p>
              <p className="mt-1 text-lg font-bold">
                ${(futuresMetrics.open_interest / 1e6).toFixed(2)}M
              </p>
            </div>
            <div className="rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-canvas)] p-3">
              <p className="text-[10px] uppercase text-[var(--text-muted)]">Annualized Basis</p>
              <p className="mt-1 text-lg font-bold">{futuresMetrics.basis_bps} bps</p>
            </div>
          </div>
        </section>
      )}

      {fundamentals && (
        <section className="rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-4">
          <h2 className="text-sm font-semibold">Fundamentals &amp; Earnings ({activeSym})</h2>
          <dl className="mt-3 grid gap-3 sm:grid-cols-3 lg:grid-cols-6 font-mono text-xs tabular-nums">
            {Object.entries(fundamentals).map(([k, v]) => (
              <div
                key={k}
                className="rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-canvas)] p-3"
              >
                <dt className="text-[10px] uppercase text-[var(--text-muted)]">
                  {k.replaceAll('_', ' ')}
                </dt>
                <dd className="mt-1 font-semibold">{String(v)}</dd>
              </div>
            ))}
          </dl>
        </section>
      )}

      {sentiment && (
        <section className="rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-4">
          <div className="flex items-center justify-between">
            <h2 className="text-sm font-semibold">Alternative News Sentiment &amp; Macro Regime</h2>
            <span className="rounded bg-[color-mix(in_srgb,var(--accent-blue)_15%,transparent)] px-2.5 py-0.5 font-mono text-xs font-semibold text-[var(--accent-blue)]">
              {sentiment.regime} ({sentiment.score.toFixed(2)})
            </span>
          </div>
          <ul className="mt-3 space-y-2 text-xs">
            {sentiment.headlines.map((h) => (
              <li
                key={h.title}
                className="flex items-center justify-between rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-3 py-2"
              >
                <span>{h.title}</span>
                <span className="font-mono text-[11px] tabular-nums text-[var(--accent-emerald)]">
                  {h.sentiment} ({h.score})
                </span>
              </li>
            ))}
          </ul>
        </section>
      )}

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

export default function DatasetDetailPage() {
  return (
    <Suspense
      fallback={
        <div className="mx-auto max-w-[1440px] px-4 py-10 text-sm text-[var(--text-muted)] sm:px-8">
          Loading dataset inspector…
        </div>
      }
    >
      <DatasetDetailInner />
    </Suspense>
  )
}
