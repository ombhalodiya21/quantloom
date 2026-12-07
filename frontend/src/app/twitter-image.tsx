import { renderBrandSocialCard } from './opengraph-image'

export const alt = 'QuantLoom — Institutional Quantitative IDE'
export const size = { width: 1200, height: 630 }
export const contentType = 'image/png'
export const runtime = 'nodejs'

export default function TwitterImage() {
  return renderBrandSocialCard()
}
