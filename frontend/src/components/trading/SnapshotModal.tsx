'use client'

import { useMemo, useRef, useState } from 'react'
import { Download, Link2, MonitorDown, Share2, X } from 'lucide-react'
import { publishPublicStrategy } from '@/lib/api'
import type { BacktestRunResponse, OHLCVBar } from '@/lib/types'

type SnapshotFormat = 'PNG' | 'SVG' | 'PDF'
type SnapshotTheme = 'Dark' | 'Light' | 'Print'
type OverlayKey = 'indicators' | 'drawings' | 'legend' | 'watermark' | 'orders' | 'account'

function xmlSafe(value: string): string {
  return value.replace(/[&<>"']/g, (char) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&apos;' })[char] ?? char)
}

export function SnapshotModal({
  open,
  onClose,
  symbol,
  bars,
  theme,
  strategyCode,
  backtestResult,
}: {
  open: boolean
  onClose: () => void
  symbol: string
  bars: OHLCVBar[]
  theme: 'dark' | 'light'
  strategyCode?: string
  backtestResult?: BacktestRunResponse | null
}) {
  const svgRef = useRef<SVGSVGElement | null>(null)
  const [note, setNote] = useState('')
  const [accountName, setAccountName] = useState('')
  const [format, setFormat] = useState<SnapshotFormat>('PNG')
  const [snapshotTheme, setSnapshotTheme] = useState<SnapshotTheme>(theme === 'dark' ? 'Dark' : 'Light')
  const [scale, setScale] = useState<'1x' | '2x' | '4x'>('2x')
  const [range, setRange] = useState('Visible')
  const [status, setStatus] = useState('')
  const [overlays, setOverlays] = useState<Record<OverlayKey, boolean>>({ indicators: true, drawings: false, legend: true, watermark: true, orders: true, account: false })
  const visibleBars = useMemo(() => {
    const rangeCount: Record<string, number> = { '1D': 24, '1W': 168, '1M': 720, All: bars.length }
    return bars.slice(-Math.min(bars.length, rangeCount[range] ?? bars.length))
  }, [bars, range])
  const minPrice = visibleBars.length ? Math.min(...visibleBars.map((bar) => bar.low)) : 0
  const maxPrice = Math.max(...visibleBars.map((bar) => bar.high), 1)
  const chart = useMemo(() => {
    const width = 720
    const height = 300
    const padding = { left: 48, right: 16, top: 24, bottom: 28 }
    const innerWidth = width - padding.left - padding.right
    const innerHeight = height - padding.top - padding.bottom
    const spread = Math.max(maxPrice - minPrice, 0.00000001)
    const y = (price: number) => padding.top + (maxPrice - price) / spread * innerHeight
    const candleWidth = Math.max(1, Math.min(7, innerWidth / Math.max(visibleBars.length, 1) * 0.58))
    const candles = visibleBars.map((bar, index) => {
      const x = padding.left + (index + 0.5) * innerWidth / Math.max(visibleBars.length, 1)
      const rise = bar.close >= bar.open
      const color = rise ? 'var(--accent-emerald)' : 'var(--accent-crimson)'
      return <g key={`${bar.timestamp}-${index}`} stroke={color} fill={color}><line x1={x} x2={x} y1={y(bar.high)} y2={y(bar.low)} strokeWidth="1" /><rect x={x - candleWidth / 2} y={Math.min(y(bar.open), y(bar.close))} width={candleWidth} height={Math.max(1, Math.abs(y(bar.open) - y(bar.close)))} opacity="0.9" /></g>
    })
    const averages = visibleBars.map((_, index) => {
      const slice = visibleBars.slice(Math.max(0, index - 19), index + 1)
      return `${padding.left + (index + 0.5) * innerWidth / Math.max(visibleBars.length, 1)},${y(slice.reduce((sum, item) => sum + item.close, 0) / slice.length)}`
    }).join(' ')
    return { width, height, candles, averages, padding, y }
  }, [maxPrice, minPrice, visibleBars])

  if (!open) return null

  const svgDocument = () => {
    const node = svgRef.current
    if (!node) return ''
    const get = (name: string) => getComputedStyle(document.documentElement).getPropertyValue(name).trim()
    const colors = ['--bg-surface', '--text-primary', '--text-muted', '--border-subtle', '--accent-emerald', '--accent-crimson', '--accent-blue', '--accent-amber']
      .map((name) => `${name}:${snapshotTheme === 'Print' ? get(name === '--bg-surface' ? '--print-bg' : name === '--text-primary' ? '--print-text' : name === '--text-muted' ? '--print-muted' : name) : get(name)}`)
      .join(';')
    const cloned = node.cloneNode(true) as SVGSVGElement
    const defs = document.createElementNS('http://www.w3.org/2000/svg', 'style')
    defs.textContent = `:root{${colors}}`
    cloned.prepend(defs)
    cloned.setAttribute('xmlns', 'http://www.w3.org/2000/svg')
    return new XMLSerializer().serializeToString(cloned)
  }

  const svgBlob = () => new Blob([svgDocument()], { type: 'image/svg+xml;charset=utf-8' })
  const pngBlob = async () => {
    const url = URL.createObjectURL(svgBlob())
    try {
      const image = new Image()
      image.src = url
      await image.decode()
      const multiplier = Number(scale.replace('x', ''))
      const canvas = document.createElement('canvas')
      canvas.width = chart.width * multiplier
      canvas.height = (chart.height + 44) * multiplier
      const context = canvas.getContext('2d')
      if (!context) throw new Error('Canvas export is unavailable.')
      context.fillStyle = getComputedStyle(document.documentElement).getPropertyValue(snapshotTheme === 'Print' ? '--print-bg' : '--bg-surface').trim()
      context.fillRect(0, 0, canvas.width, canvas.height)
      context.drawImage(image, 0, 0, canvas.width, chart.height * multiplier)
      context.scale(multiplier, multiplier)
      context.fillStyle = getComputedStyle(document.documentElement).getPropertyValue('--text-muted').trim()
      context.font = '12px sans-serif'
      context.fillText(note, 48, chart.height + 24)
      return await new Promise<Blob>((resolve, reject) => canvas.toBlob((blob) => blob ? resolve(blob) : reject(new Error('PNG encoding failed.')), 'image/png'))
    } finally {
      URL.revokeObjectURL(url)
    }
  }
  const save = async () => {
    try {
      if (format === 'PDF') {
        const popup = window.open('', '_blank')
        if (!popup) throw new Error('Allow pop-ups to print a PDF snapshot.')
        popup.document.write(`<html><head><title>${xmlSafe(symbol)} snapshot</title></head><body>${svgDocument()}<p>${xmlSafe(note)}</p></body></html>`)
        popup.document.close()
        popup.focus()
        popup.print()
        setStatus('Print dialog opened. Choose Save as PDF.')
      } else {
        const blob = format === 'SVG' ? svgBlob() : await pngBlob()
        const url = URL.createObjectURL(blob)
        const anchor = document.createElement('a')
        anchor.href = url
        anchor.download = `quantloom-${symbol.toLowerCase()}-snapshot.${format.toLowerCase()}`
        anchor.click()
        URL.revokeObjectURL(url)
        setStatus(`${format} snapshot downloaded.`)
      }
    } catch (error) {
      setStatus(error instanceof Error ? error.message : 'Snapshot export failed.')
    }
  }
  const copyImage = async () => {
    try {
      if (!navigator.clipboard?.write || typeof ClipboardItem === 'undefined') throw new Error('Image clipboard is not supported in this browser.')
      await navigator.clipboard.write([new ClipboardItem({ 'image/png': await pngBlob() })])
      setStatus('Image copied to clipboard.')
    } catch (error) {
      setStatus(error instanceof Error ? error.message : 'Image copy failed.')
    }
  }
  const copyLink = async () => {
    const url = new URL('/lab', window.location.origin)
    url.searchParams.set('symbol', symbol)
    url.searchParams.set('range', range)
    await navigator.clipboard.writeText(url.toString())
    setStatus('Lab link copied.')
  }
  const publishIdea = async () => {
    if (strategyCode && strategyCode.trim().length >= 10) {
      try {
        const spark = backtestResult?.equity_curve?.map((pt) => pt.value) ?? []
        const metrics: Record<string, string | number> = backtestResult
          ? {
              sharpe_ratio: backtestResult.metrics.sharpe_ratio,
              cagr_pct: backtestResult.metrics.cagr_pct,
              max_drawdown_pct: backtestResult.metrics.max_drawdown_pct,
              total_return_pct: backtestResult.metrics.total_return_pct,
            }
          : {}
        const created = await publishPublicStrategy({
          title: `${symbol} Snapshot Strategy`,
          summary: note.trim() || `Sanitized snapshot shared for ${symbol}.`,
          symbol,
          timeframe: backtestResult?.timeframe ?? '1h',
          code: strategyCode,
          backtest_run_id: backtestResult?.run_id ?? null,
          metrics,
          sparkline: spark,
        })
        setStatus(`Published to Strategy Explorer (/strategies/${created.id}).`)
        return
      } catch (err) {
        setStatus(
          err instanceof Error
            ? `${err.message} — copied draft link to clipboard instead.`
            : 'Copied draft to clipboard.',
        )
      }
    }
    await navigator.clipboard.writeText(`QuantLoom idea - ${symbol}\n\n${note}\n\n${window.location.origin}/lab?symbol=${encodeURIComponent(symbol)}`)
    setStatus('Idea draft copied. Sign in to publish directly to Strategy Explorer.')
  }

  return (
    <div role="dialog" aria-modal="true" aria-label="Chart snapshot exporter" className="fixed inset-0 z-50 flex items-center justify-center bg-[var(--bg-overlay)] p-3 backdrop-blur-sm">
      <section className="ql-panel flex max-h-[94vh] w-full max-w-6xl flex-col overflow-hidden shadow-2xl">
        <header className="flex items-center justify-between border-b border-[var(--border-subtle)] px-4 py-3"><div><h2 className="text-sm font-semibold">Chart snapshot</h2><p className="font-mono text-[9px] text-[var(--text-muted)]">{symbol}  {visibleBars.length} bars</p></div><button type="button" onClick={onClose} aria-label="Close snapshot dialog" className="rounded p-1 text-[var(--text-muted)] hover:bg-[var(--bg-elevated)]"><X className="h-4 w-4" /></button></header>
        <div className="grid min-h-0 flex-1 overflow-y-auto lg:grid-cols-[1fr_300px]">
          <div className="space-y-3 p-4"><div className={`overflow-hidden rounded border border-[var(--border-subtle)] ${snapshotTheme === 'Print' ? 'bg-[var(--print-bg)]' : 'bg-[var(--bg-surface)]'}`}><svg ref={svgRef} data-snapshot-theme={snapshotTheme.toLowerCase()} viewBox={`0 0 ${chart.width} ${chart.height}`} role="img" aria-label={`${symbol} candlestick snapshot`} className="block h-auto w-full"><rect width={chart.width} height={chart.height} fill="var(--bg-surface)" /><text x="48" y="16" fill="var(--text-primary)" fontSize="12" fontWeight="600">{symbol}</text><g stroke="var(--border-subtle)" strokeWidth="1">{[0, 1, 2, 3].map((row) => <line key={row} x1={chart.padding.left} x2={chart.width - chart.padding.right} y1={42 + row * 68} y2={42 + row * 68} />)}</g>{overlays.drawings && <line x1={chart.padding.left} x2={chart.width - chart.padding.right} y1="156" y2="156" stroke="var(--accent-amber)" strokeDasharray="5 4" />}{overlays.indicators && <polyline points={chart.averages} fill="none" stroke="var(--accent-blue)" strokeWidth="1.5" />}{chart.candles}{overlays.legend && <text x={chart.padding.left} y={chart.height - 8} fill="var(--text-muted)" fontSize="10">O {visibleBars.at(-1)?.open.toFixed(2) ?? ''}  H {visibleBars.at(-1)?.high.toFixed(2) ?? ''}  L {visibleBars.at(-1)?.low.toFixed(2) ?? ''}  C {visibleBars.at(-1)?.close.toFixed(2) ?? ''}</text>}{overlays.watermark && <text x={chart.width - 16} y={chart.height - 8} textAnchor="end" fill="var(--text-muted)" opacity="0.55" fontSize="9">QUANTLOOM</text>}{overlays.account && accountName && <text x={chart.width - 16} y="16" textAnchor="end" fill="var(--text-muted)" fontSize="9">{accountName}</text>}{overlays.orders && <text x={chart.width - 16} y="31" textAnchor="end" fill="var(--text-muted)" fontSize="8">ORDERS / P&amp;L</text>}</svg><p className="border-t border-[var(--border-subtle)] px-3 py-2 text-xs text-[var(--text-muted)]">{note || 'Add a note to this snapshot'}</p></div><textarea value={note} onChange={(event) => setNote(event.target.value)} rows={3} placeholder="Write a chart note or thesis" className="w-full resize-y rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] p-2 text-xs text-[var(--text-primary)] placeholder:text-[var(--text-muted)]" /></div>
          <aside className="space-y-4 border-t border-[var(--border-subtle)] bg-[var(--bg-canvas)] p-4 lg:border-l lg:border-t-0">
            <div><h3 className="mb-2 font-mono text-[9px] uppercase tracking-widest text-[var(--text-muted)]">Overlays</h3><div className="space-y-2">{([['indicators', 'Indicators'], ['drawings', 'Drawings'], ['legend', 'OHLC Legend'], ['watermark', 'QuantLoom Watermark'], ['orders', 'Orders & PnL'], ['account', 'Account Name']] as const).map(([key, label]) => <label key={key} className="flex items-center justify-between gap-3 text-xs text-[var(--text-primary)]"><span>{label}</span><input type="checkbox" checked={overlays[key]} onChange={(event) => setOverlays((current) => ({ ...current, [key]: event.target.checked }))} /></label>)}</div></div>
            <div className="grid grid-cols-2 gap-2"><label className="font-mono text-[9px] uppercase text-[var(--text-muted)]">Theme<select value={snapshotTheme} onChange={(event) => setSnapshotTheme(event.target.value as SnapshotTheme)} className="mt-1 w-full rounded border border-[var(--border-subtle)] bg-[var(--bg-surface)] px-2 py-1.5 text-xs text-[var(--text-primary)]"><option>Dark</option><option>Light</option><option>Print</option></select></label><label className="font-mono text-[9px] uppercase text-[var(--text-muted)]">Scale<select value={scale} onChange={(event) => setScale(event.target.value as typeof scale)} className="mt-1 w-full rounded border border-[var(--border-subtle)] bg-[var(--bg-surface)] px-2 py-1.5 text-xs text-[var(--text-primary)]"><option>1x</option><option>2x</option><option>4x</option></select></label><label className="font-mono text-[9px] uppercase text-[var(--text-muted)]">Format<select value={format} onChange={(event) => setFormat(event.target.value as SnapshotFormat)} className="mt-1 w-full rounded border border-[var(--border-subtle)] bg-[var(--bg-surface)] px-2 py-1.5 text-xs text-[var(--text-primary)]"><option>PNG</option><option>SVG</option><option>PDF</option></select></label><label className="font-mono text-[9px] uppercase text-[var(--text-muted)]">Range<select value={range} onChange={(event) => setRange(event.target.value)} className="mt-1 w-full rounded border border-[var(--border-subtle)] bg-[var(--bg-surface)] px-2 py-1.5 text-xs text-[var(--text-primary)]"><option>Visible</option><option>1D</option><option>1W</option><option>1M</option><option>All</option></select></label></div>
            {overlays.account && <label className="block font-mono text-[9px] uppercase text-[var(--text-muted)]">Account name<input value={accountName} onChange={(event) => setAccountName(event.target.value)} className="mt-1 w-full rounded border border-[var(--border-subtle)] bg-[var(--bg-surface)] px-2 py-1.5 text-xs text-[var(--text-primary)]" /></label>}
            <div className="grid grid-cols-2 gap-2"><button type="button" onClick={() => void copyImage()} className="col-span-2 inline-flex items-center justify-center gap-2 rounded bg-[var(--accent-blue)] px-3 py-2 text-xs font-semibold text-[var(--text-on-accent)]"><MonitorDown className="h-3.5 w-3.5" />Copy Image</button><button type="button" onClick={() => void save()} className="inline-flex items-center justify-center gap-1.5 rounded border border-[var(--border-subtle)] px-2 py-2 text-[10px] text-[var(--text-primary)]"><Download className="h-3 w-3" />Download</button><button type="button" onClick={() => void copyLink()} className="inline-flex items-center justify-center gap-1.5 rounded border border-[var(--border-subtle)] px-2 py-2 text-[10px] text-[var(--text-primary)]"><Link2 className="h-3 w-3" />Copy Link</button><button type="button" onClick={() => void publishIdea()} className="col-span-2 inline-flex items-center justify-center gap-1.5 rounded border border-[color-mix(in_srgb,var(--accent-emerald)_40%,transparent)] px-2 py-2 text-[10px] text-[var(--accent-emerald)]"><Share2 className="h-3 w-3" />Publish as Idea</button></div>
            <p aria-live="polite" className="min-h-4 text-[10px] text-[var(--text-muted)]">{status}</p>
          </aside>
        </div>
      </section>
    </div>
  )
}
