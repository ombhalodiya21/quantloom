import type { CurvePoint, ExecutionMarker, OHLCVBar } from './types'

export type ReplaySpeed = 1 | 2 | 5 | 10 | 25

export const REPLAY_SPEEDS: readonly ReplaySpeed[]

export interface ReplayWindowSlice {
  visibleBars: OHLCVBar[]
  visibleMarkers: ExecutionMarker[]
  cursor: number
  currentBar: OHLCVBar | null
  currentTime: number
}

export interface ReplayTelemetry {
  cursor: number
  totalBars: number
  progressPct: number
  currentBar: OHLCVBar | null
  currentTime: number
  visibleSignals: number
  totalSignals: number
  latestSignal: ExecutionMarker | null
  positionBias: 'LONG' | 'SHORT' | 'FLAT'
  replayEquity: number | null
  replayReturnPct: number | null
}

export function normalizeReplayCursor(cursor: number, totalBars: number): number

export function sliceReplayWindow(
  sortedBars: OHLCVBar[],
  markers: ExecutionMarker[],
  cursor: number,
): ReplayWindowSlice

export function findNextSignalCursor(
  sortedBars: OHLCVBar[],
  markers: ExecutionMarker[],
  currentCursor: number,
): number

export function findPrevSignalCursor(
  sortedBars: OHLCVBar[],
  markers: ExecutionMarker[],
  currentCursor: number,
): number

export function computeReplayTelemetry(
  sortedBars: OHLCVBar[],
  markers: ExecutionMarker[],
  cursor: number,
  equityCurve?: CurvePoint[],
  initialCapital?: number | null,
): ReplayTelemetry
