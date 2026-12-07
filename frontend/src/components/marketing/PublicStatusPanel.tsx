'use client'

import { useEffect, useState } from 'react'
import { RiskLedPill } from '@/components/ui/RiskLedPill'
import { resolveApiBaseUrl } from '@/lib/api'

type UptimeDayBar = {
  date: string
  uptime_pct: number
  status: string
}

type StatusPayload = {
  api: { status: string }
  database: { status: string; latency_ms?: number }
  sandbox_mode: string
  market_data_registry: { status: string; provider_count: number }
  binance: { status: string; connected: boolean }
  kotak_neo: { configured: boolean; session: string; static_ip_verified: boolean }
  uptime_days_30?: Record<string, UptimeDayBar[]>
}

function riskFor(status: string): 'low' | 'medium' | 'high' {
  if (['operational', 'connected', 'authenticated', 'active', 'verified'].includes(status.toLowerCase())) {
    return 'low'
  }
  if (['unavailable', 'error', 'failed', 'expired'].includes(status.toLowerCase())) {
    return 'high'
  }
  return 'medium'
}

export function PublicStatusPanel() {
  const [payload, setPayload] = useState<StatusPayload | null>(null)
  const [error, setError] = useState(false)

  useEffect(() => {
    const controller = new AbortController()
    let active = true
    const refresh = () =>
      fetch(`${resolveApiBaseUrl()}/api/public/status?include_uptime=true`, {
        cache: 'no-store',
        signal: controller.signal,
      })
        .then(async (response) => {
          if (!response.ok) throw new Error('status request failed')
          return (await response.json()) as StatusPayload
        })
        .then((value) => {
          if (active) {
            setPayload(value)
            setError(false)
          }
        })
        .catch(() => {
          if (active) setError(true)
        })
    void refresh()
    const interval = window.setInterval(() => void refresh(), 30_000)
    return () => {
      active = false
      controller.abort()
      window.clearInterval(interval)
    }
  }, [])

  const cards = payload
    ? [
        {
          key: 'api',
          title: 'Public API',
          label: payload.api.status,
          level: riskFor(payload.api.status),
          detail: 'HTTP service health',
        },
        {
          key: 'database',
          title: 'Database',
          label: payload.database.status,
          level: riskFor(payload.database.status),
          detail:
            payload.database.latency_ms != null
              ? `SQLite / PostgreSQL check (${payload.database.latency_ms}ms)`
              : 'Connection check',
        },
        {
          key: 'sandbox',
          title: 'Strategy sandbox',
          label: payload.sandbox_mode.replaceAll('_', ' '),
          level: 'low' as const,
          detail: 'Configured execution mode',
        },
        {
          key: 'market_data_registry',
          title: 'Market data registry',
          label: payload.market_data_registry.status,
          level: riskFor(payload.market_data_registry.status),
          detail: `${payload.market_data_registry.provider_count} provider adapters`,
        },
        {
          key: 'binance',
          title: 'Binance WS API v3',
          label: payload.binance.status.replaceAll('_', ' '),
          level: riskFor(payload.binance.status),
          detail: payload.binance.connected ? 'Recent public quote tick' : 'Waiting for quote tick',
        },
        {
          key: 'kotak_neo',
          title: 'Kotak Neo Session / IP',
          label: payload.kotak_neo.session.replaceAll('_', ' '),
          level:
            payload.kotak_neo.session === 'AUTHENTICATED' || payload.kotak_neo.session === 'ACTIVE'
              ? ('low' as const)
              : payload.kotak_neo.session === 'EXPIRED'
                ? ('high' as const)
                : ('medium' as const),
          detail: payload.kotak_neo.configured
            ? `Static IP verified: ${payload.kotak_neo.static_ip_verified ? 'yes' : 'no'}`
            : 'Not configured',
        },
      ]
    : []

  return (
    <div>
      <div className="flex flex-wrap items-center justify-between gap-3">
        <p className="text-xs text-[var(--text-muted)]">
          Automatic 30-second refresh &amp; 30-day rolling uptime bars. Credentials and IP
          addresses are never exposed.
        </p>
        <span className="font-mono text-[9px] text-[var(--text-muted)]" aria-live="polite">
          {error
            ? 'Status service unavailable'
            : payload
              ? `Updated ${new Date().toLocaleTimeString()}`
              : 'Loading status...'}
        </span>
      </div>

      {error && !payload && (
        <div
          role="alert"
          className="mt-5 rounded-lg border border-[color-mix(in_srgb,var(--accent-amber)_40%,transparent)] bg-[var(--bg-surface)] p-4 text-xs text-[var(--text-muted)]"
        >
          The public status API could not be reached. Check again when the API is available.
        </div>
      )}

      <div className="mt-6 grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
        {cards.map((card) => {
          const history = payload?.uptime_days_30?.[card.key] || []
          const avgUp =
            history.length > 0
              ? (history.reduce((s, d) => s + d.uptime_pct, 0) / history.length).toFixed(2)
              : '100.00'
          return (
            <article
              key={card.key}
              className="rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-5"
            >
              <div className="flex items-start justify-between gap-3">
                <div>
                  <h2 className="text-sm font-semibold">{card.title}</h2>
                  <p className="mt-1 text-[10px] text-[var(--text-muted)]">{card.detail}</p>
                </div>
                <RiskLedPill level={card.level} label={card.label} />
              </div>

              {history.length > 0 && (
                <div className="mt-4">
                  <div className="mb-1 flex items-center justify-between font-mono text-[9px] tabular-nums text-[var(--text-muted)]">
                    <span>30-day rolling uptime</span>
                    <span className="text-[var(--accent-emerald)]">{avgUp}%</span>
                  </div>
                  <div className="flex h-5 items-end gap-[2px]">
                    {history.map((bar) => (
                      <span
                        key={bar.date}
                        title={`${bar.date}: ${bar.uptime_pct}% (${bar.status})`}
                        className={`h-full flex-1 rounded-[1px] ${
                          bar.status === 'operational'
                            ? 'bg-[var(--accent-emerald)]/75'
                            : 'bg-[var(--accent-amber)]/80'
                        }`}
                      />
                    ))}
                  </div>
                </div>
              )}
            </article>
          )
        })}

        {!payload &&
          !error &&
          Array.from({ length: 6 }, (_, index) => (
            <div
              key={index}
              className="h-28 animate-pulse rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-surface)]"
            />
          ))}
      </div>
    </div>
  )
}
