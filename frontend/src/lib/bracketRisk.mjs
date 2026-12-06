const PRICE_SCALE = 100000000n

function parseScaled(value, label) {
  const normalized = String(value ?? '').trim()
  const match = normalized.match(/^([+-]?)(\d+)(?:\.(\d{0,8}))?$/)
  if (!match) throw new Error(`${label} must be a decimal with up to 8 places.`)
  const fraction = (match[3] ?? '').padEnd(8, '0')
  const amount = BigInt(match[2]) * PRICE_SCALE + BigInt(fraction || '0')
  return match[1] === '-' ? -amount : amount
}

function formatAmount(scaledAmount) {
  const whole = scaledAmount / PRICE_SCALE
  const fraction = String(scaledAmount % PRICE_SCALE).padStart(8, '0').replace(/0+$/, '')
  return fraction ? `${whole}.${fraction}` : String(whole)
}

/** Integer-scaled OCO preview math. No binary floating point is used. */
export function calculateBracketRisk({ side, entry, quantity, takeProfit, stopLoss }) {
  const entryScaled = parseScaled(entry, 'Entry price')
  const quantityScaled = parseScaled(quantity, 'Quantity')
  if (entryScaled <= 0n || quantityScaled <= 0n) throw new Error('Entry price and quantity must be positive.')

  const isBuy = side === 'BUY'
  if (!isBuy && side !== 'SELL') throw new Error('Side must be BUY or SELL.')
  const stopScaled = stopLoss ? parseScaled(stopLoss, 'Stop loss') : null
  const targetScaled = takeProfit ? parseScaled(takeProfit, 'Take profit') : null
  const riskPerUnit = stopScaled === null ? null : (isBuy ? entryScaled - stopScaled : stopScaled - entryScaled)
  const rewardPerUnit = targetScaled === null ? null : (isBuy ? targetScaled - entryScaled : entryScaled - targetScaled)
  if (riskPerUnit !== null && riskPerUnit <= 0n) throw new Error('Stop loss must be below entry for BUY and above entry for SELL.')
  if (rewardPerUnit !== null && rewardPerUnit <= 0n) throw new Error('Take profit must be above entry for BUY and below entry for SELL.')

  const risk = riskPerUnit === null ? null : riskPerUnit * quantityScaled / PRICE_SCALE
  const reward = rewardPerUnit === null ? null : rewardPerUnit * quantityScaled / PRICE_SCALE
  const notional = entryScaled * quantityScaled / PRICE_SCALE
  const riskReward = risk !== null && reward !== null && risk > 0n
    ? `${reward * 100n / risk / 100n}.${String(reward * 100n / risk % 100n).padStart(2, '0')}`
    : null

  return {
    riskAmount: risk === null ? null : formatAmount(risk),
    targetReward: reward === null ? null : formatAmount(reward),
    notional: formatAmount(notional),
    riskReward,
    takeProfitDelta: rewardPerUnit === null ? null : formatAmount(rewardPerUnit),
    stopLossDelta: riskPerUnit === null ? null : formatAmount(riskPerUnit),
  }
}
