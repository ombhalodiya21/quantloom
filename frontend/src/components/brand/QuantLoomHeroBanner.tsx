import { QuantLoomBanner } from './QuantLoomBanner'

export function QuantLoomHeroBanner({ subtitle }: { subtitle?: string }) {
  return <QuantLoomBanner subtitle={subtitle ?? 'Institutional Quantitative Workspace'} />
}
