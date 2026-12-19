/**
 * Ticker-context Catalyst Drawer docked beside the Command Center chart.
 *
 * Shows the active symbol's latest NSE/SEC filings, earnings, macro catalysts,
 * and news from the deduplicated `/api/macro/news` wire. Collapsible so the
 * chart stays wide on smaller viewports.
 */

import { ChevronLeft, ChevronRight, ExternalLink } from "lucide-react";
import { useEffect, useMemo, useState } from "react";

import { fetchMacroNews } from "../services/apiClient";
import type { CatalystItem, MacroImpact } from "../types/workspace";

export interface CatalystDrawerProps {
  /** Active canonical instrument id, e.g. ``NSE:RELIANCE``. */
  activeSymbol: string;
  /** Optional display label shown in the drawer header. */
  activeName?: string;
  /** Start collapsed when true (default false). */
  defaultCollapsed?: boolean;
  /** Render without outer dock chrome when hosted inside IntelligenceDock. */
  embedded?: boolean;
}

const CATEGORY_FILTERS: ReadonlyArray<{ id: string; label: string }> = [
  { id: "all", label: "All" },
  { id: "filing", label: "Filing" },
  { id: "macro", label: "Macro" },
  { id: "earnings", label: "Earnings" },
  { id: "news", label: "News" },
];

const IMPACT_CLASS: Record<MacroImpact, string> = {
  high: "border-[var(--ql-danger-border)] bg-[var(--ql-danger-soft)] text-[var(--ql-danger)]",
  medium: "border-[var(--ql-amber-border)] bg-[var(--ql-amber-soft)] text-[var(--ql-amber)]",
  low: "border-[var(--ql-border)] bg-[var(--ql-surface-muted)] text-[var(--ql-muted)]",
};

function impactClass(impact: string): string {
  if (impact === "high" || impact === "medium" || impact === "low") {
    return IMPACT_CLASS[impact];
  }
  return IMPACT_CLASS.low;
}

function formatTimestamp(value: string): string {
  const parsed = Date.parse(value);
  if (Number.isNaN(parsed)) return value;
  return `${new Date(parsed).toISOString().slice(0, 16).replace("T", " ")} UTC`;
}

export function CatalystDrawer({
  activeSymbol,
  activeName,
  defaultCollapsed = false,
  embedded = false,
}: CatalystDrawerProps) {
  const [collapsed, setCollapsed] = useState(defaultCollapsed);
  const [items, setItems] = useState<CatalystItem[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [category, setCategory] = useState("all");

  useEffect(() => {
    if (!activeSymbol) {
      setItems([]);
      setLoading(false);
      return;
    }
    const controller = new AbortController();
    let mounted = true;
    setLoading(true);
    setError(null);

    fetchMacroNews({ canonical_id: activeSymbol, limit: 30 }, controller.signal)
      .then((envelope) => {
        if (!mounted) return;
        setItems(envelope.data ?? []);
      })
      .catch((cause: unknown) => {
        if (!mounted || controller.signal.aborted) return;
        setItems([]);
        setError(cause instanceof Error ? cause.message : "Catalysts unavailable.");
      })
      .finally(() => {
        if (mounted) setLoading(false);
      });

    return () => {
      mounted = false;
      controller.abort();
    };
  }, [activeSymbol]);

  const filteredItems = useMemo(() => {
    if (category === "all") return items;
    return items.filter((item) => (item.category ?? "").toLowerCase() === category);
  }, [items, category]);

  const Container = embedded ? "div" : "aside";
  const containerProps = embedded
    ? {}
    : ({ "aria-label": "Catalyst drawer" } as const);

  if (collapsed) {
    return (
      <Container
        {...containerProps}
        data-testid="catalyst-drawer"
        className={
          embedded
            ? "flex items-start justify-center p-2"
            : "flex shrink-0 items-start justify-center self-start rounded-2xl border border-[var(--ql-border)] bg-[var(--ql-surface)] p-2"
        }
      >
        <button
          type="button"
          onClick={() => setCollapsed(false)}
          aria-label="Expand catalyst drawer"
          title="Expand catalyst drawer"
          className="inline-flex items-center gap-1 rounded-lg border border-[var(--ql-border)] bg-[var(--ql-surface-muted)] px-2 py-1.5 text-[11px] font-semibold text-[var(--ql-muted)] transition-colors hover:border-[var(--ql-accent)] hover:text-[var(--ql-fg)] focus:outline-none focus-visible:ring-2 focus-visible:ring-[var(--ql-focus-ring)]"
        >
          <ChevronLeft size={14} aria-hidden="true" />
          <span className="hidden sm:inline">Catalysts</span>
        </button>
      </Container>
    );
  }

  return (
    <Container
      {...containerProps}
      data-testid="catalyst-drawer"
      className={
        embedded
          ? "flex min-h-0 w-full flex-1 flex-col"
          : "flex min-h-0 w-full shrink-0 flex-col self-start rounded-2xl border border-[var(--ql-border)] bg-[var(--ql-surface)] p-3 xl:max-h-[560px] xl:w-[300px]"
      }
    >
      <header className="flex items-start justify-between gap-2 border-b border-[var(--ql-border)] pb-2">
        <div className="min-w-0">
          <h2 className="text-[10px] font-semibold uppercase tracking-[0.16em] text-[var(--ql-muted)]">
            Catalysts
          </h2>
          <p className="truncate text-xs font-semibold" title={activeSymbol}>
            {activeName ? `${activeSymbol} · ${activeName}` : activeSymbol || "No symbol"}
          </p>
        </div>
        <button
          type="button"
          onClick={() => setCollapsed(true)}
          aria-label="Collapse catalyst drawer"
          title="Collapse catalyst drawer"
          className="rounded-lg border border-[var(--ql-border)] p-1 text-[var(--ql-muted)] transition-colors hover:border-[var(--ql-accent)] hover:text-[var(--ql-fg)] focus:outline-none focus-visible:ring-2 focus-visible:ring-[var(--ql-focus-ring)]"
        >
          <ChevronRight size={14} aria-hidden="true" />
        </button>
      </header>

      <div
        role="group"
        aria-label="Catalyst category filter"
        className="mt-2 flex flex-wrap gap-1"
      >
        {CATEGORY_FILTERS.map((filter) => {
          const active = category === filter.id;
          return (
            <button
              key={filter.id}
              type="button"
              aria-pressed={active}
              onClick={() => setCategory(filter.id)}
              className={`rounded-full border px-2 py-0.5 text-[10px] font-semibold uppercase tracking-[0.04em] transition-colors focus:outline-none focus-visible:ring-2 focus-visible:ring-[var(--ql-focus-ring)] ${
                active
                  ? "border-[var(--ql-accent)] bg-[var(--ql-accent-soft)] text-[var(--ql-accent)]"
                  : "border-[var(--ql-border)] text-[var(--ql-muted)] hover:border-[var(--ql-accent)] hover:text-[var(--ql-fg)]"
              }`}
            >
              {filter.label}
            </button>
          );
        })}
      </div>

      {error ? <p className="mt-2 text-[11px] text-[var(--ql-danger)]">{error}</p> : null}

      <ul className="ql-scroll mt-2 flex min-h-0 flex-1 flex-col gap-2 overflow-y-auto pr-1">
        {loading ? (
          <li className="rounded-lg border border-dashed border-[var(--ql-border)] px-2 py-3 text-[11px] text-[var(--ql-muted)]">
            Loading catalysts…
          </li>
        ) : null}
        {!loading && filteredItems.length === 0 ? (
          <li className="rounded-lg border border-dashed border-[var(--ql-border)] px-2 py-3 text-[11px] leading-5 text-[var(--ql-muted)]">
            No {category === "all" ? "" : `${category} `}catalysts for {activeSymbol || "this symbol"}.
          </li>
        ) : null}
        {filteredItems.map((item) => {
          const impact = (item.impact ?? "low").toLowerCase();
          const linkUrl = item.source_url || item.attachment_url;
          return (
            <li
              key={item.id}
              data-testid="catalyst-item"
              className="rounded-xl border border-[var(--ql-border)] bg-[var(--ql-surface-muted)] p-2"
            >
              <div className="flex items-center justify-between gap-2">
                <span
                  data-testid="impact-badge"
                  className={`rounded-full border px-1.5 py-0.5 text-[9px] font-bold uppercase tracking-[0.08em] ${impactClass(impact)}`}
                >
                  {impact}
                </span>
                <span className="rounded-full border border-[var(--ql-border)] px-1.5 py-0.5 text-[9px] font-semibold uppercase tracking-[0.06em] text-[var(--ql-subtle)]">
                  {item.category}
                </span>
              </div>
              <p className="mt-1.5 text-xs font-medium leading-4">{item.title}</p>
              {item.summary ? (
                <p className="mt-1 line-clamp-3 text-[11px] leading-4 text-[var(--ql-muted)]">
                  {item.summary}
                </p>
              ) : null}
              <div className="mt-1.5 flex flex-wrap items-center gap-2 text-[10px] text-[var(--ql-subtle)]">
                <span className="tabular-nums">{formatTimestamp(item.occurred_at)}</span>
                {item.source ? <span>{item.source}</span> : null}
                {linkUrl ? (
                  <a
                    href={linkUrl}
                    target="_blank"
                    rel="noopener noreferrer"
                    className="inline-flex items-center gap-1 font-semibold text-[var(--ql-accent)] underline decoration-dotted underline-offset-2 hover:text-[var(--ql-accent-strong)]"
                  >
                    Source
                    <ExternalLink size={10} aria-hidden="true" />
                  </a>
                ) : null}
                {item.attachment_url && item.attachment_url !== item.source_url ? (
                  <a
                    href={item.attachment_url}
                    target="_blank"
                    rel="noopener noreferrer"
                    className="inline-flex items-center gap-1 font-semibold text-[var(--ql-accent)] underline decoration-dotted underline-offset-2 hover:text-[var(--ql-accent-strong)]"
                  >
                    Attachment
                    <ExternalLink size={10} aria-hidden="true" />
                  </a>
                ) : null}
              </div>
            </li>
          );
        })}
      </ul>
    </Container>
  );
}

export default CatalystDrawer;
