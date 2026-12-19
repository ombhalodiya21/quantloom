/**
 * Ticker-context Intelligence Dock docked beside the Command Center workspace.
 *
 * Hosts up to three tabs: the Catalyst Drawer (deduplicated filings/news
 * wire), the Fundamentals & Forensic Quality panel, and an optional Watchlist
 * slot supplied by the shell.
 */

import { useState, type ReactNode } from "react";

import { CatalystDrawer } from "./CatalystDrawer";
import { FundamentalsPanel } from "./FundamentalsPanel";

export type IntelligenceDockTab = "catalysts" | "fundamentals" | "watchlist";

export interface IntelligenceDockProps {
  /** Active canonical instrument id, e.g. ``NSE:TCS``. */
  activeSymbol: string;
  /** Optional display label shown in the dock header. */
  activeName?: string;
  /** Initial active tab (default ``catalysts``). */
  defaultTab?: IntelligenceDockTab;
  /** Start the catalyst tab collapsed when true (default false). */
  defaultCollapsed?: boolean;
  /** Optional docked watchlist rendered in its own tab. */
  children?: ReactNode;
  /** Optional short header title. */
  title?: string;
  /** Optional short header subtitle. */
  subtitle?: string;
}

const BASE_TABS: ReadonlyArray<{ id: IntelligenceDockTab; label: string }> = [
  { id: "catalysts", label: "Catalysts" },
  { id: "fundamentals", label: "Fundamentals" },
];

export function IntelligenceDock({
  activeSymbol,
  activeName,
  defaultTab = "catalysts",
  defaultCollapsed = false,
  children,
  title = "Intelligence Dock",
  subtitle = "Filings, macro catalysts, fundamentals, and pinned instruments.",
}: IntelligenceDockProps) {
  const [tab, setTab] = useState<IntelligenceDockTab>(defaultTab);
  const tabs = children
    ? [...BASE_TABS, { id: "watchlist" as const, label: "Watchlist" }]
    : BASE_TABS;
  const activeTab = tab === "watchlist" && !children ? "catalysts" : tab;

  return (
    <aside
      aria-label="Intelligence dock"
      data-testid="intelligence-dock"
      className="flex min-h-0 w-full shrink-0 flex-col self-start rounded-2xl border border-[var(--ql-border)] bg-[var(--ql-surface)] p-3 xl:sticky xl:top-[58px] xl:max-h-[760px] xl:w-[390px]"
    >
      <div className="mb-2 flex flex-wrap items-baseline justify-between gap-2">
        <div className="min-w-0">
          <p className="text-[10px] font-semibold uppercase tracking-[0.16em] text-[var(--ql-accent)]">
            {title}
          </p>
          <p className="mt-0.5 truncate text-[11px] leading-4 text-[var(--ql-muted)]">
            {subtitle}
          </p>
        </div>
        {activeName ? (
          <span
            data-testid="intelligence-dock-symbol"
            className="rounded-full border border-[var(--ql-border)] px-2 py-0.5 text-[10px] font-semibold text-[var(--ql-fg)]"
          >
            {activeName}
          </span>
        ) : null}
      </div>

      <div
        role="tablist"
        aria-label="Intelligence dock tabs"
        className="flex items-center gap-1 border-b border-[var(--ql-border)] pb-2"
      >
        {tabs.map((item) => {
          const selected = item.id === activeTab;
          return (
            <button
              key={item.id}
              type="button"
              role="tab"
              aria-selected={selected}
              onClick={() => setTab(item.id)}
              className={`rounded-lg px-2.5 py-1.5 text-xs font-semibold transition-colors focus:outline-none focus-visible:ring-2 focus-visible:ring-[var(--ql-focus-ring)] ${
                selected
                  ? "bg-[var(--ql-accent-soft)] text-[var(--ql-accent)]"
                  : "text-[var(--ql-muted)] hover:bg-[var(--ql-surface-muted)] hover:text-[var(--ql-fg)]"
              }`}
            >
              {item.label}
            </button>
          );
        })}
      </div>

      <div
        role="tabpanel"
        aria-label={
          activeTab === "catalysts"
            ? "Catalysts"
            : activeTab === "fundamentals"
              ? "Fundamentals"
              : "Watchlist"
        }
        className="mt-2 flex min-h-0 flex-1 flex-col overflow-y-auto"
      >
        {activeTab === "catalysts" ? (
          <CatalystDrawer
            activeSymbol={activeSymbol}
            activeName={activeName}
            defaultCollapsed={defaultCollapsed}
            embedded
          />
        ) : activeTab === "fundamentals" ? (
          <FundamentalsPanel
            canonicalId={activeSymbol}
            symbol={activeName}
          />
        ) : (
          children
        )}
      </div>
    </aside>
  );
}

export default IntelligenceDock;
