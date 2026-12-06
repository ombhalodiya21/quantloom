import assert from 'node:assert/strict'
import test from 'node:test'
import { calculateBracketRisk } from '../src/lib/bracketRisk.mjs'

test('calculates BUY OCO risk, reward, and notional with exact decimal strings', () => {
  assert.deepEqual(calculateBracketRisk({
    side: 'BUY', entry: '100.10', quantity: '2.5', takeProfit: '120.10', stopLoss: '90.10',
  }), { riskAmount: '25', targetReward: '50', notional: '250.25', riskReward: '2.00', takeProfitDelta: '20', stopLossDelta: '10' })
})

test('calculates mirrored SELL OCO risk and reward', () => {
  assert.deepEqual(calculateBracketRisk({
    side: 'SELL', entry: '100', quantity: '2', takeProfit: '80', stopLoss: '110',
  }), { riskAmount: '20', targetReward: '40', notional: '200', riskReward: '2.00', takeProfitDelta: '20', stopLossDelta: '10' })
})

test('rejects stop and target prices on the wrong side of entry', () => {
  assert.throws(() => calculateBracketRisk({ side: 'BUY', entry: '100', quantity: '1', stopLoss: '101' }), /Stop loss/)
  assert.throws(() => calculateBracketRisk({ side: 'SELL', entry: '100', quantity: '1', takeProfit: '101' }), /Take profit/)
})
