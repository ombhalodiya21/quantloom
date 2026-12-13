import test from 'node:test'
import assert from 'node:assert/strict'

import {
  formatCurrency,
  formatPrice,
  formatSignedDelta,
  formatTimestampTz,
  getAssetPrecision,
  validateOrderSpec,
} from '../src/lib/formatters.mjs'

test('getAssetPrecision classifies INR, crypto USDT, and US equities accurately', () => {
  assert.equal(getAssetPrecision('RELIANCE.NS').currency, 'INR')
  assert.equal(getAssetPrecision('RELIANCE.NS').exchangeTz, 'IST')
  assert.equal(getAssetPrecision('BTCUSDT').currency, 'USDT')
  assert.equal(getAssetPrecision('BTCUSDT').priceDecimals, 2)
  assert.equal(getAssetPrecision('NVDA').currency, 'USD')
})

test('formatPrice, formatCurrency, signed delta and timezone labels format cleanly', () => {
  assert.equal(formatPrice(96420.5, 'BTCUSDT'), '96,420.50')
  assert.equal(formatCurrency(12500.5, 'INR'), '12,500.50 INR')
  assert.equal(formatSignedDelta(2.45, 2, '%').text, '▲ +2.45%')
  assert.equal(formatSignedDelta(-1.2, 2, '%').arrow, '▼')
  assert.match(formatTimestampTz(1700000000, 'IST'), /^\d{2}:\d{2}:\d{2} IST$/)
  assert.match(formatTimestampTz(1700000000, 'UTC'), /^\d{2}:\d{2}:\d{2} UTC$/)
})

test('validateOrderSpec catches invalid lot size, tick alignment, and margin overrun', () => {
  const badLot = validateOrderSpec({
    symbol: 'NVDA',
    qty: 0.5,
    price: 142.5,
    orderType: 'LIMIT',
    referencePrice: 142.5,
  })
  assert.equal(badLot.valid, false)
  assert.match(badLot.error, /lot size/i)

  const badTick = validateOrderSpec({
    symbol: 'RELIANCE.NS',
    qty: 2,
    price: 1312.63,
    orderType: 'LIMIT',
    referencePrice: 1312.6,
  })
  assert.equal(badTick.valid, false)
  assert.match(badTick.error, /tick increment/i)

  const overMargin = validateOrderSpec({
    symbol: 'BTCUSDT',
    qty: 1,
    price: 50000,
    orderType: 'LIMIT',
    referencePrice: 50000,
    availableMargin: 10000,
  })
  assert.equal(overMargin.valid, false)
  assert.match(overMargin.error, /Insufficient margin/i)

  const ok = validateOrderSpec({
    symbol: 'BTCUSDT',
    qty: 0.1,
    price: 50000,
    orderType: 'LIMIT',
    referencePrice: 50000,
    availableMargin: 10000,
  })
  assert.equal(ok.valid, true)
  assert.equal(ok.estimatedNotional, 5000)
})
