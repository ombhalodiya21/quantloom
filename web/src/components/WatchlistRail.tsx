/**
 * Right-hand rail: market session statuses and the user's watchlist.
 *
 * Session statuses come from `/api/calendar/status`. Watchlist persistence
 * flows through the dual-mode `userStateAdapter`: REST in local mode, Dexie
 * (IndexedDB) in public mode with zero server mutations.
 */

import { Plus, RefreshCw, Trash } from "lucide-react";
import { useCallback, useEffect, useMemo, useState } from "react";

import { fetchCalendarStatus } from "../services/apiClient";
import { createUserStateAdapter } from "../services/userStateAdapter";
import type {
  AssetClass,
  AssetScope,
  CalendarStatusMap,
  DeploymentMode,
  WatchlistItem,
} from "../types/workspace";

const SESSION_BADGES: ReadonlyArray<{ key: AssetScope; label: string }> = [
  { key: "india_equity", label: "NSE" },
  { key: "india_fno", label: "NFO" },
  { key: "us_equity", label: "US" },
  { key: "crypto", label: "Crypto" },
  { key: "forex", label: "FX" },
  { key: "commodity", label: "COMEX" },
  { key: "global_index", label: "Indices" },
];

function assetLabel(assetClass: AssetClass | null): string {
  if (!assetClass) return "—";
  switch (assetClass) {
    case "india_equity":
      return "India";
    case "india_fno":
      return "F&O";
    case "global_index":
      return "Indices";
    case "commodity":
      return "Commodity";
    case "forex":
      return "Forex";
    case "us_equity":
      return "US";
    case "crypto":
      return "Crypto";
    default:
      return assetClass;
  }
}

export interface WatchlistSelection {
  canonicalId: string;
  symbol: string;
  assetClass: AssetClass | null;
}

export interface WatchlistRailProps {
  activeCanonicalId: string;
  activeSymbol: string;
  activeAssetClass: AssetClass | null;
  mode: DeploymentMode;
  onSelect: (selection: WatchlistSelection) => void;
  /** Bump to force a reload after an external change. */
  refreshKey?: number;
}

export function WatchlistRail({
  activeCanonicalId,
  activeSymbol,
  activeAssetClass,
  mode,
  onSelect,
  refreshKey = 0,
}: WatchlistRailProps) {
  const adapter = useMemo(() => createUserStateAdapter(mode), [mode]);
  const [items, setItems] = useState<WatchlistItem[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [actionError, setActionError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [statuses, setStatuses] = useState<CalendarStatusMap | null>(null);

  const loadWatchlist = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const rows = await adapter.listWatchlist();
      setItems(rows);
    } catch (cause: unknown) {
      setError(cause instanceof Error ? cause.message : "Watchlist could not be loaded.");
      setItems([]);
    } finally {
      setLoading(false);
    }
  }, [adapter]);

  useEffect(() => {
    void loadWatchlist();
  }, [loadWatchlist, refreshKey]);

  useEffect(() => {
    const controller = new AbortController();
    fetchCalendarStatus(controller.signal)
      .then((envelope) => setStatuses(envelope.data))
      .catch(() => setStatuses(null));
    return () => controller.abort();
  }, []);

  const isSaved = items.some((item) => item.canonical_id === activeCanonicalId);

  const handleAdd = async () => {
    if (busy || isSaved) return;
    setBusy(true);
    setActionError(null);
    try {
      const saved = await adapter.addToWatchlist({
        canonical_id: activeCanonicalId,
        symbol: activeSymbol,
        asset_class: activeAssetClass,
        added_at: new Date().toISOString(),
        notes: null,
      });
      setItems((current) => [
        ...current.filter((item) => item.canonical_id !== saved.canonical_id),
        saved,
      ]);
    } catch (cause: unknown) {
      setActionError(cause instanceof Error ? cause.message : "Could not save to watchlist.");
    } finally {
      setBusy(false);
    }
  };

  const handleRemove = async (canonicalId: string) => {
    setActionError(null);
    try {
      await adapter.removeFromWatchlist(canonicalId);
      setItems((current) => current.filter((item) => item.canonical_id !== canonicalId));
    } catch (cause: unknown) {
      setActionError(cause instanceof Error ? cause.message : "Could not remove from watchlist.");
    }
  };

  return (
    <aside
      aria-label="Watchlist and market sessions"
      className="flex min-h-0 flex-col gap-3 rounded-2xl border border-[var(--ql-border)] bg-[var(--ql-surface)] p-3"
    >
      <section aria-labelledby="session-status-heading">
        <div className="flex items-center justify-between">
          <h2
            id="session-status-heading"
            className="text-[10px] font-semibold uppercase tracking-[0.16em] text-[var(--ql-muted)]"
          >
            Market sessions
          </h2>
          <button
            type="button"
            onClick={() => void loadWatchlist()}
            aria-label="Refresh watchlist"
            title="Refresh watchlist"
            className="rounded-lg border border-[var(--ql-border)] p-1 text-[var(--ql-muted)] transition-colors hover:border-[var(--ql-accent)] hover:text-[var(--ql-fg)] focus:outline-none focus-visible:ring-2 focus-visible:ring-[var(--ql-focus-ring)]"
          >
            <RefreshCw size={12} aria-hidden="true" />
          </button>
        </div>
        <div className="mt-2 flex flex-wrap gap-1.5">
          {SESSION_BADGES.map((session) => {
            const open = statuses?.[session.key];
            const label = open === true ? "OPEN" : open === false ? "CLOSED" : "—";
            return (
              <span
                key={session.key}
                data-testid={`session-badge-${session.key}`}
                className={`inline-flex items-center gap-1 rounded-full border px-2 py-0.5 text-[10px] font-semibold uppercase tracking-[0.04em] ${
                  open === true
                    ? "border-[var(--ql-success-border)] bg-[var(--ql-success-soft)] text-[var(--ql-success)]"
                    : "border-[var(--ql-border)] bg-[var(--ql-surface-muted)] text-[var(--ql-muted)]"
                }`}
              >
                <span>{session.label}</span>
                <span className="tabular-nums opacity-80">{label}</span>
              </span>
            );
          })}
        </div>
      </section>

      <section aria-labelledby="watchlist-heading" className="flex min-h-0 flex-col">
        <div className="flex items-center justify-between gap-2">
          <h2
            id="watchlist-heading"
            className="text-[10px] font-semibold uppercase tracking-[0.16em] text-[var(--ql-muted)]"
          >
            Watchlist
          </h2>
          <span className="text-[10px] text-[var(--ql-subtle)]">
            {mode === "public" ? "Browser (IndexedDB)" : "Local SQLite"}
          </span>
        </div>

        <button
          type="button"
          onClick={() => void handleAdd()}
          disabled={busy || isSaved}
          className="mt-2 inline-flex items-center justify-center gap-1.5 rounded-lg border border-[var(--ql-border)] bg-[var(--ql-surface-muted)] px-2.5 py-1.5 text-xs font-medium transition-colors hover:border-[var(--ql-accent)] hover:text-[var(--ql-accent)] focus:outline-none focus-visible:ring-2 focus-visible:ring-[var(--ql-focus-ring)] disabled:cursor-not-allowed disabled:opacity-50"
        >
          <Plus size={13} aria-hidden="true" />
          {isSaved ? `${activeSymbol} saved` : `Add ${activeSymbol}`}
        </button>

        {actionError ? (
          <p className="mt-2 text-[11px] text-[var(--ql-danger)]">{actionError}</p>
        ) : null}
        {error ? <p className="mt-2 text-[11px] text-[var(--ql-danger)]">{error}</p> : null}

        <ul className="mt-2 flex flex-col gap-1" data-testid="watchlist-items">
          {loading ? (
            <li className="px-1 py-2 text-[11px] text-[var(--ql-muted)]">Loading watchlist…</li>
          ) : null}
          {!loading && items.length === 0 ? (
            <li className="rounded-lg border border-dashed border-[var(--ql-border)] px-2 py-3 text-[11px] leading-5 text-[var(--ql-muted)]">
              No symbols pinned yet. Add the active ticker to switch back to it in one click.
            </li>
          ) : null}
          {items.map((item) => {
            const active = item.canonical_id === activeCanonicalId;
            return (
              <li key={item.canonical_id} className="flex items-center gap-1">
                <button
                  type="button"
                  onClick={() =>
                    onSelect({
                      canonicalId: item.canonical_id,
                      symbol: item.symbol || item.canonical_id,
                      assetClass: item.asset_class,
                    })
                  }
                  aria-current={active ? "true" : undefined}
                  className={`flex min-w-0 flex-1 items-center justify-between gap-2 rounded-lg border px-2 py-1.5 text-left text-xs transition-colors focus:outline-none focus-visible:ring-2 focus-visible:ring-[var(--ql-focus-ring)] ${
                    active
                      ? "border-[var(--ql-accent)] bg-[var(--ql-accent-soft)] text-[var(--ql-fg)]"
                      : "border-transparent hover:border-[var(--ql-border)] hover:bg-[var(--ql-surface-muted)]"
                  }`}
                >
                  <span className="truncate font-medium">{item.symbol || item.canonical_id}</span>
                  <span className="shrink-0 text-[10px] text-[var(--ql-subtle)]">
                    {assetLabel(item.asset_class)}
                  </span>
                </button>
                <button
                  type="button"
                  onClick={() => void handleRemove(item.canonical_id)}
                  aria-label={`Remove ${item.symbol || item.canonical_id} from watchlist`}
                  className="rounded-lg border border-transparent p-1 text-[var(--ql-subtle)] transition-colors hover:border-[var(--ql-border)] hover:text-[var(--ql-danger)] focus:outline-none focus-visible:ring-2 focus-visible:ring-[var(--ql-focus-ring)]"
                >
                  <Trash size={12} aria-hidden="true" />
                </button>
              </li>
            );
          })}
        </ul>
      </section>
    </aside>
  );
}
