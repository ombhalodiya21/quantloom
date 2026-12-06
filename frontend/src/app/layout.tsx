import type { Metadata } from 'next'
import { Inter, JetBrains_Mono, Space_Grotesk } from 'next/font/google'
import { ThemeProvider } from '@/components/ThemeProvider'
import './globals.css'

const spaceGrotesk = Space_Grotesk({
  subsets: ['latin'],
  variable: '--font-space-grotesk',
  display: 'swap',
})

const inter = Inter({
  subsets: ['latin'],
  variable: '--font-inter',
  display: 'swap',
})

const jetbrainsMono = JetBrains_Mono({
  subsets: ['latin'],
  variable: '--font-jetbrains-mono',
  display: 'swap',
})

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
      data-theme="dark"
      suppressHydrationWarning
      className={`${spaceGrotesk.variable} ${inter.variable} ${jetbrainsMono.variable}`}
    >
      <body className="min-h-screen bg-[var(--ql-bg)] text-[var(--ql-text)] antialiased">
        <ThemeProvider>{children}</ThemeProvider>
      </body>
    </html>
  )
}
