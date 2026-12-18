/**
 * Phase 8 F&O GEX / OI chart.
 *
 * Clean-room SVG visualisation (zero extra dependencies, crisp at every zoom)
 * with two aligned panels per strike: net dealer gamma exposure around a zero
 * line, and call vs put open interest stacked underneath. Colors come from the
 * shared theme tokens so light/dark switching needs no imperative chart code.
 */

import { useMemo } from "react";

import type { GexStrikePoint } from "../types/workspace";

export interface GexOiChartProps {
  points: GexStrikePoint[];
  /** Current underlying level, used only for the ATM marker fallback. */
  spot?: number;
  /** Strike identified by analytics as at-the-money. */
  atmStrike?: number;
}

const WIDTH = 640;
const HEIGHT = 268;
const PAD = { top: 16, right: 12, bottom: 28, left: 50 };
const GEX_HEIGHT = 134;
const OI_GAP = 18;

function formatStrike(strike: number): string {
  return strike.toLocaleString(undefined, { maximumFractionDigits: 2 });
}

export function GexOiChart({ points, spot, atmStrike }: GexOiChartProps) {
  const sorted = useMemo(
    () => [...points].sort((a, b) => a.strike - b.strike),
    [points],
  );

  const geometry = useMemo(() => {
    const innerWidth = WIDTH - PAD.left - PAD.right;
    const oiTop = PAD.top + GEX_HEIGHT + OI_GAP;
    const oiBase = HEIGHT - PAD.bottom;
    const oiHeight = Math.max(oiBase - oiTop, 8);
    const gexMid = PAD.top + GEX_HEIGHT / 2;
    const maxAbsGex = Math.max(1, ...sorted.map((point) => Math.abs(point.net_gex)));
    const maxOi = Math.max(
      1,
      ...sorted.map((point) => Math.max(0, point.call_oi) + Math.max(0, point.put_oi)),
    );
    const slot = sorted.length > 0 ? innerWidth / sorted.length : innerWidth;
    const barWidth = Math.max(2, Math.min(18, slot * 0.58));
    const labelEvery = Math.max(1, Math.ceil(sorted.length / 8));

    const bars = sorted.map((point, index) => {
      const centerX = PAD.left + slot * (index + 0.5);
      const gexHeight = (Math.abs(point.net_gex) / maxAbsGex) * (GEX_HEIGHT / 2 - 4);
      const gexY = point.net_gex >= 0 ? gexMid - gexHeight : gexMid;
      const callH = (Math.max(0, point.call_oi) / maxOi) * oiHeight;
      const putH = (Math.max(0, point.put_oi) / maxOi) * oiHeight;
      const callY = oiBase - callH;
      const putY = callY - putH;
      return {
        point,
        index,
        centerX,
        gexHeight,
        gexY,
        callH,
        putH,
        callY,
        putY,
        showLabel: index % labelEvery === 0 || index === sorted.length - 1,
      };
    });

    const targetStrike = atmStrike ?? spot;
    let atmX: number | null = null;
    if (targetStrike !== undefined && sorted.length > 0) {
      let closest = bars[0];
      for (const bar of bars) {
        if (
          Math.abs(bar.point.strike - targetStrike) <
          Math.abs(closest.point.strike - targetStrike)
        ) {
          closest = bar;
        }
      }
      atmX = closest.centerX;
    }

    return {
      bars,
      gexMid,
      oiTop,
      oiBase,
      barWidth,
      innerWidth,
      atmX,
    };
  }, [sorted, spot, atmStrike]);

  if (sorted.length === 0) {
    return (
      <div
        data-testid="gex-oi-chart-empty"
        className="flex h-40 items-center justify-center rounded-xl border border-dashed border-[var(--ql-border)] text-xs text-[var(--ql-muted)]"
      >
        No GEX / open-interest profile is available for this expiry.
      </div>
    );
  }

  return (
    <figure className="flex flex-col gap-2" data-testid="gex-oi-chart">
      <figcaption className="flex flex-wrap items-center justify-between gap-2">
        <span className="text-[10px] font-semibold uppercase tracking-[0.16em] text-[var(--ql-muted)]">
          Dealer GEX &amp; open interest by strike
        </span>
        <span className="flex flex-wrap items-center gap-3 text-[10px] text-[var(--ql-muted)]">
          <span className="inline-flex items-center gap-1">
            <span className="inline-block h-2.5 w-2.5 rounded-sm bg-[var(--ql-success)]" />
            +GEX
          </span>
          <span className="inline-flex items-center gap-1">
            <span className="inline-block h-2.5 w-2.5 rounded-sm bg-[var(--ql-danger)]" />
            −GEX
          </span>
          <span className="inline-flex items-center gap-1">
            <span className="inline-block h-2.5 w-2.5 rounded-sm bg-[var(--ql-accent)]" />
            Call OI
          </span>
          <span className="inline-flex items-center gap-1">
            <span className="inline-block h-2.5 w-2.5 rounded-sm bg-[var(--ql-amber)]" />
            Put OI
          </span>
        </span>
      </figcaption>

      <svg
        viewBox={`0 0 ${WIDTH} ${HEIGHT}`}
        role="img"
        aria-label="Net dealer gamma exposure and call / put open interest by strike"
        className="h-auto w-full overflow-visible"
      >
        {/* GEX zero line and panel split */}
        <line
          x1={PAD.left}
          x2={WIDTH - PAD.right}
          y1={geometry.gexMid}
          y2={geometry.gexMid}
          stroke="var(--ql-border-strong)"
          strokeWidth={1}
        />
        <line
          x1={PAD.left}
          x2={WIDTH - PAD.right}
          y1={geometry.oiBase}
          y2={geometry.oiBase}
          stroke="var(--ql-border)"
          strokeWidth={1}
        />

        {/* ATM reference */}
        {geometry.atmX !== null ? (
          <g>
            <line
              x1={geometry.atmX}
              x2={geometry.atmX}
              y1={PAD.top - 4}
              y2={geometry.oiBase}
              stroke="var(--ql-border-strong)"
              strokeWidth={1}
              strokeDasharray="4 4"
            />
            <text
              x={geometry.atmX}
              y={PAD.top - 6}
              textAnchor="middle"
              className="fill-[var(--ql-muted)] text-[9px] font-semibold"
            >
              ATM
            </text>
          </g>
        ) : null}

        {geometry.bars.map(({ point, centerX, gexHeight, gexY, callH, putH, callY, putY, showLabel }) => (
          <g key={point.strike} data-testid={`gex-bar-${point.strike}`}>
            <title>
              {`Strike ${formatStrike(point.strike)} · net GEX ${point.net_gex.toFixed(2)} · call OI ${point.call_oi.toLocaleString()} · put OI ${point.put_oi.toLocaleString()}`}
            </title>
            {/* Net GEX bar */}
            {gexHeight > 0 ? (
              <rect
                x={centerX - geometry.barWidth / 2}
                y={gexY}
                width={geometry.barWidth}
                height={gexHeight}
                rx={1.5}
                fill={point.net_gex >= 0 ? "var(--ql-success)" : "var(--ql-danger)"}
                opacity={0.88}
              />
            ) : null}
            {/* Stacked call (accent) + put (amber) OI bars */}
            {callH > 0 ? (
              <rect
                x={centerX - geometry.barWidth / 2}
                y={callY}
                width={geometry.barWidth}
                height={callH}
                rx={1}
                fill="var(--ql-accent)"
                opacity={0.8}
              />
            ) : null}
            {putH > 0 ? (
              <rect
                x={centerX - geometry.barWidth / 2}
                y={putY}
                width={geometry.barWidth}
                height={putH}
                rx={1}
                fill="var(--ql-amber)"
                opacity={0.8}
              />
            ) : null}
            {showLabel ? (
              <text
                x={centerX}
                y={HEIGHT - 9}
                textAnchor="middle"
                className="tabular-nums fill-[var(--ql-muted)] text-[9px]"
              >
                {formatStrike(point.strike)}
              </text>
            ) : null}
          </g>
        ))}
      </svg>
    </figure>
  );
}
