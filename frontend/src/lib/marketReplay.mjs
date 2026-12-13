export const REPLAY_SPEEDS = [1, 2, 5, 10, 25]

/**
 * Clamp replay cursor (1-based visible bar count) cleanly within [1, totalBars].
 */
export function normalizeReplayCursor(cursor, totalBars) {
  if (!Number.isFinite(totalBars) || totalBars <= 0) return 0
  if (!Number.isFinite(cursor)) return totalBars
  return Math.max(1, Math.min(Math.trunc(cursor), totalBars))
}

/**
 * Slice sorted OHLCV bars and markers up to the current 1-based replay cursor.
 */
export function sliceReplayWindow(sortedBars, markers, cursor) {
  if (!Array.isArray(sortedBars) || sortedBars.length === 0) {
    return {
      visibleBars: [],
      visibleMarkers: [],
      cursor: 0,
      currentBar: null,
      currentTime: 0,
    }
  }
  const safeCursor = normalizeReplayCursor(cursor, sortedBars.length)
  const visibleBars = sortedBars.slice(0, safeCursor)
  const currentBar = visibleBars[visibleBars.length - 1] ?? null
  const currentTime = currentBar?.timestamp ?? 0
  const visibleMarkers = Array.isArray(markers)
    ? markers.filter((marker) => marker.time <= currentTime)
    : []

  return {
    visibleBars,
    visibleMarkers,
    cursor: safeCursor,
    currentBar,
    currentTime,
  }
}

/**
 * Find the next bar cursor containing a strategy signal strictly after current cursor.
 */
export function findNextSignalCursor(sortedBars, markers, currentCursor) {
  if (!Array.isArray(sortedBars) || sortedBars.length === 0 || !Array.isArray(markers)) {
    return currentCursor
  }
  const safeCursor = normalizeReplayCursor(currentCursor, sortedBars.length)
  const currentTime = sortedBars[safeCursor - 1]?.timestamp ?? 0
  const sortedMarkers = [...markers].sort((a, b) => a.time - b.time)
  const nextMarker = sortedMarkers.find((m) => m.time > currentTime)
  if (!nextMarker) return safeCursor

  const targetIdx = sortedBars.findIndex((bar) => bar.timestamp >= nextMarker.time)
  return targetIdx >= 0 ? targetIdx + 1 : sortedBars.length
}

/**
 * Find the previous bar cursor containing a strategy signal strictly before current cursor.
 */
export function findPrevSignalCursor(sortedBars, markers, currentCursor) {
  if (!Array.isArray(sortedBars) || sortedBars.length === 0 || !Array.isArray(markers)) {
    return currentCursor
  }
  const safeCursor = normalizeReplayCursor(currentCursor, sortedBars.length)
  const currentTime = sortedBars[safeCursor - 1]?.timestamp ?? 0
  const sortedMarkers = [...markers].sort((a, b) => a.time - b.time)
  const prevMarkers = sortedMarkers.filter((m) => m.time < currentTime)
  const prevMarker = prevMarkers[prevMarkers.length - 1]
  if (!prevMarker) return safeCursor

  const targetIdx = sortedBars.findIndex((bar) => bar.timestamp >= prevMarker.time)
  return targetIdx >= 0 ? targetIdx + 1 : 1
}

/**
 * Compute synchronized replay PnL / position cursor telemetry for the status strip.
 */
export function computeReplayTelemetry(
  sortedBars,
  markers,
  cursor,
  equityCurve = [],
  initialCapital = null,
) {
  const { visibleBars, visibleMarkers, cursor: safeCursor, currentBar, currentTime } =
    sliceReplayWindow(sortedBars, markers, cursor)

  const totalBars = sortedBars.length
  const totalSignals = Array.isArray(markers) ? markers.length : 0
  const sortedVisibleMarkers = [...visibleMarkers].sort((a, b) => a.time - b.time)
  const latestSignal = sortedVisibleMarkers[sortedVisibleMarkers.length - 1] ?? null

  let netUnits = 0
  for (const m of sortedVisibleMarkers) {
    netUnits += m.side === 'buy' ? 1 : -1
  }
  const positionBias = netUnits > 0 ? 'LONG' : netUnits < 0 ? 'SHORT' : 'FLAT'

  let replayEquity = null
  if (Array.isArray(equityCurve) && equityCurve.length > 0 && currentTime > 0) {
    let matched = equityCurve[0]
    for (const pt of equityCurve) {
      if (pt.timestamp <= currentTime) matched = pt
      else break
    }
    if (matched && Number.isFinite(matched.value)) {
      replayEquity = matched.value
    }
  }

  let replayReturnPct = null
  const firstClose = visibleBars[0]?.close ?? null
  if (replayEquity !== null && Number.isFinite(initialCapital) && initialCapital > 0) {
    replayReturnPct = ((replayEquity - initialCapital) / initialCapital) * 100
  } else if (currentBar && firstClose && firstClose > 0) {
    replayReturnPct = ((currentBar.close - firstClose) / firstClose) * 100
  }

  return {
    cursor: safeCursor,
    totalBars,
    progressPct: totalBars > 0 ? Math.round((safeCursor / totalBars) * 100) : 0,
    currentBar,
    currentTime,
    visibleSignals: sortedVisibleMarkers.length,
    totalSignals,
    latestSignal,
    positionBias,
    replayEquity,
    replayReturnPct,
  }
}
