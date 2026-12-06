import { QuantLoomLogo } from '../QuantLoomLogo'

export function QuantLoomLockup({ size = 32, badge, className = '' }: { size?: number; badge?: 'PRO' | 'QUANT'; className?: string }) {
  return <span className={`inline-flex items-center gap-2.5 ${className}`}><QuantLoomLogo variant="lockup" size={size} />{badge && <span className="rounded border border-[color-mix(in_srgb,var(--accent-emerald)_40%,transparent)] bg-[color-mix(in_srgb,var(--accent-emerald)_12%,transparent)] px-1.5 py-0.5 font-mono text-[9px] font-bold tracking-[0.12em] text-[var(--accent-emerald)]">{badge}</span>}</span>
}
