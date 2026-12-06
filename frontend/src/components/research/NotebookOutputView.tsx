'use client'

import { useEffect, useRef } from 'react'
import {
  CandlestickSeries,
  ColorType,
  LineSeries,
  createChart,
  type UTCTimestamp,
} from 'lightweight-charts'
import { useTheme } from '@/components/ThemeProvider'
import type { NotebookChartOutput, NotebookOutput } from '@/lib/types'

const LINE_VARS = ['--accent-blue', '--accent-emerald', '--accent-amber', '--accent-cyan'] as const

function readCssVar(name: string, fallback: string): string {
  if (typeof window === 'undefined') return fallback
  const val = getComputedStyle(document.documentElement).getPropertyValue(name).trim()
  return val || fallback
}

function NotebookChartRenderer({ output }: { output: NotebookChartOutput }) {
  const { theme } = useTheme()
  const hostRef = useRef<HTMLDivElement | null>(null)

  useEffect(() => {
    const host = hostRef.current
    if (!host) return

    const surface = readCssVar('--bg-surface', theme === 'dark' ? '#101318' : '#FFFFFF')
    const muted = readCssVar('--text-muted', theme === 'dark' ? '#8A94A6' : '#475569')
    const border = readCssVar('--border-subtle', theme === 'dark' ? '#1E242D' : '#DCE2EA')

    const chart = createChart(host, {
      layout: { background: { type: ColorType.Solid, color: surface }, textColor: muted },
      grid: { vertLines: { color: border }, horzLines: { color: border } },
      width: host.clientWidth,
      height: 240,
      timeScale: { borderColor: border, timeVisible: true },
      rightPriceScale: { borderColor: border },
    })

    if (output.chart_type === 'candlestick' && output.candles?.length) {
      const upColor = readCssVar('--accent-emerald', '#10B981')
      const downColor = readCssVar('--accent-crimson', '#EF4444')
      const series = chart.addSeries(CandlestickSeries, {
        upColor,
        downColor,
        borderVisible: false,
        wickUpColor: upColor,
        wickDownColor: downColor,
      })
      series.setData(
        output.candles.map((c) => ({
          time: c.time as UTCTimestamp,
          open: c.open,
          high: c.high,
          low: c.low,
          close: c.close,
        })),
      )
    } else if (output.series?.length) {
      output.series.forEach((line, idx) => {
        const color = readCssVar(LINE_VARS[idx % LINE_VARS.length], '#3B82F6')
        const series = chart.addSeries(LineSeries, { color, lineWidth: 2, title: line.name })
        series.setData(
          line.points.map((pt) => ({
            time: pt.time as UTCTimestamp,
            value: pt.value,
          })),
        )
      })
    }

    chart.timeScale().fitContent()
    const observer = new ResizeObserver(() => {
      if (host) chart.applyOptions({ width: host.clientWidth })
    })
    observer.observe(host)

    return () => {
      observer.disconnect()
      chart.remove()
    }
  }, [output, theme])

  return (
    <div className="rounded-md border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-3">
      <div className="mb-2 flex items-center justify-between text-[11px]">
        <span className="font-semibold text-[var(--text-primary)]">{output.title}</span>
        {output.series && (
          <div className="flex flex-wrap gap-2 font-mono text-[10px]">
            {output.series.map((s, i) => (
              <span key={s.name} className="inline-flex items-center gap-1">
                <span
                  className="h-2 w-2 rounded-full"
                  style={{ backgroundColor: `var(${LINE_VARS[i % LINE_VARS.length]})` }}
                />
                {s.name}
              </span>
            ))}
          </div>
        )}
      </div>
      <div ref={hostRef} className="w-full" />
    </div>
  )
}

export function NotebookOutputView({ outputs }: { outputs: NotebookOutput[] }) {
  if (!outputs || outputs.length === 0) return null

  return (
    <div className="space-y-2.5 border-t border-[var(--border-subtle)] bg-[var(--bg-canvas)] p-3">
      {outputs.map((out, idx) => {
        if (out.output_type === 'stream' || out.output_type === 'text') {
          return (
            <pre
              key={idx}
              className="overflow-x-auto rounded border border-[var(--border-subtle)] bg-[var(--bg-surface)] px-3 py-2 font-mono text-xs text-[var(--text-primary)]"
            >
              {out.text}
            </pre>
          )
        }
        if (out.output_type === 'error') {
          return (
            <pre
              key={idx}
              className="overflow-x-auto rounded border border-[var(--accent-crimson)] bg-[color-mix(in_srgb,var(--accent-crimson)_10%,transparent)] px-3 py-2 font-mono text-xs text-[var(--accent-crimson)]"
            >
              {out.text}
            </pre>
          )
        }
        if (out.output_type === 'image_png') {
          return (
            <div
              key={idx}
              className="overflow-x-auto rounded border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-2"
            >
              {/* eslint-disable-next-line @next/next/no-img-element */}
              <img
                src={`data:image/png;base64,${out.data}`}
                alt="Notebook plot output"
                className="max-h-96 rounded"
              />
            </div>
          )
        }
        if (out.output_type === 'chart_json') {
          return <NotebookChartRenderer key={idx} output={out} />
        }
        if (out.output_type === 'dataframe') {
          return (
            <div
              key={idx}
              className="overflow-hidden rounded border border-[var(--border-subtle)] bg-[var(--bg-surface)]"
            >
              <div className="overflow-x-auto">
                <table className="w-full border-collapse text-left font-mono text-[11px] tabular-nums">
                  <thead className="border-b border-[var(--border-subtle)] bg-[var(--bg-elevated)] text-[var(--text-muted)]">
                    <tr>
                      {out.columns.map((col) => (
                        <th key={col} className="px-2.5 py-1.5 font-semibold">
                          {col}
                        </th>
                      ))}
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-[var(--border-subtle)]">
                    {out.rows.map((row, rIdx) => (
                      <tr key={rIdx} className="hover:bg-[var(--bg-elevated)]">
                        {row.map((cell, cIdx) => (
                          <td key={cIdx} className="px-2.5 py-1 text-[var(--text-primary)]">
                            {cell === null ? 'NaN' : String(cell)}
                          </td>
                        ))}
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
              <div className="border-t border-[var(--border-subtle)] bg-[var(--bg-elevated)] px-2.5 py-1 font-mono text-[10px] tabular-nums text-[var(--text-muted)]">
                {out.shape[0]} rows × {out.shape[1]} columns
              </div>
            </div>
          )
        }
        return null
      })}
    </div>
  )
}
