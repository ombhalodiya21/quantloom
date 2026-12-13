'use client'

import {
  ChevronLeft,
  ChevronRight,
  FastForward,
  Pause,
  Play,
  RotateCcw,
  SkipBack,
  SkipForward,
  X,
} from 'lucide-react'
import { REPLAY_SPEEDS, type ReplaySpeed, type ReplayTelemetry } from '@/lib/marketReplay.mjs'

interface MarketReplayToolbarProps {
  playing: boolean
  speed: ReplaySpeed
  telemetry: ReplayTelemetry
  symbol: string
  hasPrevSignal: boolean
  hasNextSignal: boolean
  onTogglePlay: () => void
  onStepBack: () => void
  onStepForward: () => void
  onPrevSignal: () => void
  onNextSignal: () => void
  onResetStart: () => void
  onScrub: (nextCursor: number) => void
  onSpeedChange: (nextSpeed: ReplaySpeed) => void
  onExit: () => void
}

function formatReplayTimestamp(ts: number): string {
  if (!ts || !Number.isFinite(ts)) return '--'
  const date = new Date(ts * 1000)
  return date.toISOString().replace('T', ' ').slice(0, 16)
}

export function MarketReplayToolbar({
  playing,
  speed,
  telemetry,
  symbol,
  hasPrevSignal,
  hasNextSignal,
  onTogglePlay,
  onStepBack,
  onStepForward,
  onPrevSignal,
  onNextSignal,
  onResetStart,
  onScrub,
  onSpeedChange,
  onExit,
}: MarketReplayToolbarProps) {
  const decimals =
    telemetry.currentBar && telemetry.currentBar.close < 10 ? 4 : 2
  const biasTone =
    telemetry.positionBias === 'LONG'
      ? 'border-[color-mix(in_srgb,var(--accent-emerald)_45%,transparent)] bg-[color-mix(in_srgb,var(--accent-emerald)_14%,transparent)] text-[var(--accent-emerald)]'
      : telemetry.positionBias === 'SHORT'
        ? 'border-[color-mix(in_srgb,var(--accent-crimson)_45%,transparent)] bg-[color-mix(in_srgb,var(--accent-crimson)_14%,transparent)] text-[var(--accent-crimson)]'
        : 'border-[var(--border-subtle)] bg-[var(--bg-canvas)] text-[var(--text-muted)]'

  return (
    <div
      data-testid="market-replay-toolbar"
      className="flex flex-col gap-1.5 border-b border-[var(--ql-border)] bg-[var(--ql-surface)] px-3 py-2 text-[11px]"
    >
      <div className="flex flex-wrap items-center justify-between gap-2">
        {/* Playback Controls */}
        <div className="flex flex-wrap items-center gap-1">
          <span className="mr-1 rounded border border-[color-mix(in_srgb,var(--accent-blue)_45%,transparent)] bg-[color-mix(in_srgb,var(--accent-blue)_14%,transparent)] px-1.5 py-0.5 font-mono text-[10px] font-semibold uppercase tracking-wider text-[var(--accent-blue)]">
            Replay
          </span>
          <button
            type="button"
            onClick={onResetStart}
            aria-label="Reset replay to start"
            title="Reset to first bar"
            className="inline-flex items-center justify-center rounded border border-[var(--ql-border)] bg-[var(--ql-bg)] p-1 text-[var(--ql-muted)] transition hover:text-[var(--ql-text)]"
          >
            <RotateCcw className="h-3.5 w-3.5" />
          </button>
          <button
            type="button"
            onClick={onPrevSignal}
            disabled={!hasPrevSignal}
            aria-label="Previous signal"
            title="Jump to previous signal"
            className="inline-flex items-center justify-center rounded border border-[var(--ql-border)] bg-[var(--ql-bg)] p-1 text-[var(--ql-muted)] transition hover:text-[var(--ql-text)] disabled:cursor-not-allowed disabled:opacity-40"
          >
            <SkipBack className="h-3.5 w-3.5" />
          </button>
          <button
            type="button"
            onClick={onStepBack}
            disabled={telemetry.cursor <= 1}
            aria-label="Step back 1 bar"
            title="Step back 1 bar"
            className="inline-flex items-center justify-center rounded border border-[var(--ql-border)] bg-[var(--ql-bg)] p-1 text-[var(--ql-muted)] transition hover:text-[var(--ql-text)] disabled:cursor-not-allowed disabled:opacity-40"
          >
            <ChevronLeft className="h-3.5 w-3.5" />
          </button>
          <button
            type="button"
            onClick={onTogglePlay}
            aria-label={playing ? 'Pause replay' : 'Play replay'}
            className="inline-flex items-center gap-1 rounded bg-[var(--accent-blue)] px-2 py-1 font-mono text-[11px] font-semibold text-[var(--text-on-accent)] transition hover:brightness-110"
          >
            {playing ? <Pause className="h-3 w-3" /> : <Play className="h-3 w-3" />}
            <span>{playing ? 'Pause' : 'Play'}</span>
          </button>
          <button
            type="button"
            onClick={onStepForward}
            disabled={telemetry.cursor >= telemetry.totalBars}
            aria-label="Step forward 1 bar"
            title="Step forward 1 bar"
            className="inline-flex items-center justify-center rounded border border-[var(--ql-border)] bg-[var(--ql-bg)] p-1 text-[var(--ql-muted)] transition hover:text-[var(--ql-text)] disabled:cursor-not-allowed disabled:opacity-40"
          >
            <ChevronRight className="h-3.5 w-3.5" />
          </button>
          <button
            type="button"
            onClick={onNextSignal}
            disabled={!hasNextSignal}
            aria-label="Next signal"
            title="Jump to next signal"
            className="inline-flex items-center gap-1 rounded border border-[var(--ql-border)] bg-[var(--ql-bg)] px-1.5 py-1 font-mono text-[10px] text-[var(--ql-text)] transition hover:border-[var(--accent-blue)] disabled:cursor-not-allowed disabled:opacity-40"
          >
            <SkipForward className="h-3 w-3" />
            <span className="hidden sm:inline">Signal</span>
          </button>
        </div>

        {/* Speed Selector */}
        <div className="flex items-center gap-1.5">
          <span className="hidden items-center gap-1 font-mono text-[10px] text-[var(--ql-muted)] md:inline-flex">
            <FastForward className="h-3 w-3" /> Speed
          </span>
          <div className="inline-flex items-center rounded border border-[var(--ql-border)] bg-[var(--ql-bg)] p-0.5 font-mono text-[10px] tabular-nums">
            {REPLAY_SPEEDS.map((option) => (
              <button
                key={option}
                type="button"
                onClick={() => onSpeedChange(option)}
                className={`rounded px-1.5 py-0.5 transition ${
                  speed === option
                    ? 'bg-[var(--accent-blue)] text-[var(--text-on-accent)]'
                    : 'text-[var(--ql-muted)] hover:text-[var(--ql-text)]'
                }`}
              >
                {option}x
              </button>
            ))}
          </div>
          <button
            type="button"
            onClick={onExit}
            aria-label="Exit market replay"
            className="inline-flex items-center gap-1 rounded border border-[var(--ql-border)] bg-[var(--ql-bg)] px-1.5 py-1 font-mono text-[10px] text-[var(--ql-muted)] transition hover:text-[var(--ql-text)]"
          >
            <X className="h-3 w-3" />
            <span>Exit</span>
          </button>
        </div>
      </div>

      {/* Synchronized Scrubber & Cursor Telemetry Strip */}
      <div className="flex flex-wrap items-center gap-3 font-mono text-[11px] tabular-nums">
        <input
          type="range"
          aria-label="Market replay timeline"
          min={1}
          max={Math.max(1, telemetry.totalBars)}
          value={Math.max(1, telemetry.cursor)}
          onChange={(e) => onScrub(Number(e.target.value))}
          className="h-1.5 min-w-[140px] flex-1 cursor-pointer accent-[var(--accent-blue)]"
        />
        <span className="text-[var(--ql-text)]">
          Bar {telemetry.cursor}/{telemetry.totalBars}
        </span>
        <span className="text-[var(--ql-muted)]">
          {formatReplayTimestamp(telemetry.currentTime)} UTC
        </span>
        {telemetry.currentBar && (
          <span className="text-[var(--ql-text)]">
            {symbol} {telemetry.currentBar.close.toFixed(decimals)}
          </span>
        )}
        <span className={`rounded border px-1.5 py-0.5 text-[10px] font-semibold ${biasTone}`}>
          {telemetry.positionBias}
        </span>
        {telemetry.replayEquity !== null && (
          <span className="text-[var(--ql-text)]">
            Eq {telemetry.replayEquity.toLocaleString(undefined, { maximumFractionDigits: 2 })}
          </span>
        )}
        {telemetry.replayReturnPct !== null && (
          <span
            className={
              telemetry.replayReturnPct >= 0
                ? 'text-[var(--accent-emerald)]'
                : 'text-[var(--accent-crimson)]'
            }
          >
            {telemetry.replayReturnPct >= 0 ? '+' : ''}
            {telemetry.replayReturnPct.toFixed(2)}%
          </span>
        )}
        <span className="text-[var(--ql-muted)]">
          Signals {telemetry.visibleSignals}/{telemetry.totalSignals}
        </span>
      </div>
    </div>
  )
}
