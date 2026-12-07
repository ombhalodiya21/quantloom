import { ImageResponse } from 'next/og'

export const alt = 'QuantLoom Strategy Benchmark Card'
export const size = { width: 1200, height: 630 }
export const contentType = 'image/png'
export const runtime = 'nodejs'

export default async function StrategyOpenGraphImage({
  params,
}: {
  params: Promise<{ id: string }>
}) {
  const { id } = await params
  const apiUrl = process.env.NEXT_PUBLIC_API_BASE_URL || 'http://127.0.0.1:8000'
  let title = 'QuantLoom Systematic Strategy'
  let meta = 'Zero-Lookahead • Decimal Ledger • DSR Validated'
  let stats = 'Explore & Clone into Lab'

  try {
    const resp = await fetch(`${apiUrl}/api/community/strategies/${encodeURIComponent(id)}`, {
      cache: 'no-store',
    })
    if (resp.ok) {
      const data = (await resp.json()) as {
        title?: string
        symbol?: string
        market_preset?: string
        sharpe?: number
        dsr_score?: number
        cagr?: number
      }
      if (data.title) title = data.title
      meta = `${data.market_preset || 'QUANT'} • ${data.symbol || 'MULTI-ASSET'}`
      stats = `Sharpe ${(data.sharpe ?? 0).toFixed(2)}  •  DSR ${(data.dsr_score ?? 0).toFixed(2)}  •  CAGR ${(data.cagr ?? 0).toFixed(1)}%`
    }
  } catch {
    // Fallback static brand copy when API unreachable during static scan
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
          <div style={{ fontSize: 28, fontWeight: 700, color: '#06B6D4' }}>QuantLoom Strategy</div>
          <div style={{ fontSize: 20, color: '#94A3B8' }}>{meta}</div>
        </div>
        <div style={{ display: 'flex', flexDirection: 'column', gap: '18px' }}>
          <div style={{ fontSize: 52, fontWeight: 700, lineHeight: 1.15 }}>{title}</div>
          <div style={{ fontSize: 28, color: '#2563EB', fontWeight: 600 }}>{stats}</div>
        </div>
        <div style={{ display: 'flex', justifyContent: 'space-between', fontSize: 18, color: '#94A3B8' }}>
          <span>QuantLoom Open Quantitative IDE</span>
          <span>github.com/ombhalodiya21/quantloom</span>
        </div>
      </div>
    ),
    { ...size },
  )
}
