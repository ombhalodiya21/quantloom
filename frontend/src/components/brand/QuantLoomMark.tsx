import { QuantLoomLogo } from '../QuantLoomLogo'

export function QuantLoomMark({ size = 32, className = '' }: { size?: number; className?: string }) {
  return <QuantLoomLogo variant="icon" size={size} className={className} />
}
