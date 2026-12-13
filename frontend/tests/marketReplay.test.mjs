import test from 'node:test'
import assert from 'node:assert/strict'

import {
  computeReplayTelemetry,
  findNextSignalCursor,
  findPrevSignalCursor,
  normalizeReplayCursor,
  sliceReplayWindow,
} from '../src/lib/marketReplay.mjs'

const BARS = [
  { timestamp: 1000, open: 100, high: 102, low: 99, close: 101, volume: 10 },
  { timestamp: 2000, open: 101, high: 105, low: 100, close: 104, volume: 12 },
  { timestamp: 3000, open: 104, high: 106, low: 102, close: 103, volume: 9 },
  { timestamp: 4000, open: 103, high: 110, low: 103, close: 109, volume: 18 },
  { timestamp: 5000, open: 109, high: 112, low: 107, close: 108, volume: 15 },
]

const MARKERS = [
  { time: 2000, side: 'buy', text: 'BUY @ 104' },
  { time: 4000, side: 'sell', text: 'SELL @ 109' },
]

const CURVE = [
  { timestamp: 1000, value: 100000 },
  { timestamp: 2000, value: 100500 },
  { timestamp: 3000, value: 100250 },
  { timestamp: 4000, value: 102000 },
  { timestamp: 5000, value: 102000 },
]

test('normalizeReplayCursor clamps safely across bounds', () => {
  assert.equal(normalizeReplayCursor(0, 5), 1)
  assert.equal(normalizeReplayCursor(99, 5), 5)
  assert.equal(normalizeReplayCursor(3, 5), 3)
  assert.equal(normalizeReplayCursor(2, 0), 0)
})

test('sliceReplayWindow reveals bars and signals without future leak', () => {
  const step1 = sliceReplayWindow(BARS, MARKERS, 1)
  assert.equal(step1.visibleBars.length, 1)
  assert.equal(step1.visibleMarkers.length, 0)

  const step3 = sliceReplayWindow(BARS, MARKERS, 3)
  assert.equal(step3.visibleBars.length, 3)
  assert.equal(step3.visibleMarkers.length, 1)
  assert.equal(step3.visibleMarkers[0].side, 'buy')
})

test('signal jump forward and backward land on exact signal bars', () => {
  assert.equal(findNextSignalCursor(BARS, MARKERS, 1), 2)
  assert.equal(findNextSignalCursor(BARS, MARKERS, 2), 4)
  assert.equal(findNextSignalCursor(BARS, MARKERS, 4), 4)

  assert.equal(findPrevSignalCursor(BARS, MARKERS, 5), 4)
  assert.equal(findPrevSignalCursor(BARS, MARKERS, 4), 2)
  assert.equal(findPrevSignalCursor(BARS, MARKERS, 2), 2)
})

test('computeReplayTelemetry tracks equity, return, and bias accurately', () => {
  const t2 = computeReplayTelemetry(BARS, MARKERS, 2, CURVE, 100000)
  assert.equal(t2.positionBias, 'LONG')
  assert.equal(t2.visibleSignals, 1)
  assert.equal(t2.replayEquity, 100500)
  assert.ok(Math.abs(t2.replayReturnPct - 0.5) < 1e-9)

  const t4 = computeReplayTelemetry(BARS, MARKERS, 4, CURVE, 100000)
  assert.equal(t4.positionBias, 'FLAT')
  assert.equal(t4.visibleSignals, 2)
  assert.equal(t4.replayEquity, 102000)
  assert.ok(Math.abs(t4.replayReturnPct - 2.0) < 1e-9)
})
