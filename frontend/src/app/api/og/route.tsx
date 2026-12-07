import { ImageResponse } from 'next/og'

export const runtime = 'nodejs'

function sanitizeParam(raw: string | null, maxLen: number, fallback: string): string {
  if (!raw) return fallback
  const cleaned = raw
    .replace(/[<>{}`$]/g, '')
    .replace(/[\r\n\t]+/g, ' ')
    .trim()
    .slice(0, maxLen)
  return cleaned || fallback
}

export async function GET(request: Request) {
  const { searchParams } = new URL(request.url)

  const title = sanitizeParam(searchParams.get('title'), 48, 'QuantLoom Strategy')
  const symbol = sanitizeParam(searchParams.get('symbol'), 20, 'BTCUSDT').toUpperCase()
  const sharpe = sanitizeParam(searchParams.get('sharpe'), 12, '1.82')
  const dsr = sanitizeParam(searchParams.get('dsr'), 12, '0.96')
  const winRate = sanitizeParam(searchParams.get('winRate'), 12, '54.2')
  const drawdown = sanitizeParam(searchParams.get('drawdown'), 12, '-6.1')
  const rawMode = sanitizeParam(searchParams.get('mode'), 12, 'backtest').toLowerCase()
  const mode = rawMode === 'paper' ? 'PAPER' : 'BACKTEST'

  const dsrNum = Number(dsr)
  const dsrDisplay = Number.isFinite(dsrNum) && dsrNum <= 1.0 && dsrNum >= 0
    ? `${(dsrNum * 100).toFixed(1)}%`
    : `${dsr}%`

  const kpis = [
    { label: 'SHARPE RATIO', value: sharpe, color: '#06B6D4' },
    { label: 'DEFLATED SHARPE (DSR)', value: dsrDisplay, color: dsrNum >= 0.95 ? '#06B6D4' : '#D97706' },
    { label: 'WIN RATE', value: winRate.endsWith('%') ? winRate : `${winRate}%`, color: '#E2E8F0' },
    { label: 'MAX DRAWDOWN', value: drawdown.endsWith('%') ? drawdown : `${drawdown}%`, color: '#D97706' },
  ]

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
          padding: '48px 56px',
          fontFamily: 'sans-serif',
        }}
      >
        {/* Header */}
        <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between' }}>
          <div style={{ display: 'flex', alignItems: 'center', gap: '16px' }}>
            <svg width="48" height="48" viewBox="0 0 64 64">
              <rect x="2" y="2" width="60" height="60" rx="14" fill="#161B22" stroke="#2563EB" strokeWidth="2.5" />
              <circle cx="30" cy="30" r="14" fill="none" stroke="#06B6D4" strokeWidth="4.5" />
              <path d="M37 37 L48 48" stroke="#D97706" strokeWidth="5" strokeLinecap="round" />
            </svg>
            <div style={{ display: 'flex', flexDirection: 'column' }}>
              <span style={{ fontSize: '32px', fontWeight: 700, color: '#E2E8F0' }}>{title}</span>
              <span style={{ fontSize: '14px', color: '#94A3B8', letterSpacing: '0.14em' }}>
                QUANTLOOM TEAR-SHEET CARD
              </span>
            </div>
          </div>

          <div style={{ display: 'flex', alignItems: 'center', gap: '12px' }}>
            <div
              style={{
                display: 'flex',
                borderRadius: '8px',
                border: '1px solid #2563EB',
                backgroundColor: '#16213A',
                padding: '8px 16px',
                fontSize: '18px',
                fontWeight: 700,
                color: '#E2E8F0',
              }}
            >
              {symbol}
            </div>
            <div
              style={{
                display: 'flex',
                borderRadius: '8px',
                border: '1px solid #06B6D4',
                backgroundColor: '#0E2430',
                padding: '8px 14px',
                fontSize: '15px',
                fontWeight: 700,
                color: '#06B6D4',
              }}
            >
              {mode}
            </div>
          </div>
        </div>

        {/* 4 KPI Tiles */}
        <div style={{ display: 'flex', gap: '18px' }}>
          {kpis.map((item) => (
            <div
              key={item.label}
              style={{
                display: 'flex',
                flexDirection: 'column',
                flex: 1,
                borderRadius: '12px',
                border: '1px solid #30363D',
                backgroundColor: '#161B22',
                padding: '22px 24px',
                gap: '10px',
              }}
            >
              <span style={{ fontSize: '13px', color: '#94A3B8', letterSpacing: '0.1em' }}>
                {item.label}
              </span>
              <span style={{ fontSize: '36px', fontWeight: 700, color: item.color }}>
                {item.value}
              </span>
            </div>
          ))}
        </div>

        {/* Stylized SVG Equity Sparkline */}
        <div
          style={{
            display: 'flex',
            flexDirection: 'column',
            borderRadius: '12px',
            border: '1px solid #30363D',
            backgroundColor: '#11161F',
            padding: '18px 24px',
          }}
        >
          <svg width="1040" height="120" viewBox="0 0 1040 120">
            <defs>
              <linearGradient id="eq-fill" x1="0" y1="0" x2="0" y2="1">
                <stop offset="0%" stopColor="#06B6D4" stopOpacity="0.35" />
                <stop offset="100%" stopColor="#06B6D4" stopOpacity="0.0" />
              </linearGradient>
            </defs>
            <path
              d="M 0 102 L 95 94 L 190 98 L 285 82 L 380 76 L 475 68 L 570 72 L 665 50 L 760 44 L 855 29 L 950 22 L 1040 12 L 1040 120 L 0 120 Z"
              fill="url(#eq-fill)"
            />
            <path
              d="M 0 102 L 95 94 L 190 98 L 285 82 L 380 76 L 475 68 L 570 72 L 665 50 L 760 44 L 855 29 L 950 22 L 1040 12"
              fill="none"
              stroke="#06B6D4"
              strokeWidth="4"
              strokeLinecap="round"
            />
          </svg>
        </div>

        {/* Footer Disclaimer */}
        <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', fontSize: '14px', color: '#94A3B8' }}>
          <span>Hypothetical backtest metrics — not financial advice.</span>
          <span style={{ color: '#D97706' }}>QuantLoom · Om Bhalodiya</span>
        </div>
      </div>
    ),
    { width: 1200, height: 630 },
  )
}
