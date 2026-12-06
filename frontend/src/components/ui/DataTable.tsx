import type { ReactNode, TableHTMLAttributes } from 'react'

export function DataTable({ children, className = '', ...props }: TableHTMLAttributes<HTMLTableElement>) {
  return <div className="max-h-full overflow-auto"><table {...props} className={`w-full border-separate border-spacing-0 text-left text-xs ${className}`}>{children}</table></div>
}

export function DataTableHeader({ children }: { children: ReactNode }) {
  return <thead className="sticky top-0 z-10 bg-[var(--bg-elevated)] font-mono text-[10px] uppercase tracking-wide text-[var(--text-muted)]">{children}</thead>
}

export function SidePill({ side }: { side: 'buy' | 'sell' }) {
  const buy = side === 'buy'
  return <span className={`rounded px-1.5 py-0.5 font-mono text-[9px] font-semibold uppercase ${buy ? 'bg-[color-mix(in_srgb,var(--accent-emerald)_12%,transparent)] text-[var(--accent-emerald)]' : 'bg-[color-mix(in_srgb,var(--accent-crimson)_12%,transparent)] text-[var(--accent-crimson)]'}`}>{side}</span>
}
