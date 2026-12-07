import { ImageResponse } from 'next/og'

export const alt = 'QuantLoom Shared Backtest Tear Sheet'
export const size = { width: 1200, height: 630 }
export const contentType = 'image/png'
export const runtime = 'nodejs'

export default async function BacktestShareOpenGraphImage({
  params,
}: {
  params: Promise<{ token: string }>
}) {
  const { token } = await params
  const apiUrl = process.env.NEXT_PUBLIC_API_BASE_URL || 'http://127.0.0.1:8000'
  let title = 'QuantLoom Shared Backtest Tear Sheet'
  let subtitle = 'Zero-Lookahead Decimal Simulation'
  let metricsLine = 'Deflated Sharpe Ratio & Drawdown Report'

  try {
    const resp = await fetch(`${apiUrl}/api/share/backtest/${encodeURIComponent(token)}`, {
      cache: 'no-store',
    })
    if (resp.ok) {
      const data = (await resp.json()) as {
        name?: string
        symbol?: string
        timeframe?: string
        dsr_score?: number | null
        metrics?: Record<string, number>
      }
      if (data.name) title = data.name
      subtitle = `${data.symbol || 'PORTFOLIO'} • ${data.timeframe || '1h'}`
      const sh = data.metrics?.sharpe_ratio ?? data.metrics?.sharpe ?? 0
      const cagr = data.metrics?.cagr_pct ?? 0
      const dsr = data.dsr_score ?? 0
      metricsLine = `Sharpe ${Number(sh).toFixed(2)}  •  DSR ${Number(dsr).toFixed(2)}  •  CAGR ${Number(cagr).toFixed(1)}%`
    }
  } catch {
    // Graceful static fallback
  }

  return new ImageResponse(
    (
      <div
        style={{
          width: '1200px',
          height: '630px',
          display: 'flex',
          flexDirection: 'column',
          justifyContent: 'space-between',
          backgroundColor: '#0D1117',
          color: '#E2E8F0',
          padding: '56px 64px',
          fontFamily: 'sans-serif',
        }}
      >
        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
          <div style={{ fontSize: 28, fontWeight: 700, color: '#06B6D4' }}>QuantLoom Tear Sheet</div>
          <div style={{ fontSize: 20, color: '#94A3B8' }}>{subtitle}</div>
        </div>
        <div style={{ display: 'flex', flexDirection: 'column', gap: '18px' }}>
          <div style={{ fontSize: 52, fontWeight: 700, lineHeight: 1.15 }}>{title}</div>
          <div style={{ fontSize: 28, color: '#10B981', fontWeight: 600 }}>{metricsLine}</div>
        </div>
        <div style={{ display: 'flex', justifyContent: 'space-between', fontSize: 18, color: '#94A3B8' }}>
          <span>Verified Read-Only Snapshot</span>
          <span>Om Bhalodiya • QuantLoom</span>
        </div>
      </div>
    ),
    { ...size },
  )
}
