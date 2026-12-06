import type { Metadata } from 'next'
import { PublicStatusPanel } from '@/components/marketing/PublicStatusPanel'

export const metadata: Metadata = { title: 'System Status | QuantLoom', description: 'Current public API, database, sandbox, and broker integration status.' }

export default function StatusPage() {
  return <div className="mx-auto max-w-6xl px-5 py-14 sm:px-8"><p className="font-mono text-[10px] uppercase tracking-widest text-[var(--accent-emerald)]">Live system telemetry</p><h1 className="mt-3 font-display text-4xl font-semibold">QuantLoom status</h1><p className="mt-3 max-w-2xl text-sm leading-6 text-[var(--text-muted)]">A public summary of service health and integration readiness. A connected status does not indicate a broker-approved account or active trading session.</p><div className="mt-8"><PublicStatusPanel /></div></div>
}
