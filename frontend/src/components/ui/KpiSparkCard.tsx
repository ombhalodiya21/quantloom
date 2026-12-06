import type { ReactNode } from 'react'

export function KpiSparkCard({ label, value, delta, points, positive = true }: {
  label: string
  value: ReactNode
  delta?: string
  points: number[]
  positive?: boolean
}) {
  const max = Math.max(...points, 1)
  return (
    <article className="ql-panel min-w-0 p-3">
      <p className="truncate font-mono text-[10px] uppercase tracking-wide text-[var(--text-muted)]">{label}</p>
      <div className="mt-2 flex items-end justify-between gap-2">
        <strong className="truncate font-mono text-lg font-semibold tabular-nums text-[var(--text-primary)]">{value}</strong>
        <span className={`rounded px-1.5 py-0.5 font-mono text-[10px] tabular-nums ${positive ? 'bg-[color-mix(in_srgb,var(--accent-emerald)_12%,transparent)] text-[var(--accent-emerald)]' : 'bg-[color-mix(in_srgb,var(--accent-crimson)_12%,transparent)] text-[var(--accent-crimson)]'}`}>{delta}</span>
      </div>
      <div className="mt-3 flex h-7 items-end gap-0.5" aria-hidden="true">
        {points.map((point, index) => <span key={index} className="flex-1 rounded-t-sm" style={{ height: `${Math.max(8, point / max * 100)}%`, backgroundColor: 'var(--accent-blue)', opacity: 0.35 + index / Math.max(points.length, 1) * 0.5 }} />)}
      </div>
    </article>
  )
}
