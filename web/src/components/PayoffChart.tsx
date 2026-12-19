/**
 * Pure-SVG multi-leg strategy payoff chart.
 *
 * Zero extra dependencies: draws the expiry P&L curve with emerald/rose area
 * fills above and below zero, the What-If T+0 P&L dashed curve, breakeven and
 * structural reference markers, and a pointer hover crosshair tooltip. Colors
 * come from the shared design tokens so light and dark parity is automatic.
 */

import { useId, useMemo, useState } from "react";

import type { PayoffSimulationResult } from "../types/workspace";

export interface PayoffChartProps {
  result: PayoffSimulationResult | null;
  /** Active chain spot fallback when the result is unavailable. */
  spot?: number;
  callWall?: number | null;
  putWall?: number | null;
}

const WIDTH = 760;
const HEIGHT = 342;
const PAD = { top: 34, right: 18, bottom: 34, left: 72 };

function formatAxis(value: number): string {
  const abs = Math.abs(value);
  if (abs >= 1_000_000) return `${(value / 1_000_000).toFixed(2)}M`;
  if (abs >= 1_000) return `${(value / 1_000).toFixed(1)}K`;
  return value.toFixed(abs >= 100 ? 0 : 1);
}

function formatSpot(value: number): string {
  return value.toLocaleString(undefined, {
    minimumFractionDigits: 2,
    maximumFractionDigits: 2,
  });
}

function formatSignedPnl(value: number): string {
  if (!Number.isFinite(value)) return "—";
  const formatted = Math.abs(value).toLocaleString(undefined, {
    minimumFractionDigits: 2,
    maximumFractionDigits: 2,
  });
  if (value > 0) return `+₹${formatted}`;
  if (value < 0) return `−₹${formatted}`;
  return `₹${formatted}`;
}

export function PayoffChart({
  result,
  spot,
  callWall,
  putWall,
}: PayoffChartProps) {
  const rawId = useId();
  const idPrefix = `payoff-${rawId.replace(/[^a-zA-Z0-9_-]/g, "")}`;
  const aboveClipId = `${idPrefix}-above`;
  const belowClipId = `${idPrefix}-below`;
  const gradientId = `${idPrefix}-bg`;
  const [hoverIndex, setHoverIndex] = useState<number | null>(null);

  const grid = result?.grid ?? [];
  const baseSpot = spot ?? result?.spot ?? 0;

  const geometry = useMemo(() => {
    if (grid.length === 0) return null;

    const xMin = grid[0].spot;
    const xMax = grid[grid.length - 1].spot;
    let yMin = 0;
    let yMax = 0;
    for (const point of grid) {
      yMin = Math.min(yMin, point.expiry_pnl, point.t_plus_pnl);
      yMax = Math.max(yMax, point.expiry_pnl, point.t_plus_pnl);
    }
    const yRange = Math.max(yMax - yMin, 1);
    const yPad = yRange * 0.1;
    yMin -= yPad;
    yMax += yPad;
    if (yMin > 0) yMin = 0;
    if (yMax < 0) yMax = 0;

    const innerWidth = WIDTH - PAD.left - PAD.right;
    const innerHeight = HEIGHT - PAD.top - PAD.bottom;
    const xSpan = Math.max(xMax - xMin, 1e-9);
    const ySpan = Math.max(yMax - yMin, 1e-9);

    const xScale = (value: number) =>
      PAD.left + ((value - xMin) / xSpan) * innerWidth;
    const yScale = (value: number) =>
      PAD.top + ((yMax - value) / ySpan) * innerHeight;

    const pathFor = (selector: (point: (typeof grid)[number]) => number) =>
      grid
        .map((point, index) => {
          const x = xScale(point.spot);
          const y = yScale(selector(point));
          return `${index === 0 ? "M" : "L"}${x.toFixed(2)},${y.toFixed(2)}`;
        })
        .join(" ");

    const expiryLine = pathFor((point) => point.expiry_pnl);
    const tPlusLine = pathFor((point) => point.t_plus_pnl);
    const zeroY = yScale(0);
    const firstX = xScale(grid[0].spot);
    const lastX = xScale(grid[grid.length - 1].spot);
    const expiryArea = `${expiryLine} L${lastX.toFixed(2)},${zeroY.toFixed(2)} L${firstX.toFixed(2)},${zeroY.toFixed(2)} Z`;

    const xTicks = Array.from({ length: 5 }, (_, index) => {
      const ratio = index / 4;
      return { value: xMin + ratio * xSpan, x: PAD.left + ratio * innerWidth };
    });
    const yTicks = Array.from({ length: 5 }, (_, index) => {
      const ratio = index / 4;
      const value = yMax - ratio * ySpan;
      return { value, y: PAD.top + ratio * innerHeight };
    });

    return {
      xMin,
      xMax,
      yMin,
      yMax,
      innerWidth,
      innerHeight,
      xScale,
      yScale,
      expiryLine,
      tPlusLine,
      expiryArea,
      zeroY,
      xTicks,
      yTicks,
    };
  }, [grid]);

  if (!result || !geometry || grid.length === 0) {
    return (
      <div
        data-testid="payoff-chart-empty"
        className="flex h-48 items-center justify-center rounded-xl border border-dashed border-[var(--ql-border)] bg-[var(--ql-surface-muted)] px-4 text-center text-xs text-[var(--ql-muted)]"
      >
        Add or select a strategy leg to simulate the payoff curve.
      </div>
    );
  }

  const { xMin, xMax, xScale, yScale, expiryLine, tPlusLine, expiryArea, zeroY } =
    geometry;
  const plotBottom = HEIGHT - PAD.bottom;

  const referenceMarkers: Array<{
    key: string;
    value: number;
    label: string;
    color: string;
    dashed?: boolean;
  }> = [];
  if (baseSpot > 0) {
    referenceMarkers.push({
      key: "spot",
      value: baseSpot,
      label: `Spot ${formatAxis(baseSpot)}`,
      color: "var(--ql-fg)",
    });
  }
  if (
    result.shifted_spot > 0 &&
    Math.abs(result.shifted_spot - baseSpot) > Math.max(1e-6, baseSpot * 1e-6)
  ) {
    referenceMarkers.push({
      key: "target",
      value: result.shifted_spot,
      label: `Target ${formatAxis(result.shifted_spot)}`,
      color: "var(--ql-amber)",
    });
  }
  result.breakevens.forEach((value, index) => {
    referenceMarkers.push({
      key: `breakeven-${index}`,
      value,
      label: `BE ${formatAxis(value)}`,
      color: "var(--ql-accent)",
    });
  });
  const resolvedCallWall = callWall ?? result.call_wall ?? null;
  const resolvedPutWall = putWall ?? result.put_wall ?? null;
  if (resolvedCallWall !== null && resolvedCallWall > 0) {
    referenceMarkers.push({
      key: "call-wall",
      value: resolvedCallWall,
      label: `Call Wall ${formatAxis(resolvedCallWall)}`,
      color: "var(--ql-danger)",
    });
  }
  if (resolvedPutWall !== null && resolvedPutWall > 0) {
    referenceMarkers.push({
      key: "put-wall",
      value: resolvedPutWall,
      label: `Put Wall ${formatAxis(resolvedPutWall)}`,
      color: "var(--ql-success)",
    });
  }

  const hovered = hoverIndex !== null ? grid[hoverIndex] : null;
  const hoverX = hovered ? xScale(hovered.spot) : 0;
  const hoverLeftPct = Math.min(88, Math.max(12, (hoverX / WIDTH) * 100));
  const movePct =
    hovered && baseSpot > 0 ? ((hovered.spot - baseSpot) / baseSpot) * 100 : 0;

  const handlePointerMove = (event: React.PointerEvent<SVGSVGElement>) => {
    const bounds = event.currentTarget.getBoundingClientRect();
    if (bounds.width <= 0) return;
    const ratio = Math.min(
      1,
      Math.max(0, (event.clientX - bounds.left) / bounds.width),
    );
    const targetX = xMin + ratio * (xMax - xMin);
    let nearestIndex = 0;
    let nearestDistance = Number.POSITIVE_INFINITY;
    for (let index = 0; index < grid.length; index += 1) {
      const distance = Math.abs(grid[index].spot - targetX);
      if (distance < nearestDistance) {
        nearestDistance = distance;
        nearestIndex = index;
      }
    }
    setHoverIndex(nearestIndex);
  };

  return (
    <figure className="flex flex-col gap-2" data-testid="payoff-chart">
      <figcaption className="flex flex-wrap items-center justify-between gap-2">
        <span className="text-[10px] font-semibold uppercase tracking-[0.16em] text-[var(--ql-muted)]">
          Multi-leg payoff · expiry vs What-If T+0
        </span>
        <span className="flex flex-wrap items-center gap-3 text-[10px] text-[var(--ql-muted)]">
          <span className="inline-flex items-center gap-1.5">
            <span className="inline-block h-0.5 w-5 bg-[var(--ql-fg)]" />
            Expiry P&amp;L
          </span>
          <span className="inline-flex items-center gap-1.5">
            <span className="inline-block w-5 border-t-2 border-dashed border-[var(--ql-accent-violet)]" />
            What-If T+0
          </span>
        </span>
      </figcaption>

      <div className="relative">
        <svg
          viewBox={`0 0 ${WIDTH} ${HEIGHT}`}
          role="img"
          aria-label="Multi-leg strategy payoff chart showing expiry and What-If T+0 P&L"
          className="h-auto w-full touch-none select-none overflow-visible"
          onPointerMove={handlePointerMove}
          onPointerLeave={() => setHoverIndex(null)}
        >
          <defs>
            <clipPath id={aboveClipId}>
              <rect
                x={PAD.left}
                y={PAD.top}
                width={geometry.innerWidth}
                height={Math.max(0, zeroY - PAD.top)}
              />
            </clipPath>
            <clipPath id={belowClipId}>
              <rect
                x={PAD.left}
                y={zeroY}
                width={geometry.innerWidth}
                height={Math.max(0, plotBottom - zeroY)}
              />
            </clipPath>
            <linearGradient id={gradientId} x1="0" x2="0" y1="0" y2="1">
              <stop offset="0%" stopColor="var(--ql-surface-muted)" stopOpacity="0.35" />
              <stop offset="100%" stopColor="var(--ql-surface-muted)" stopOpacity="0" />
            </linearGradient>
          </defs>

          <rect
            x={PAD.left}
            y={PAD.top}
            width={geometry.innerWidth}
            height={geometry.innerHeight}
            fill={`url(#${gradientId})`}
            stroke="var(--ql-border)"
            strokeWidth={1}
          />

          {/* Grid lines and axes */}
          {geometry.yTicks.map((tick) => (
            <g key={`y-${tick.value}`}>
              <line
                x1={PAD.left}
                x2={WIDTH - PAD.right}
                y1={tick.y}
                y2={tick.y}
                stroke="var(--ql-border)"
                strokeWidth={0.6}
                opacity={0.75}
              />
              <text
                x={PAD.left - 8}
                y={tick.y + 3}
                textAnchor="end"
                className="tabular-nums fill-[var(--ql-muted)] text-[9px]"
              >
                {formatAxis(tick.value)}
              </text>
            </g>
          ))}
          {geometry.xTicks.map((tick) => (
            <g key={`x-${tick.value}`}>
              <line
                x1={tick.x}
                x2={tick.x}
                y1={PAD.top}
                y2={plotBottom}
                stroke="var(--ql-border)"
                strokeWidth={0.4}
                opacity={0.5}
              />
              <text
                x={tick.x}
                y={HEIGHT - 12}
                textAnchor="middle"
                className="tabular-nums fill-[var(--ql-muted)] text-[9px]"
              >
                {formatAxis(tick.value)}
              </text>
            </g>
          ))}

          {/* Expiry area fills, clipped above/below zero */}
          <path
            d={expiryArea}
            fill="var(--ql-success)"
            opacity={0.16}
            clipPath={`url(#${aboveClipId})`}
          />
          <path
            d={expiryArea}
            fill="var(--ql-danger)"
            opacity={0.16}
            clipPath={`url(#${belowClipId})`}
          />

          {/* Zero P&L axis */}
          <line
            x1={PAD.left}
            x2={WIDTH - PAD.right}
            y1={zeroY}
            y2={zeroY}
            stroke="var(--ql-border-strong)"
            strokeWidth={1.2}
          />
          <text
            x={WIDTH - PAD.right + 4}
            y={zeroY + 3}
            className="tabular-nums fill-[var(--ql-muted)] text-[8px]"
          >
            0
          </text>

          {/* Reference markers */}
          {referenceMarkers
            .filter((marker) => marker.value >= xMin && marker.value <= xMax)
            .map((marker) => {
              const x = xScale(marker.value);
              return (
                <g key={marker.key} data-testid={`payoff-ref-${marker.key}`}>
                  <line
                    x1={x}
                    x2={x}
                    y1={PAD.top}
                    y2={plotBottom}
                    stroke={marker.color}
                    strokeWidth={1}
                    strokeDasharray="4 3"
                    opacity={0.85}
                  />
                  <text
                    x={x}
                    y={PAD.top - 10}
                    textAnchor="middle"
                    className="tabular-nums fill-[var(--ql-muted)] text-[8px] font-semibold"
                  >
                    {marker.label}
                  </text>
                </g>
              );
            })}

          {/* What-If T+0 curve */}
          <path
            d={tPlusLine}
            fill="none"
            stroke="var(--ql-accent-violet)"
            strokeWidth={1.8}
            strokeDasharray="6 4"
            strokeLinejoin="round"
            strokeLinecap="round"
          />
          {/* Expiry P&L solid curve */}
          <path
            d={expiryLine}
            fill="none"
            stroke="var(--ql-fg)"
            strokeWidth={2.2}
            strokeLinejoin="round"
            strokeLinecap="round"
          />

          {/* Hover crosshair */}
          {hovered ? (
            <g data-testid="payoff-crosshair">
              <line
                x1={hoverX}
                x2={hoverX}
                y1={PAD.top}
                y2={plotBottom}
                stroke="var(--ql-border-strong)"
                strokeWidth={1}
                strokeDasharray="2 2"
              />
              <circle
                cx={hoverX}
                cy={yScale(hovered.t_plus_pnl)}
                r={3.2}
                fill="var(--ql-accent-violet)"
                stroke="var(--ql-surface)"
                strokeWidth={1}
              />
              <circle
                cx={hoverX}
                cy={yScale(hovered.expiry_pnl)}
                r={3.6}
                fill="var(--ql-fg)"
                stroke="var(--ql-surface)"
                strokeWidth={1}
              />
            </g>
          ) : null}
        </svg>

        {hovered ? (
          <div
            data-testid="payoff-tooltip"
            role="status"
            style={{ left: `${hoverLeftPct}%` }}
            className="tabular-nums pointer-events-none absolute top-9 z-10 min-w-[172px] -translate-x-1/2 rounded-lg border border-[var(--ql-border-strong)] bg-[var(--ql-surface-elevated)] px-2.5 py-2 text-[10px] leading-4 text-[var(--ql-fg)] shadow-sm"
          >
            <div className="flex items-center justify-between gap-3">
              <span className="text-[var(--ql-muted)]">Spot</span>
              <span className="font-semibold">{formatSpot(hovered.spot)}</span>
            </div>
            <div className="flex items-center justify-between gap-3">
              <span className="text-[var(--ql-muted)]">Expiry P&amp;L</span>
              <span
                className={
                  hovered.expiry_pnl >= 0
                    ? "font-semibold text-[var(--ql-success)]"
                    : "font-semibold text-[var(--ql-danger)]"
                }
              >
                {formatSignedPnl(hovered.expiry_pnl)}
              </span>
            </div>
            <div className="flex items-center justify-between gap-3">
              <span className="text-[var(--ql-muted)]">What-If T+0</span>
              <span
                className={
                  hovered.t_plus_pnl >= 0
                    ? "font-semibold text-[var(--ql-success)]"
                    : "font-semibold text-[var(--ql-danger)]"
                }
              >
                {formatSignedPnl(hovered.t_plus_pnl)}
              </span>
            </div>
            <div className="flex items-center justify-between gap-3">
              <span className="text-[var(--ql-muted)]">Move from Spot</span>
              <span className="font-semibold">
                {movePct > 0 ? "+" : ""}
                {movePct.toFixed(2)}%
              </span>
            </div>
          </div>
        ) : null}
      </div>
    </figure>
  );
}
