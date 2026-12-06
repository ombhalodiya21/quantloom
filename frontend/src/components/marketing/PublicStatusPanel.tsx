'use client'

import { useEffect, useState } from 'react'
import { RiskLedPill } from '@/components/ui/RiskLedPill'

const API_URL = process.env.NEXT_PUBLIC_API_URL || 'http://localhost:8000'
type StatusPayload = {
  api: { status: string }
  database: { status: string }
  sandbox_mode: string
  market_data_registry: { status: string; provider_count: number }
  binance: { status: string; connected: boolean }
  kotak_neo: { configured: boolean; session: string; static_ip_verified: boolean }
}

function riskFor(status: string): 'low' | 'medium' | 'high' {
  if (['operational', 'connected', 'authenticated', 'verified'].includes(status)) return 'low'
  if (['unavailable', 'error', 'failed'].includes(status)) return 'high'
  return 'medium'
}

export function PublicStatusPanel() {
  const [payload, setPayload] = useState<StatusPayload | null>(null)
  const [error, setError] = useState(false)
  useEffect(() => {
    const controller = new AbortController()
    let active = true
    const refresh = () => fetch(`${API_URL}/api/public/status`, { cache: 'no-store', signal: controller.signal })
      .then(async (response) => {
        if (!response.ok) throw new Error('status request failed')
        return await response.json() as StatusPayload
      })
      .then((value) => { if (active) { setPayload(value); setError(false) } })
      .catch(() => { if (active) setError(true) })
    void refresh()
    const interval = window.setInterval(() => void refresh(), 30_000)
    return () => { active = false; controller.abort(); window.clearInterval(interval) }
  }, [])

  const cards = payload ? [
    { title: 'Public API', label: payload.api.status, level: riskFor(payload.api.status), detail: 'HTTP service health' },
    { title: 'Database', label: payload.database.status, level: riskFor(payload.database.status), detail: 'Connection check' },
    { title: 'Strategy sandbox', label: payload.sandbox_mode.replaceAll('_', ' '), level: 'low' as const, detail: 'Configured execution mode' },
    { title: 'Market data registry', label: payload.market_data_registry.status, level: riskFor(payload.market_data_registry.status), detail: `${payload.market_data_registry.provider_count} provider adapters` },
    { title: 'Binance market feed', label: payload.binance.status.replaceAll('_', ' '), level: riskFor(payload.binance.status), detail: payload.binance.connected ? 'Recent public quote tick' : 'Waiting for a recent quote tick' },
    { title: 'Kotak Neo session', label: payload.kotak_neo.session.replaceAll('_', ' '), level: payload.kotak_neo.session === 'AUTHENTICATED' ? 'low' as const : payload.kotak_neo.session === 'EXPIRED' ? 'high' as const : 'medium' as const, detail: payload.kotak_neo.configured ? `Static IP verified: ${payload.kotak_neo.static_ip_verified ? 'yes' : 'no'}` : 'Not configured' },
  ] : []

  return <div><div className="flex flex-wrap items-center justify-between gap-3"><p className="text-xs text-[var(--text-muted)]">Automatic refresh every 30 seconds. Broker addresses, credentials, and diagnostic messages are never shown here.</p><span className="font-mono text-[9px] text-[var(--text-muted)]" aria-live="polite">{error ? 'Status service unavailable' : payload ? `Updated ${new Date().toLocaleTimeString()}` : 'Loading status...'}</span></div>{error && !payload && <div role="alert" className="mt-5 rounded-lg border border-[color-mix(in_srgb,var(--accent-amber)_40%,transparent)] bg-[var(--bg-surface)] p-4 text-xs text-[var(--text-muted)]">The public status API could not be reached. Check again when the API is available.</div>}<div className="mt-6 grid gap-3 sm:grid-cols-2 lg:grid-cols-3">{cards.map((card) => <article key={card.title} className="rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-5"><div className="flex items-start justify-between gap-3"><div><h2 className="text-sm font-semibold">{card.title}</h2><p className="mt-1 text-[10px] text-[var(--text-muted)]">{card.detail}</p></div><RiskLedPill level={card.level} label={card.label} /></div></article>)}{!payload && !error && Array.from({ length: 6 }, (_, index) => <div key={index} className="h-24 animate-pulse rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-surface)]" />)}</div></div>
}
