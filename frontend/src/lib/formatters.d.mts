export interface AssetPrecision {
  priceDecimals: number
  qtyDecimals: number
  tickSize: number
  lotSize: number
  currency: 'INR' | 'USD' | 'USDT' | 'USDC' | string
  exchangeTz: 'IST' | 'UTC'
}

export interface SignedDeltaDisplay {
  text: string
  arrow: '▲' | '▼' | '•'
  tone: 'emerald' | 'crimson' | 'muted'
}

export interface OrderValidationResult {
  valid: boolean
  error: string | null
  estimatedNotional: number
  estimatedFeeTax: number
  estimatedMargin: number
  currency: string
}

export function getAssetPrecision(symbol?: string): AssetPrecision
export function formatPrice(value: number | null | undefined, symbol?: string): string
export function formatQty(value: number | null | undefined, symbol?: string): string
export function formatCurrency(
  value: number | null | undefined,
  currency?: string,
  decimals?: number,
): string
export function formatSignedDelta(
  value: number | null | undefined,
  decimals?: number,
  suffix?: string,
): SignedDeltaDisplay
export function formatTimestampTz(
  epochOrIso: number | string | null | undefined,
  tz?: 'IST' | 'UTC',
): string
export function validateOrderSpec(input: {
  symbol: string
  qty: number
  price?: number | null
  orderType: 'MARKET' | 'LIMIT' | 'STOP_LOSS'
  referencePrice?: number | null
  availableMargin?: number | null
}): OrderValidationResult
