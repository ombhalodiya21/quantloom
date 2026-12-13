/**
 * Institutional numeric precision, asset tick/lot alignment, currency, and
 * explicit timezone formatters for QuantLoom UI.
 */

export function getAssetPrecision(symbol = '') {
  const sym = String(symbol || '').trim().toUpperCase()
  if (sym.endsWith('.NS') || sym.endsWith('.BO') || sym.startsWith('^NSE') || sym.includes('NIFTY') || sym.includes('BANKNIFTY')) {
    return {
      priceDecimals: 2,
      qtyDecimals: 0,
      tickSize: 0.05,
      lotSize: 1,
      currency: 'INR',
      exchangeTz: 'IST',
    }
  }
  if (sym.includes('/')) {
    const jpy = sym.endsWith('/JPY')
    return {
      priceDecimals: jpy ? 3 : 5,
      qtyDecimals: 2,
      tickSize: jpy ? 0.001 : 0.00001,
      lotSize: 0.01,
      currency: 'USD',
      exchangeTz: 'UTC',
    }
  }
  if (sym.endsWith('USDT') || sym.endsWith('USDC')) {
    const large = sym.startsWith('BTC') || sym.startsWith('ETH')
    return {
      priceDecimals: large ? 2 : 4,
      qtyDecimals: 4,
      tickSize: large ? 0.01 : 0.0001,
      lotSize: 0.0001,
      currency: sym.endsWith('USDC') ? 'USDC' : 'USDT',
      exchangeTz: 'UTC',
    }
  }
  return {
    priceDecimals: 2,
    qtyDecimals: 2,
    tickSize: 0.01,
    lotSize: 1,
    currency: 'USD',
    exchangeTz: 'UTC',
  }
}

export function formatPrice(value, symbol = '') {
  if (value === null || value === undefined || !Number.isFinite(Number(value))) return '--'
  const num = Number(value)
  const { priceDecimals } = getAssetPrecision(symbol)
  const decimals = num > 0 && num < 10 ? Math.max(priceDecimals, 4) : priceDecimals
  return num.toLocaleString('en-US', {
    minimumFractionDigits: decimals,
    maximumFractionDigits: decimals,
  })
}

export function formatQty(value, symbol = '') {
  if (value === null || value === undefined || !Number.isFinite(Number(value))) return '--'
  const num = Number(value)
  const { qtyDecimals } = getAssetPrecision(symbol)
  return num.toLocaleString('en-US', {
    minimumFractionDigits: qtyDecimals,
    maximumFractionDigits: qtyDecimals,
  })
}

export function formatCurrency(value, currency = 'USD', decimals = 2) {
  if (value === null || value === undefined || !Number.isFinite(Number(value))) {
    return `-- ${currency}`
  }
  const formatted = Number(value).toLocaleString('en-US', {
    minimumFractionDigits: decimals,
    maximumFractionDigits: decimals,
  })
  return `${formatted} ${currency}`
}

export function formatSignedDelta(value, decimals = 2, suffix = '') {
  if (value === null || value === undefined || !Number.isFinite(Number(value))) {
    return { text: `--${suffix}`, arrow: '•', tone: 'muted' }
  }
  const num = Number(value)
  const sign = num > 0 ? '+' : num < 0 ? '-' : ''
  const arrow = num > 0 ? '▲' : num < 0 ? '▼' : '•'
  const tone = num > 0 ? 'emerald' : num < 0 ? 'crimson' : 'muted'
  const body = Math.abs(num).toLocaleString('en-US', {
    minimumFractionDigits: decimals,
    maximumFractionDigits: decimals,
  })
  return {
    text: `${arrow} ${sign}${body}${suffix}`,
    arrow,
    tone,
  }
}

export function formatTimestampTz(epochOrIso, tz = 'UTC') {
  if (epochOrIso === null || epochOrIso === undefined || epochOrIso === '') return `-- ${tz}`
  const date =
    typeof epochOrIso === 'number'
      ? new Date(epochOrIso > 1e12 ? epochOrIso : epochOrIso * 1000)
      : new Date(String(epochOrIso))
  if (Number.isNaN(date.getTime())) return `-- ${tz}`
  const timeZone = tz === 'IST' ? 'Asia/Kolkata' : 'UTC'
  const formatted = date.toLocaleTimeString('en-GB', {
    timeZone,
    hour12: false,
    hour: '2-digit',
    minute: '2-digit',
    second: '2-digit',
  })
  return `${formatted} ${tz}`
}

function isMultiple(value, step) {
  if (!Number.isFinite(step) || step <= 0) return true
  const ratio = value / step
  return Math.abs(ratio - Math.round(ratio)) < 1e-4
}

export function validateOrderSpec({
  symbol,
  qty,
  price,
  orderType,
  referencePrice,
  availableMargin = null,
}) {
  const { tickSize, lotSize, currency, priceDecimals } = getAssetPrecision(symbol)
  if (!Number.isFinite(qty) || qty <= 0) {
    return {
      valid: false,
      error: 'Quantity must be greater than zero.',
      estimatedNotional: 0,
      estimatedFeeTax: 0,
      estimatedMargin: 0,
      currency,
    }
  }
  if (!isMultiple(qty, lotSize)) {
    return {
      valid: false,
      error: `Quantity must be a multiple of lot size (${lotSize}).`,
      estimatedNotional: 0,
      estimatedFeeTax: 0,
      estimatedMargin: 0,
      currency,
    }
  }

  const effectivePx =
    orderType === 'MARKET' ? Number(referencePrice || 0) : Number(price || 0)
  if (orderType !== 'MARKET') {
    if (!Number.isFinite(effectivePx) || effectivePx <= 0) {
      return {
        valid: false,
        error: 'Limit / trigger price must be positive.',
        estimatedNotional: 0,
        estimatedFeeTax: 0,
        estimatedMargin: 0,
        currency,
      }
    }
    if (!isMultiple(effectivePx, tickSize)) {
      return {
        valid: false,
        error: `Price must align with tick increment ${tickSize.toFixed(priceDecimals)}.`,
        estimatedNotional: 0,
        estimatedFeeTax: 0,
        estimatedMargin: 0,
        currency,
      }
    }
  }

  const estimatedNotional = Math.max(0, effectivePx * qty)
  const feeRate = currency === 'INR' ? 0.0008 : 0.001
  const estimatedFeeTax = estimatedNotional * feeRate
  const estimatedMargin = estimatedNotional + estimatedFeeTax

  if (
    availableMargin !== null &&
    Number.isFinite(availableMargin) &&
    estimatedMargin > availableMargin
  ) {
    return {
      valid: false,
      error: `Insufficient margin: needs ${formatCurrency(estimatedMargin, currency)}, available ${formatCurrency(availableMargin, currency)}.`,
      estimatedNotional,
      estimatedFeeTax,
      estimatedMargin,
      currency,
    }
  }

  return {
    valid: true,
    error: null,
    estimatedNotional,
    estimatedFeeTax,
    estimatedMargin,
    currency,
  }
}
