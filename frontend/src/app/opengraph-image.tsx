import { ImageResponse } from 'next/og'

export const alt = 'QuantLoom — Institutional Quantitative IDE'
export const size = { width: 1200, height: 630 }
export const contentType = 'image/png'
export const runtime = 'nodejs'

export function renderBrandSocialCard() {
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
          position: 'relative',
          fontFamily: 'sans-serif',
        }}
      >
        {/* Subtle geometric weave grid overlay */}
        <svg
          width="1200"
          height="630"
          viewBox="0 0 1200 630"
          style={{ position: 'absolute', left: 0, top: 0 }}
        >
          <defs>
            <linearGradient id="ql-weave" x1="0" y1="0" x2="1" y2="1">
              <stop offset="0%" stopColor="#2563EB" stopOpacity="0.24" />
              <stop offset="100%" stopColor="#06B6D4" stopOpacity="0.06" />
            </linearGradient>
          </defs>
          <path d="M0 120 L1200 120 M0 260 L1200 260 M0 400 L1200 400 M0 540 L1200 540" stroke="#2563EB" strokeOpacity="0.12" strokeWidth="1" />
          <path d="M240 0 L240 630 M520 0 L520 630 M800 0 L800 630 M1040 0 L1040 630" stroke="#06B6D4" strokeOpacity="0.1" strokeWidth="1" />
          <rect x="64" y="48" width="1072" height="4" fill="url(#ql-weave)" />
          <rect x="64" y="544" width="180" height="3" fill="#D97706" />
        </svg>

        {/* Top Emblem & Title */}
        <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', zIndex: 1 }}>
          <div style={{ display: 'flex', alignItems: 'center', gap: '20px' }}>
            <svg width="64" height="64" viewBox="0 0 64 64">
              <rect x="2" y="2" width="60" height="60" rx="14" fill="#161B22" stroke="#2563EB" strokeWidth="2.5" />
              <circle cx="30" cy="30" r="15" fill="none" stroke="#06B6D4" strokeWidth="4.5" />
              <path d="M19 30 L41 30 M30 19 L30 41" stroke="#2563EB" strokeOpacity="0.6" strokeWidth="2" />
              <path d="M37 37 L49 49" stroke="#D97706" strokeWidth="5" strokeLinecap="round" />
            </svg>
            <div style={{ display: 'flex', flexDirection: 'column' }}>
              <span style={{ fontSize: '42px', fontWeight: 700, letterSpacing: '-0.02em', color: '#E2E8F0' }}>
                QuantLoom
              </span>
              <span style={{ fontSize: '15px', color: '#06B6D4', letterSpacing: '0.16em' }}>
                INSTITUTIONAL QUANTITATIVE IDE
              </span>
            </div>
          </div>
          <div
            style={{
              display: 'flex',
              borderRadius: '8px',
              border: '1px solid #30363D',
              backgroundColor: '#161B22',
              padding: '10px 18px',
              fontSize: '15px',
              color: '#D97706',
              fontWeight: 600,
            }}
          >
            BYOK • ZERO LOOKAHEAD • DECIMAL MATH
          </div>
        </div>

        {/* Center Hero Copy */}
        <div style={{ display: 'flex', flexDirection: 'column', gap: '16px', maxWidth: '880px', zIndex: 1 }}>
          <div style={{ fontSize: '50px', fontWeight: 700, lineHeight: 1.12, color: '#E2E8F0' }}>
            Research, validate with Deflated Sharpe, and execute with discipline.
          </div>
          <div style={{ fontSize: '22px', lineHeight: 1.4, color: '#94A3B8' }}>
            Event-driven Python backtesting, Black-Scholes Greeks, AI 4-Gate validation, Binance &amp; Kotak Neo execution.
          </div>
        </div>

        {/* Bottom Datum Bar */}
        <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', fontSize: '16px', color: '#94A3B8', zIndex: 1 }}>
          <span style={{ color: '#E2E8F0', fontWeight: 600 }}>quantloom • Om Bhalodiya</span>
          <span>github.com/ombhalodiya21/quantloom</span>
        </div>
      </div>
    ),
    { ...size },
  )
}

export default function OpenGraphImage() {
  return renderBrandSocialCard()
}
