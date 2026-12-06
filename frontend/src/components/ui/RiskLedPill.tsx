type RiskLevel = 'low' | 'medium' | 'high'

const COLORS: Record<RiskLevel, string> = {
  low: 'var(--accent-emerald)',
  medium: 'var(--accent-amber)',
  high: 'var(--accent-crimson)',
}

export function RiskLedPill({ level, label }: { level: RiskLevel; label: string }) {
  return (
    <span className="inline-flex items-center gap-2 rounded-full border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-2.5 py-1 font-mono text-[10px] text-[var(--text-muted)]">
      <span className="relative flex h-2 w-2" aria-hidden="true">
        <span className="absolute inline-flex h-full w-full animate-ping rounded-full opacity-30" style={{ backgroundColor: COLORS[level] }} />
        <span className="relative inline-flex h-2 w-2 rounded-full" style={{ backgroundColor: COLORS[level] }} />
      </span>
      {label}
    </span>
  )
}
