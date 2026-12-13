import type { OHLCVBar } from '@/lib/types'

export interface IndicatorPoint {
  time: number
  value: number
}

export function computeSMA(bars: OHLCVBar[], period: number): IndicatorPoint[] {
  if (bars.length < period || period <= 0) return []
  const points: IndicatorPoint[] = []
  let windowSum = 0

  for (let i = 0; i < bars.length; i += 1) {
    windowSum += bars[i].close
    if (i >= period) {
      windowSum -= bars[i - period].close
    }
    if (i >= period - 1) {
      points.push({
        time: bars[i].timestamp,
        value: Number((windowSum / period).toFixed(4)),
      })
    }
  }
  return points
}

export function computeEMA(bars: OHLCVBar[], period: number): IndicatorPoint[] {
  if (bars.length === 0 || period <= 0) return []
  const alpha = 2 / (period + 1)
  let ema = bars[0].close
  const points: IndicatorPoint[] = []

  for (let i = 0; i < bars.length; i += 1) {
    const close = bars[i].close
    ema = i === 0 ? close : close * alpha + ema * (1 - alpha)
    points.push({
      time: bars[i].timestamp,
      value: Number(ema.toFixed(4)),
    })
  }
  return points
}

export interface BollingerPoint {
  time: number
  upper: number
  lower: number
}

export function computeBollingerBands(
  bars: OHLCVBar[],
  period = 20,
  stdDev = 2,
): BollingerPoint[] {
  if (bars.length < period || period <= 0) return []
  const points: BollingerPoint[] = []

  for (let i = period - 1; i < bars.length; i += 1) {
    const slice = bars.slice(i - period + 1, i + 1)
    const mean = slice.reduce((acc, bar) => acc + bar.close, 0) / period
    const variance =
      slice.reduce((acc, bar) => acc + (bar.close - mean) ** 2, 0) / period
    const sigma = Math.sqrt(variance)
    points.push({
      time: bars[i].timestamp,
      upper: Number((mean + stdDev * sigma).toFixed(4)),
      lower: Number((mean - stdDev * sigma).toFixed(4)),
    })
  }
  return points
}

export function computeRSI(bars: OHLCVBar[], period = 14): IndicatorPoint[] {
  if (bars.length <= period || period <= 0) return []
  const points: IndicatorPoint[] = []
  let gains = 0
  let losses = 0

  for (let i = 1; i <= period; i += 1) {
    const delta = bars[i].close - bars[i - 1].close
    if (delta >= 0) gains += delta
    else losses += Math.abs(delta)
  }

  let avgGain = gains / period
  let avgLoss = losses / period
  const pushRsi = (time: number) => {
    const value = avgLoss === 0 ? 100 : 100 - 100 / (1 + avgGain / avgLoss)
    points.push({ time, value: Number(value.toFixed(2)) })
  }
  pushRsi(bars[period].timestamp)

  for (let i = period + 1; i < bars.length; i += 1) {
    const delta = bars[i].close - bars[i - 1].close
    const gain = delta > 0 ? delta : 0
    const loss = delta < 0 ? Math.abs(delta) : 0
    avgGain = (avgGain * (period - 1) + gain) / period
    avgLoss = (avgLoss * (period - 1) + loss) / period
    pushRsi(bars[i].timestamp)
  }
  return points
}

export function computeVWAP(bars: OHLCVBar[]): IndicatorPoint[] {
  if (bars.length === 0) return []
  let cumulativePV = 0
  let cumulativeVol = 0
  const points: IndicatorPoint[] = []

  for (const bar of bars) {
    const typical = (bar.high + bar.low + bar.close) / 3
    const vol = Math.max(0, bar.volume)
    cumulativePV += typical * vol
    cumulativeVol += vol
    const value = cumulativeVol > 0 ? cumulativePV / cumulativeVol : typical
    points.push({
      time: bar.timestamp,
      value: Number(value.toFixed(4)),
    })
  }
  return points
}
