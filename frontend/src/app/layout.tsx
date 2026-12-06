import type { Metadata } from 'next'
import { ThemeProvider } from '@/components/ThemeProvider'
import './globals.css'

export const metadata: Metadata = {
  metadataBase: new URL(process.env.NEXT_PUBLIC_SITE_URL || 'http://localhost:3000'),
  title: 'QuantLoom — Institutional Quantitative IDE',
  description:
    'Clean-room algorithmic research, zero-lookahead backtesting, AI Strategist, paper simulation, and SEBI/global risk-guarded execution.',
  icons: {
    icon: '/icon.svg',
  },
  openGraph: {
    title: 'QuantLoom — Institutional Quantitative IDE',
    description:
      'BYOK quantitative trading IDE with 4-gate Walk-Forward AI validation, paper trading, and institutional risk controls.',
    url: 'https://github.com/ombhalodiya21/quantloom',
    siteName: 'QuantLoom',
    images: ['/brand/quantloom-banner-dark.png'],
    type: 'website',
  },
}

export default function RootLayout({
  children,
}: Readonly<{
  children: React.ReactNode
}>) {
  return (
    <html
      lang="en"
      suppressHydrationWarning
      className="font-sans"
    >
      <body className="min-h-screen bg-[var(--ql-bg)] text-[var(--ql-text)] antialiased">
        <ThemeProvider>{children}</ThemeProvider>
      </body>
    </html>
  )
}
