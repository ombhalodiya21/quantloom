import { QuantLoomLockup } from './QuantLoomLockup'

export function QuantLoomLockupPro({ size = 28, className = '' }: { size?: number; className?: string }) {
  return <QuantLoomLockup size={size} badge="PRO" className={className} />
}
