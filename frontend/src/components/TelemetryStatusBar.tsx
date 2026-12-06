'use client'

import { useEffect, useState } from 'react'
import { Github, Globe, RefreshCw, ShieldCheck, Wifi } from 'lucide-react'
import { fetchLiveExecutionHealth } from '@/lib/api'
import type {
  LiveExecutionHealthResponse,
  ProviderStatus,
  SystemTelemetryResponse,
} from '@/lib/types'

interface TelemetryStatusBarProps {
  wsStatus: 'connecting' | 'connected' | 'reconnecting'
  wsLatencyMs: number | null
  providerStatus: ProviderStatus | null
  telemetry: SystemTelemetryResponse | null
  refreshingIp: boolean
  onRefreshIp: () => void
  onRequestReconcileSync?: () => void
}

function formatZoneClock(now: Date, timeZone: string): string {
  return new Intl.DateTimeFormat('en-GB', {
    timeZone,
    hour: '2-digit',
    minute: '2-digit',
    second: '2-digit',
    hour12: false,
  }).format(now)
}

export function TelemetryStatusBar({
  wsStatus,
  wsLatencyMs,
  providerStatus,
  telemetry,
  refreshingIp,
  onRefreshIp,
  onRequestReconcileSync,
}: TelemetryStatusBarProps) {
  const [mounted, setMounted] = useState(false)
  const [now, setNow] = useState<Date | null>(null)
  const [execHealth, setExecHealth] = useState<LiveExecutionHealthResponse | null>(null)

  useEffect(() => {
    setMounted(true)
    setNow(new Date())
    const pullExecHealth = () => {
      fetchLiveExecutionHealth()
        .then(setExecHealth)
        .catch(() => {
          // Offline / unauthenticated fallback
        })
    }
    pullExecHealth()
    const timer = window.setInterval(() => {
      setNow(new Date())
    }, 1000)
    const healthTimer = window.setInterval(pullExecHealth, 15000)
    return () => {
      window.clearInterval(timer)
      window.clearInterval(healthTimer)
    }
  }, [])

  const brokers = telemetry?.brokers ?? [
    { broker_id: 'binance', label: 'Binance', configured: false, connected: false },
    { broker_id: 'kotak_neo', label: 'Kotak Neo', configured: false, connected: false },
    { broker_id: 'alpaca', label: 'Alpaca', configured: false, connected: false },
  ]

  return (
    <footer className="flex flex-wrap items-center justify-between gap-2 border-t border-[var(--ql-border)] bg-[var(--ql-bg)] px-3 py-1 font-mono text-[11px] text-[var(--ql-muted)]">
      <div className="flex flex-wrap items-center gap-3">
        {/* WS Connectivity + Latency */}
        <span className="inline-flex items-center gap-1.5">
          <Wifi
            className={`h-3 w-3 ${
              wsStatus === 'connected'
                ? 'text-[#06B6D4]'
                : wsStatus === 'reconnecting'
                  ? 'text-[#D97706]'
                  : 'text-[var(--ql-muted)]'
            }`}
          />
          <span className="text-[var(--ql-text)]">
            WS:{' '}
            {wsStatus === 'connected'
              ? 'LIVE'
              : wsStatus === 'reconnecting'
                ? 'RECONNECTING'
                : 'CONNECTING'}
          </span>
          {wsLatencyMs !== null && (
            <span className="text-[var(--ql-accent-text)]">{wsLatencyMs}ms</span>
          )}
        </span>

        {/* Active Market Data Provider */}
        <span className="hidden sm:inline-flex items-center gap-1 border-l border-[var(--ql-border)] pl-3">
          <span>Feed:</span>
          <strong className="text-[var(--ql-text)]">
            {providerStatus?.label ?? 'Binance / Sim'}
          </strong>
        </span>

        {/* Broker Connection Pills */}
        <span className="hidden md:inline-flex items-center gap-2 border-l border-[var(--ql-border)] pl-3">
          {brokers.map((b) => (
            <span key={b.broker_id} className="inline-flex items-center gap-1">
              <span
                className={`h-1.5 w-1.5 rounded-full ${
                  b.connected
                    ? 'bg-[#06B6D4]'
                    : b.configured
                      ? 'bg-[#2563EB]'
                      : 'bg-[var(--ql-border)]'
                }`}
              />
              <span className={b.connected ? 'text-[var(--ql-text)]' : ''}>{b.label}</span>
            </span>
          ))}
        </span>

        {/* Live Execution Health Strip */}
        <span className="hidden lg:inline-flex items-center gap-2 border-l border-[var(--ql-border)] pl-3">
          <span
            className={`rounded px-1.5 py-0.5 text-[10px] ${
              execHealth?.binance_environment === 'BINANCE_LIVE'
                ? 'bg-[#D97706]/15 text-[#D97706]'
                : 'bg-[#06B6D4]/15 text-[#06B6D4]'
            }`}
          >
            BN:{execHealth?.binance_ws_connected ? 'WS-OK' : execHealth?.binance_environment === 'BINANCE_LIVE' ? 'LIVE' : 'TESTNET'}
          </span>
          <span
            className={`rounded px-1.5 py-0.5 text-[10px] ${
              execHealth?.kotak_session_state === 'ACTIVE'
                ? 'bg-[#06B6D4]/15 text-[#06B6D4]'
                : execHealth?.kotak_reauth_due
                  ? 'bg-[#D97706]/15 text-[#D97706]'
                  : 'bg-[var(--ql-surface)] text-[var(--ql-muted)]'
            }`}
          >
            KN:{execHealth?.kotak_session_state ?? 'IDLE'}
          </span>
          <span
            className={`inline-flex items-center gap-1 rounded px-1.5 py-0.5 text-[10px] ${
              execHealth?.reconciler_drifted
                ? 'bg-[#D97706]/20 text-[#D97706]'
                : 'bg-[#2563EB]/15 text-[#2563EB]'
            }`}
          >
            REC:{execHealth?.reconciler_state ?? 'SYNCED'}
            {execHealth?.reconciler_drifted && onRequestReconcileSync && (
              <button
                type="button"
                onClick={onRequestReconcileSync}
                className="ml-1 underline hover:text-[var(--ql-text)]"
              >
                Sync
              </button>
            )}
          </span>
          {execHealth?.kill_switch_halted && (
            <span className="rounded bg-[#D97706] px-1.5 py-0.5 text-[10px] font-bold text-[#0D1117]">
              HALTED
            </span>
          )}
        </span>
      </div>

      <div className="flex flex-wrap items-center gap-3">
        {/* Outbound Static IPv4 Check for Kotak Neo / SEBI 2026 */}
        <div className="inline-flex items-center gap-1.5">
          <ShieldCheck className="h-3 w-3 text-[#2563EB]" />
          <span>Static IP:</span>
          <span className="text-[var(--ql-text)]">
            {telemetry?.outbound_ip ?? 'Checking...'}
          </span>
          <button
            type="button"
            title="Refresh outbound static IPv4"
            onClick={onRefreshIp}
            className="rounded p-0.5 hover:bg-[var(--ql-surface)] hover:text-[var(--ql-text)]"
          >
            <RefreshCw className={`h-2.5 w-2.5 ${refreshingIp ? 'animate-spin' : ''}`} />
          </button>
        </div>

        {/* Hydration-safe UTC / IST / EST Market Session Clocks */}
        <div className="inline-flex items-center gap-2 border-l border-[var(--ql-border)] pl-3">
          <Globe className="h-3 w-3 text-[#06B6D4]" />
          {mounted && now ? (
            <>
              <span>
                UTC <strong className="text-[var(--ql-text)]">{formatZoneClock(now, 'UTC')}</strong>
              </span>
              <span className="hidden lg:inline">
                IST{' '}
                <strong className="text-[var(--ql-text)]">
                  {formatZoneClock(now, 'Asia/Kolkata')}
                </strong>
              </span>
              <span className="hidden xl:inline">
                EST{' '}
                <strong className="text-[var(--ql-text)]">
                  {formatZoneClock(now, 'America/New_York')}
                </strong>
              </span>
            </>
          ) : (
            <span>UTC --:--:--</span>
          )}
        </div>

        {/* GitHub v1.1.0 Release Link */}
        <a
          href="https://github.com/ombhalodiya21/quantloom/releases"
          target="_blank"
          rel="noreferrer"
          title="QuantLoom v1.1.0 on GitHub"
          className="hidden sm:inline-flex items-center gap-1 border-l border-[var(--ql-border)] pl-3 text-[var(--ql-muted)] transition hover:text-[var(--ql-accent-text)]"
        >
          <Github className="h-3 w-3" />
          <span>v1.1.0</span>
        </a>
      </div>
    </footer>
  )
}
