import { QuantLoomLockup } from './QuantLoomLockup'

export function QuantLoomBanner({ subtitle = 'Institutional Quantitative Workspace' }: { subtitle?: string }) {
  return <div className="relative isolate overflow-hidden rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-surface)] px-6 py-5"><div aria-hidden="true" className="pointer-events-none absolute inset-y-0 right-0 w-1/2 opacity-35" style={{ backgroundImage: 'repeating-linear-gradient(135deg, transparent 0 12px, var(--border-subtle) 12px 13px)' }} /><div className="relative"><QuantLoomLockup size={42} badge="QUANT" /><p className="mt-2 text-xs text-[var(--text-muted)]">{subtitle}</p></div></div>
}
