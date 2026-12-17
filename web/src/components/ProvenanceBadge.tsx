/**
 * Provenance badge (docs/BRAND_AND_UI.md section 5).
 *
 * Every data panel exposes exactly one badge with a fixed freshness label,
 * the provider/source name, and fetch latency in tabular figures.
 */

import type { Freshness, Provenance, ProvenanceLabel } from "../types/workspace";

const BADGE_CLASS: Record<ProvenanceLabel, string> = {
  LIVE_WS: "ql-badge-live-ws",
  DELAYED: "ql-badge-delayed",
  CACHED: "ql-badge-cached",
  STALE: "ql-badge-stale",
};

const FRESHNESS_LABEL: Record<Freshness, ProvenanceLabel> = {
  live: "LIVE_WS",
  delayed: "DELAYED",
  cached: "CACHED",
  stale: "STALE",
};

/** Override the `.ql-badge` uppercase transform for source/latency text. */
const PLAIN_TEXT = { textTransform: "none", letterSpacing: "0.01em" } as const;

/** Resolve the badge label for a provenance record (WS live stream wins). */
export function provenanceLabel(provenance: Provenance, live = false): ProvenanceLabel {
  return live ? "LIVE_WS" : FRESHNESS_LABEL[provenance.freshness];
}

export interface ProvenanceBadgeProps {
  provenance: Provenance | null;
  /** True while ticks are streaming over `/ws/market`. */
  live?: boolean;
  className?: string;
}

export function ProvenanceBadge({ provenance, live = false, className }: ProvenanceBadgeProps) {
  if (!provenance && !live) return null;

  const label = provenance ? provenanceLabel(provenance, live) : "LIVE_WS";
  const source = provenance?.source ?? "ws";
  const latency = provenance ? `${provenance.latency_ms.toFixed(1)} ms` : null;

  return (
    <span
      className={`ql-badge ${BADGE_CLASS[label]} ${className ?? ""}`}
      data-testid="provenance-badge"
      title={
        provenance
          ? `Source: ${source} · tier: ${provenance.tier} · fetched ${provenance.fetched_at}`
          : "Streaming live WebSocket ticks"
      }
    >
      <span>{label}</span>
      <span aria-hidden="true" className="opacity-50">
        ·
      </span>
      <span className="font-semibold" style={PLAIN_TEXT}>
        {source}
      </span>
      {latency ? (
        <>
          <span aria-hidden="true" className="opacity-50">
            ·
          </span>
          <span className="tabular-nums font-semibold" style={PLAIN_TEXT}>
            {latency}
          </span>
        </>
      ) : null}
    </span>
  );
}
