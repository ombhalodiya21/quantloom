'use client'

import { useCallback, useEffect, useState } from 'react'
import { cleanupResourceCache, fetchResourceUsage } from '@/lib/api'

type Usage = {
  projects: number
  backtest_runs: number
  active_workers: number
  database_storage_bytes: number | null
  cache_entries: number
  cache_storage_bytes_estimate: number
  database_dialect: string
}

function formatBytes(bytes: number | null) {
  if (bytes === null) return 'Not reported by this database'
  if (bytes < 1024) return `${bytes} B`
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`
  return `${(bytes / (1024 * 1024)).toFixed(2)} MB`
}

function UsageCard({ label, value, detail, width }: { label: string; value: string; detail: string; width: number }) {
  return <article className="rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-5"><div className="flex items-start justify-between gap-3"><h2 className="text-sm font-medium">{label}</h2><span className="font-mono text-lg tabular-nums text-[var(--accent-blue)]">{value}</span></div><p className="mt-2 text-xs text-[var(--text-muted)]">{detail}</p><div className="mt-4 h-2 overflow-hidden rounded bg-[var(--bg-elevated)]"><div className="h-full rounded bg-[var(--accent-emerald)]" style={{ width: `${Math.min(100, Math.max(0, width))}%` }} /></div></article>
}

export default function ResourcesPage() {
  const [usage, setUsage] = useState<Usage | null>(null)
  const [error, setError] = useState('')
  const [notice, setNotice] = useState('')
  const load = useCallback(async () => {
    try { setUsage(await fetchResourceUsage() as Usage); setError('') }
    catch (cause) { setError(cause instanceof Error ? cause.message : 'Unable to load resource usage.') }
  }, [])
  useEffect(() => { void load() }, [load])
  const maxStorageBytes = Math.max(
    1,
    usage?.cache_storage_bytes_estimate || 0,
    usage?.database_storage_bytes || 0,
  )

  return <main className="mx-auto max-w-7xl space-y-6 px-4 py-8 text-[var(--text-primary)] sm:px-8"><header className="flex flex-wrap items-end justify-between gap-4"><div><p className="font-mono text-xs uppercase tracking-widest text-[var(--accent-emerald)]">Operations</p><h1 className="mt-1 text-2xl font-semibold">Resource usage</h1><p className="mt-2 text-sm text-[var(--text-muted)]">Current project, execution, database, and market cache measurements.</p></div><button onClick={() => void load()} className="rounded border border-[var(--border-subtle)] px-4 py-2 text-sm">Refresh</button></header>
    {error && <p role="alert" className="rounded border border-[var(--accent-crimson)] p-3 text-sm">{error}</p>}{notice && <p role="status" className="rounded border border-[var(--border-subtle)] p-3 text-sm">{notice}</p>}
    {!usage ? <p className="text-sm text-[var(--text-muted)]">Loading measurements…</p> : <><div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4"><UsageCard label="Projects" value={String(usage.projects)} detail="Projects visible to your account" width={usage.projects ? 100 : 0} /><UsageCard label="Backtest runs" value={String(usage.backtest_runs)} detail="Successful runs recorded for your account" width={usage.backtest_runs ? 100 : 0} /><UsageCard label="Active workers" value={String(usage.active_workers)} detail="Running paper and live strategy workers" width={usage.active_workers ? 100 : 0} /><UsageCard label="Runner status" value={usage.active_workers ? 'Active' : 'Idle'} detail="Worker count is measured from active strategy runs" width={usage.active_workers ? 100 : 0} /></div><div className="grid gap-4 lg:grid-cols-2"><UsageCard label="Database storage" value={formatBytes(usage.database_storage_bytes)} detail={`Measured SQLite database file · ${usage.database_dialect}`} width={usage.database_storage_bytes === null ? 0 : usage.database_storage_bytes / maxStorageBytes * 100} /><UsageCard label="Market data cache" value={formatBytes(usage.cache_storage_bytes_estimate)} detail={`${usage.cache_entries} in-memory candle cache entries · byte size is an estimate`} width={usage.cache_storage_bytes_estimate / maxStorageBytes * 100} /></div><p className="text-xs text-[var(--text-muted)]">Storage bars compare current database and cache size; no artificial quota is applied.</p><section className="flex flex-wrap items-center justify-between gap-4 rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-5"><div><h2 className="font-semibold">Expired market cache</h2><p className="mt-1 text-sm text-[var(--text-muted)]">Cleanup only removes expired candle entries. Active cache data stays available.</p></div><button onClick={async () => { try { const result = await cleanupResourceCache(); setNotice(`Removed ${result.removed_entries} expired entries (${formatBytes(result.estimated_bytes_freed)} estimated).`); await load() } catch (cause) { setError(cause instanceof Error ? cause.message : 'Cleanup failed.') } }} className="rounded border border-[var(--border-subtle)] px-4 py-2 text-sm">Clean expired cache</button></section></>}
  </main>
}
