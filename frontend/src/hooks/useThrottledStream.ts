'use client'

import { useEffect, useRef, useState } from 'react'
import { getAssetPrecision } from '@/lib/formatters'

/**
 * Batch high-frequency chart/tick values on animation frames (~16ms) so bursty
 * WebSocket messages never trigger redundant React renders within the same frame.
 */
export function useRafThrottledValue<T>(value: T): T {
  const [throttled, setThrottled] = useState<T>(value)
  const latestRef = useRef<T>(value)
  const frameRef = useRef<number | null>(null)

  useEffect(() => {
    latestRef.current = value
    if (frameRef.current !== null) return undefined
    frameRef.current = window.requestAnimationFrame(() => {
      frameRef.current = null
      setThrottled(latestRef.current)
    })
    return () => {
      if (frameRef.current !== null) {
        window.cancelAnimationFrame(frameRef.current)
        frameRef.current = null
      }
    }
  }, [value])

  return throttled
}

/**
 * Batch high-frequency DOM updates (OrderBook depth ladders, Tape, Blotters)
 * on a calm 100ms-250ms cadence to eliminate visual jitter during tick bursts.
 */
export function useBatchedStreamState<T>(value: T, intervalMs = 150): T {
  const clampedMs = Math.max(100, Math.min(250, intervalMs))
  const [batched, setBatched] = useState<T>(value)
  const latestRef = useRef<T>(value)
  const timerRef = useRef<number | null>(null)

  useEffect(() => {
    latestRef.current = value
    if (timerRef.current !== null) return undefined
    timerRef.current = window.setTimeout(() => {
      timerRef.current = null
      setBatched(latestRef.current)
    }, clampedMs)
    return () => {
      if (timerRef.current !== null) {
        window.clearTimeout(timerRef.current)
        timerRef.current = null
      }
    }
  }, [value, clampedMs])

  return batched
}

export interface FeedStalenessResult {
  isStale: boolean
  thresholdMs: number
  ageSeconds: number | null
  reason: string | null
}

function isIstMarketOpenNow(nowMs: number): boolean {
  const date = new Date(nowMs)
  const parts = new Intl.DateTimeFormat('en-GB', {
    timeZone: 'Asia/Kolkata',
    weekday: 'short',
    hour: '2-digit',
    minute: '2-digit',
    hour12: false,
  }).formatToParts(date)
  const weekday = parts.find((p) => p.type === 'weekday')?.value ?? ''
  if (weekday === 'Sat' || weekday === 'Sun') return false
  const hour = Number(parts.find((p) => p.type === 'hour')?.value ?? '0')
  const minute = Number(parts.find((p) => p.type === 'minute')?.value ?? '0')
  const totalMins = hour * 60 + minute
  return totalMins >= 9 * 60 + 15 && totalMins <= 15 * 60 + 30
}

/**
 * Check real-time feed staleness:
 * - >5s for 24/7 Binance crypto pairs
 * - >10s for Kotak Neo / NSE during IST market hours
 */
export function evaluateFeedStaleness(
  symbol: string,
  lastTickReceivedAtMs: number | null,
  wsStatus: 'connecting' | 'connected' | 'reconnecting',
  nowMs: number,
): FeedStalenessResult {
  const { exchangeTz } = getAssetPrecision(symbol)
  const thresholdMs = exchangeTz === 'IST' ? 10_000 : 5_000

  if (wsStatus === 'reconnecting') {
    return {
      isStale: true,
      thresholdMs,
      ageSeconds: lastTickReceivedAtMs ? Math.max(0, Math.round((nowMs - lastTickReceivedAtMs) / 1000)) : null,
      reason: 'WebSocket stream reconnecting — live quotes paused.',
    }
  }

  if (exchangeTz === 'IST' && !isIstMarketOpenNow(nowMs)) {
    return { isStale: false, thresholdMs, ageSeconds: null, reason: null }
  }

  if (lastTickReceivedAtMs === null) {
    return {
      isStale: wsStatus !== 'connected',
      thresholdMs,
      ageSeconds: null,
      reason: wsStatus === 'connected' ? null : 'Awaiting fresh quote tick.',
    }
  }

  const ageMs = Math.max(0, nowMs - lastTickReceivedAtMs)
  const isStale = ageMs > thresholdMs
  return {
    isStale,
    thresholdMs,
    ageSeconds: Math.round(ageMs / 1000),
    reason: isStale
      ? `No fresh tick for ${Math.round(ageMs / 1000)}s (limit ${thresholdMs / 1000}s).`
      : null,
  }
}
