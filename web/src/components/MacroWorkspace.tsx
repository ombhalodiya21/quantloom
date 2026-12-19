/**
 * Deep Macro Pulse, Exchange Filings and Deduplicated News Wire.
 *
 * Three-panel intelligence workspace:
 *   1. Cross-asset macro driver grid (DXY, US 10Y, Brent, USD/INR, India VIX,
 *      NIFTY, S&P 500, Bitcoin + optional extended FRED rates).
 *   2. Deduplicated news/filings wire with category, impact, and search filters;
 *      every attached canonical ticker pill jumps to the Command Center chart.
 *   3. Upcoming macro & central-bank calendar with UTC countdowns.
 *
 * Every panel carries its own `ProvenanceBadge` and the `Refresh Feeds` button
 * triggers `POST /api/macro/refresh` (60s cooldown enforced server-side in
 * public mode).
 */

import { CalendarDays, ExternalLink, Newspaper, RefreshCw, Search } from "lucide-react";
import { useCallback, useEffect, useMemo, useState } from "react";

import {
  fetchMacroCalendar,
  fetchMacroNews,
  fetchMacroPulse,
  triggerMacroRefresh,
} from "../services/apiClient";
import type {
  CatalystItem,
  MacroCalendarEvent,
  MacroDriverItem,
  MacroImpact,
  MacroNewsParams,
  MacroRefreshSummary,
  Provenance,
} from "../types/workspace";
import { ProvenanceBadge } from "./ProvenanceBadge";

export interface MacroWorkspaceProps {
  /** Jump to the Command Center chart for a canonical instrument id. */
  onSelectSymbol?: (canonicalId: string) => void;
}

const NEWS_CATEGORIES: ReadonlyArray<{ id: string; label: string }> = [
  { id: "all", label: "All" },
  { id: "filing", label: "Filings" },
  { id: "macro", label: "Macro" },
  { id: "earnings", label: "Earnings" },
  { id: "news", label: "News" },
];

const IMPACT_FILTERS: ReadonlyArray<{ id: string; label: string }> = [
  { id: "all", label: "All" },
  { id: "high", label: "High" },
  { id: "medium", label: "Medium" },
  { id: "low", label: "Low" },
];

const REGION_FILTERS: ReadonlyArray<{ id: string; label: string }> = [
  { id: "ALL", label: "All" },
  { id: "INDIA", label: "India" },
  { id: "US", label: "US" },
  { id: "GLOBAL", label: "Global" },
];

const FRESHNESS_DOT_CLASS: Record<string, string> = {
  live: "bg-[var(--ql-success)]",
  cached: "bg-[var(--ql-accent)]",
  delayed: "bg-[var(--ql-amber)]",
  stale: "bg-[var(--ql-danger)]",
  missing: "bg-[var(--ql-border-strong)]",
};

const IMPACT_BADGE_CLASS: Record<MacroImpact, string> = {
  high: "border-[var(--ql-danger-border)] bg-[var(--ql-danger-soft)] text-[var(--ql-danger)]",
  medium: "border-[var(--ql-amber-border)] bg-[var(--ql-amber-soft)] text-[var(--ql-amber)]",
  low: "border-[var(--ql-border)] bg-[var(--ql-surface-muted)] text-[var(--ql-muted)]",
};

function impactClass(value: string): string {
  if (value === "high" || value === "medium" || value === "low") {
    return IMPACT_BADGE_CLASS[value];
  }
  return IMPACT_BADGE_CLASS.low;
}

function formatDriverValue(item: MacroDriverItem): string {
  if (item.value === null || item.value === undefined || Number.isNaN(item.value)) {
    return "—";
  }
  const value = item.value;
  switch (item.unit) {
    case "%":
      return `${value.toFixed(2)}%`;
    case "INR":
      return value.toFixed(2);
    case "USD/bbl":
      return `$${value.toFixed(2)}`;
    case "USD":
      return `$${value.toLocaleString("en-US", {
        minimumFractionDigits: 2,
        maximumFractionDigits: 2,
      })}`;
    default:
      return value.toLocaleString("en-US", {
        minimumFractionDigits: 2,
        maximumFractionDigits: 2,
      });
  }
}

function formatChange(changePct: number | null): string {
  if (changePct === null || changePct === undefined || Number.isNaN(changePct)) {
    return "—";
  }
  const sign = changePct > 0 ? "+" : changePct < 0 ? "−" : "";
  return `${sign}${Math.abs(changePct).toFixed(2)}%`;
}

function changePillClass(changePct: number | null): string {
  if (changePct === null || changePct === undefined || Number.isNaN(changePct)) {
    return "border-[var(--ql-border)] bg-[var(--ql-surface-muted)] text-[var(--ql-subtle)]";
  }
  if (changePct > 0) {
    return "border-[var(--ql-success-border)] bg-[var(--ql-success-soft)] text-[var(--ql-success)]";
  }
  if (changePct < 0) {
    return "border-[var(--ql-danger-border)] bg-[var(--ql-danger-soft)] text-[var(--ql-danger)]";
  }
  return "border-[var(--ql-border)] bg-[var(--ql-surface-muted)] text-[var(--ql-muted)]";
}

function formatTimestamp(value: string): string {
  const parsed = Date.parse(value);
  if (Number.isNaN(parsed)) return value;
  return `${new Date(parsed).toISOString().slice(0, 16).replace("T", " ")} UTC`;
}

function formatCountdown(event: MacroCalendarEvent): string {
  const days = Number(event.countdown_days ?? 0);
  const hours = Number(event.countdown_hours ?? 0);
  if (days >= 1) return `in ${days.toFixed(1)}d`;
  if (hours > 0) return `in ${hours.toFixed(1)}h`;
  return "now";
}

function errorMessage(cause: unknown): string {
  return cause instanceof Error ? cause.message : "Request failed.";
}

const PILL_BASE =
  "rounded-full border px-2.5 py-1 text-[11px] font-semibold transition-colors focus:outline-none focus-visible:ring-2 focus-visible:ring-[var(--ql-focus-ring)]";
const PILL_ACTIVE =
  "border-[var(--ql-accent)] bg-[var(--ql-accent-soft)] text-[var(--ql-accent)]";
const PILL_IDLE =
  "border-[var(--ql-border)] text-[var(--ql-muted)] hover:border-[var(--ql-accent)] hover:text-[var(--ql-fg)]";

export function MacroWorkspace({ onSelectSymbol }: MacroWorkspaceProps) {
  const [pulse, setPulse] = useState<MacroDriverItem[]>([]);
  const [pulseProvenance, setPulseProvenance] = useState<Provenance | null>(null);
  const [news, setNews] = useState<CatalystItem[]>([]);
  const [newsProvenance, setNewsProvenance] = useState<Provenance | null>(null);
  const [calendar, setCalendar] = useState<MacroCalendarEvent[]>([]);
  const [calendarProvenance, setCalendarProvenance] = useState<Provenance | null>(null);

  const [loading, setLoading] = useState(true);
  const [newsLoading, setNewsLoading] = useState(true);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [newsError, setNewsError] = useState<string | null>(null);
  const [reloadKey, setReloadKey] = useState(0);

  const [refreshing, setRefreshing] = useState(false);
  const [refreshSummary, setRefreshSummary] = useState<MacroRefreshSummary | null>(null);
  const [refreshError, setRefreshError] = useState<string | null>(null);

  const [newsCategory, setNewsCategory] = useState("all");
  const [newsImpact, setNewsImpact] = useState("all");
  const [newsQuery, setNewsQuery] = useState("");
  const [calendarRegion, setCalendarRegion] = useState("ALL");
  const [calendarImpact, setCalendarImpact] = useState("all");

  useEffect(() => {
    const controller = new AbortController();
    let mounted = true;
    setLoading(true);
    setLoadError(null);

    const load = async () => {
      const [pulseResult, calendarResult] = await Promise.allSettled([
        fetchMacroPulse(true, controller.signal),
        fetchMacroCalendar({ days_ahead: 90 }, controller.signal),
      ]);
      if (!mounted || controller.signal.aborted) return;

      const failures: string[] = [];

      if (pulseResult.status === "fulfilled") {
        setPulse(pulseResult.value.data ?? []);
        setPulseProvenance(pulseResult.value.provenance ?? null);
      } else {
        setPulse([]);
        failures.push(errorMessage(pulseResult.reason));
      }

      if (calendarResult.status === "fulfilled") {
        setCalendar(calendarResult.value.data ?? []);
        setCalendarProvenance(calendarResult.value.provenance ?? null);
      } else {
        setCalendar([]);
        failures.push(errorMessage(calendarResult.reason));
      }

      setLoadError(failures.length > 0 ? failures[0] : null);
      setLoading(false);
    };

    void load();

    return () => {
      mounted = false;
      controller.abort();
    };
  }, [reloadKey]);

  // Category and search filters are applied server-side too, so the wire is
  // not flooded by the highest-volume feed (e.g. NSE announcements) and SEC
  // filings or ticker-tagged catalysts remain reachable.
  useEffect(() => {
    const controller = new AbortController();
    let mounted = true;
    setNewsLoading(true);
    setNewsError(null);

    const params: MacroNewsParams = { limit: 100 };
    if (newsCategory !== "all") params.category = newsCategory;
    const trimmedQuery = newsQuery.trim();
    if (trimmedQuery) params.q = trimmedQuery;

    fetchMacroNews(params, controller.signal)
      .then((result) => {
        if (!mounted) return;
        setNews(result.data ?? []);
        setNewsProvenance(result.provenance ?? null);
      })
      .catch((cause: unknown) => {
        if (!mounted || controller.signal.aborted) return;
        setNews([]);
        setNewsError(errorMessage(cause));
      })
      .finally(() => {
        if (mounted) setNewsLoading(false);
      });

    return () => {
      mounted = false;
      controller.abort();
    };
  }, [reloadKey, newsCategory, newsQuery]);

  const handleRefresh = useCallback(async () => {
    setRefreshing(true);
    setRefreshError(null);
    try {
      const envelope = await triggerMacroRefresh();
      const data = envelope.data;
      const combinedWarnings = Array.from(
        new Set([...(data?.warnings ?? []), ...(envelope.warnings ?? [])]),
      );
      setRefreshSummary({
        ingested_count: data?.ingested_count ?? 0,
        sources_ok: data?.sources_ok ?? 0,
        warnings: combinedWarnings,
      });
      setReloadKey((key) => key + 1);
    } catch (cause: unknown) {
      setRefreshError(errorMessage(cause));
    } finally {
      setRefreshing(false);
    }
  }, []);

  const filteredNews = useMemo(() => {
    const needle = newsQuery.trim().toLowerCase();
    return news.filter((item) => {
      if (newsCategory !== "all" && (item.category ?? "").toLowerCase() !== newsCategory) {
        return false;
      }
      if (newsImpact !== "all" && (item.impact ?? "low").toLowerCase() !== newsImpact) {
        return false;
      }
      if (needle) {
        const haystack = [
          item.title,
          item.summary ?? "",
          item.source ?? "",
          ...(item.canonical_ids ?? []),
        ]
          .join(" ")
          .toLowerCase();
        if (!haystack.includes(needle)) return false;
      }
      return true;
    });
  }, [news, newsCategory, newsImpact, newsQuery]);

  const filteredCalendar = useMemo(
    () =>
      calendar.filter((event) => {
        if (calendarRegion !== "ALL" && event.region !== calendarRegion) return false;
        if (calendarImpact !== "all" && (event.impact ?? "low").toLowerCase() !== calendarImpact) {
          return false;
        }
        return true;
      }),
    [calendar, calendarRegion, calendarImpact],
  );

  const warnings = refreshSummary?.warnings ?? [];

  return (
    <section
      aria-labelledby="macro-workspace-heading"
      data-testid="macro-workspace"
      className="flex flex-col gap-4"
    >
      <header className="flex flex-wrap items-start justify-between gap-3 rounded-2xl border border-[var(--ql-border)] bg-[var(--ql-surface)] p-4">
        <div className="min-w-0">
          <p className="inline-flex items-center gap-1.5 text-[11px] font-semibold uppercase tracking-[0.16em] text-[var(--ql-accent)]">
            Deep Macro, Exchange Filings &amp; News Wire
          </p>
          <h2
            id="macro-workspace-heading"
            className="mt-1 text-xl font-semibold tracking-tight"
          >
            Macro Pulse
          </h2>
          <p className="mt-1 max-w-3xl text-xs leading-5 text-[var(--ql-muted)]">
            Cross-asset drivers, deduplicated NSE/SEC filings and headlines, and upcoming
            central-bank catalysts keyed by canonical instrument id.
          </p>
        </div>

        <div className="flex flex-col items-end gap-1.5">
          <button
            type="button"
            data-testid="macro-refresh-button"
            onClick={() => void handleRefresh()}
            disabled={refreshing}
            className="inline-flex items-center gap-1.5 rounded-lg border border-[var(--ql-accent)] bg-[var(--ql-accent-soft)] px-3 py-1.5 text-xs font-semibold text-[var(--ql-accent)] transition-colors hover:border-[var(--ql-accent-strong)] hover:text-[var(--ql-accent-strong)] focus:outline-none focus-visible:ring-2 focus-visible:ring-[var(--ql-focus-ring)] disabled:cursor-wait disabled:opacity-60"
          >
            <RefreshCw
              size={13}
              aria-hidden="true"
              className={refreshing ? "animate-spin" : undefined}
            />
            {refreshing ? "Refreshing…" : "Refresh Feeds"}
          </button>

          {refreshSummary ? (
            <p
              data-testid="macro-refresh-summary"
              className="tabular-nums text-[11px] text-[var(--ql-muted)]"
            >
              Refreshed {refreshSummary.ingested_count} items · {refreshSummary.sources_ok}{" "}
              sources OK
            </p>
          ) : null}
          {warnings.length > 0 ? (
            <p
              data-testid="macro-refresh-warnings"
              title={warnings.join(" ")}
              className="max-w-xs text-right text-[10px] text-[var(--ql-amber)]"
            >
              {warnings.length} feed warning{warnings.length === 1 ? "" : "s"}
            </p>
          ) : null}
          {refreshError ? (
            <p role="alert" className="text-[11px] text-[var(--ql-danger)]">
              {refreshError}
            </p>
          ) : null}
        </div>
      </header>

      {loadError ? (
        <p
          role="alert"
          className="rounded-xl border border-[var(--ql-danger-border)] bg-[var(--ql-danger-soft)] px-3 py-2 text-xs text-[var(--ql-danger)]"
        >
          Some macro panels could not be loaded: {loadError}
        </p>
      ) : null}

      {/* Cross-asset macro drivers */}
      <section
        aria-labelledby="macro-drivers-heading"
        className="rounded-2xl border border-[var(--ql-border)] bg-[var(--ql-surface)] p-4"
      >
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div>
            <h3 id="macro-drivers-heading" className="text-sm font-semibold">
              Cross-Asset Macro Drivers
            </h3>
            <p className="text-[11px] text-[var(--ql-muted)]">
              DXY · US 10Y · Brent · USD/INR · India VIX · NIFTY · S&amp;P 500 · Bitcoin
            </p>
          </div>
          <ProvenanceBadge provenance={pulseProvenance} />
        </div>

        {loading && pulse.length === 0 ? (
          <p className="mt-3 text-xs text-[var(--ql-muted)]">Loading macro drivers…</p>
        ) : null}
        {!loading && pulse.length === 0 ? (
          <p className="mt-3 text-xs text-[var(--ql-muted)]">No macro drivers available.</p>
        ) : null}

        <div className="mt-3 grid gap-2 sm:grid-cols-2 lg:grid-cols-4">
          {pulse.map((item) => {
            const tradable = Boolean(item.tradable && item.asset_class && onSelectSymbol);
            const freshness = item.freshness ?? "missing";
            const valueText = formatDriverValue(item);
            const changeText = formatChange(item.change_pct);
            const body = (
              <>
                <div className="flex items-center justify-between gap-2">
                  <span className="flex min-w-0 items-center gap-1.5">
                    <span
                      aria-hidden="true"
                      className={`inline-block h-1.5 w-1.5 shrink-0 rounded-full ${
                        FRESHNESS_DOT_CLASS[freshness] ?? FRESHNESS_DOT_CLASS.missing
                      }`}
                    />
                    <span className="truncate text-[10px] font-semibold uppercase tracking-[0.12em] text-[var(--ql-muted)]">
                      {item.label}
                    </span>
                  </span>
                  <span
                    className={`ql-pnl shrink-0 rounded-full border px-1.5 py-0.5 text-[10px] font-semibold ${changePillClass(
                      item.change_pct,
                    )}`}
                  >
                    {changeText}
                  </span>
                </div>
                <p className="ql-price mt-1.5 text-lg font-semibold text-[var(--ql-fg)]">
                  {valueText}
                </p>
                <p className="truncate text-[11px] text-[var(--ql-muted)]" title={item.name}>
                  {item.name}
                </p>
                <p className="mt-1 flex items-center justify-between gap-2 text-[10px] text-[var(--ql-subtle)]">
                  <span className="truncate">{item.source}</span>
                  <span className="tabular-nums">
                    {item.as_of ? formatTimestamp(item.as_of).slice(0, 10) : freshness}
                  </span>
                </p>
              </>
            );

            return tradable ? (
              <button
                key={item.canonical_id}
                type="button"
                data-testid={`workspace-driver-${item.canonical_id}`}
                onClick={() => onSelectSymbol?.(item.canonical_id)}
                title={`Open ${item.symbol} chart in Command Center`}
                className="rounded-xl border border-[var(--ql-border)] bg-[var(--ql-surface-muted)] p-3 text-left transition-colors hover:border-[var(--ql-accent)] focus:outline-none focus-visible:ring-2 focus-visible:ring-[var(--ql-focus-ring)]"
              >
                {body}
              </button>
            ) : (
              <div
                key={item.canonical_id}
                data-testid={`workspace-driver-${item.canonical_id}`}
                title={`${item.name} · ${freshness}`}
                className="rounded-xl border border-[var(--ql-border)] bg-[var(--ql-surface-muted)] p-3"
              >
                {body}
              </div>
            );
          })}
        </div>
      </section>

      {/* Deduplicated news & filings wire */}
      <section
        aria-labelledby="macro-news-heading"
        className="rounded-2xl border border-[var(--ql-border)] bg-[var(--ql-surface)] p-4"
      >
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div className="flex items-center gap-2">
            <Newspaper size={16} aria-hidden="true" className="text-[var(--ql-accent)]" />
            <div>
              <h3 id="macro-news-heading" className="text-sm font-semibold">
                Deduplicated Catalysts &amp; News Wire
              </h3>
              <p className="text-[11px] text-[var(--ql-muted)]">
                {filteredNews.length} of {news.length} items · exchange filings, macro releases,
                earnings, and headlines
              </p>
            </div>
          </div>
          <ProvenanceBadge provenance={newsProvenance} />
        </div>

        {newsError ? (
          <p role="alert" className="mt-2 text-[11px] text-[var(--ql-danger)]">
            {newsError}
          </p>
        ) : null}

        <div className="mt-3 flex flex-wrap items-center gap-2">
          <div
            role="group"
            aria-label="News category filter"
            className="flex flex-wrap items-center gap-1"
          >
            {NEWS_CATEGORIES.map((filter) => (
              <button
                key={filter.id}
                type="button"
                aria-pressed={newsCategory === filter.id}
                onClick={() => setNewsCategory(filter.id)}
                className={`${PILL_BASE} ${
                  newsCategory === filter.id ? PILL_ACTIVE : PILL_IDLE
                }`}
              >
                {filter.label}
              </button>
            ))}
          </div>

          <div
            role="group"
            aria-label="News impact filter"
            className="flex flex-wrap items-center gap-1"
          >
            {IMPACT_FILTERS.map((filter) => (
              <button
                key={filter.id}
                type="button"
                aria-pressed={newsImpact === filter.id}
                onClick={() => setNewsImpact(filter.id)}
                className={`${PILL_BASE} ${newsImpact === filter.id ? PILL_ACTIVE : PILL_IDLE}`}
              >
                {filter.label}
              </button>
            ))}
          </div>

          <label className="ml-auto inline-flex items-center gap-1.5 rounded-lg border border-[var(--ql-border)] bg-[var(--ql-surface-muted)] px-2 py-1">
            <Search size={13} aria-hidden="true" className="text-[var(--ql-subtle)]" />
            <input
              type="search"
              value={newsQuery}
              onChange={(event) => setNewsQuery(event.target.value)}
              placeholder="Search headlines…"
              aria-label="Search news"
              className="w-36 bg-transparent text-xs text-[var(--ql-fg)] outline-none placeholder:text-[var(--ql-subtle)] sm:w-48"
            />
          </label>
        </div>

        <ul className="ql-scroll mt-3 flex max-h-[520px] flex-col gap-2 overflow-y-auto pr-1">
          {newsLoading && news.length === 0 ? (
            <li className="rounded-xl border border-dashed border-[var(--ql-border)] px-3 py-4 text-xs text-[var(--ql-muted)]">
              Loading catalysts &amp; filings…
            </li>
          ) : null}
          {!newsLoading && filteredNews.length === 0 ? (
            <li className="rounded-xl border border-dashed border-[var(--ql-border)] px-3 py-4 text-xs text-[var(--ql-muted)]">
              No catalysts or filings match the current filters.
            </li>
          ) : null}

          {filteredNews.map((item) => {
            const impact = (item.impact ?? "low").toLowerCase();
            return (
              <li
                key={item.id}
                data-testid="macro-news-item"
                className="rounded-xl border border-[var(--ql-border)] bg-[var(--ql-surface-muted)] p-3"
              >
                <div className="flex flex-wrap items-center gap-1.5">
                  <span
                    className={`rounded-full border px-2 py-0.5 text-[9px] font-bold uppercase tracking-[0.08em] ${impactClass(
                      impact,
                    )}`}
                  >
                    {impact}
                  </span>
                  <span className="rounded-full border border-[var(--ql-border)] bg-[var(--ql-surface)] px-2 py-0.5 text-[9px] font-semibold uppercase tracking-[0.06em] text-[var(--ql-muted)]">
                    {item.category}
                  </span>
                  {item.region ? (
                    <span className="rounded-full border border-[var(--ql-border)] bg-[var(--ql-surface)] px-2 py-0.5 text-[9px] font-semibold uppercase tracking-[0.06em] text-[var(--ql-subtle)]">
                      {item.region}
                    </span>
                  ) : null}
                  <span className="tabular-nums ml-auto text-[10px] text-[var(--ql-subtle)]">
                    {formatTimestamp(item.occurred_at)}
                  </span>
                </div>

                <h4 className="mt-1.5 text-sm font-semibold leading-5">{item.title}</h4>
                {item.summary ? (
                  <p className="mt-1 text-xs leading-5 text-[var(--ql-muted)]">{item.summary}</p>
                ) : null}

                <div className="mt-2 flex flex-wrap items-center gap-1.5 text-[10px] text-[var(--ql-subtle)]">
                  {item.source ? (
                    <span className="font-medium text-[var(--ql-muted)]">{item.source}</span>
                  ) : null}
                  {item.canonical_ids.map((canonicalId) => (
                    <button
                      key={canonicalId}
                      type="button"
                      data-testid={`macro-ticker-pill-${canonicalId}`}
                      onClick={() => onSelectSymbol?.(canonicalId)}
                      title={`Open ${canonicalId} in Command Center`}
                      className="rounded-full border border-[var(--ql-border)] bg-[var(--ql-surface)] px-2 py-0.5 font-semibold text-[var(--ql-accent)] transition-colors hover:border-[var(--ql-accent)] focus:outline-none focus-visible:ring-2 focus-visible:ring-[var(--ql-focus-ring)]"
                    >
                      {canonicalId}
                    </button>
                  ))}
                  {item.source_url ? (
                    <a
                      href={item.source_url}
                      target="_blank"
                      rel="noopener noreferrer"
                      className="inline-flex items-center gap-1 font-semibold text-[var(--ql-accent)] underline decoration-dotted underline-offset-2 hover:text-[var(--ql-accent-strong)]"
                    >
                      Source
                      <ExternalLink size={10} aria-hidden="true" />
                    </a>
                  ) : null}
                  {item.attachment_url ? (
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
      </section>

      {/* Upcoming macro calendar */}
      <section
        aria-labelledby="macro-calendar-heading"
        className="rounded-2xl border border-[var(--ql-border)] bg-[var(--ql-surface)] p-4"
      >
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div className="flex items-center gap-2">
            <CalendarDays size={16} aria-hidden="true" className="text-[var(--ql-accent)]" />
            <div>
              <h3 id="macro-calendar-heading" className="text-sm font-semibold">
                Upcoming Macro Calendar
              </h3>
              <p className="text-[11px] text-[var(--ql-muted)]">
                RBI MPC, FOMC, CPI, non-farm payrolls, and OPEC+ meetings in UTC
              </p>
            </div>
          </div>
          <ProvenanceBadge provenance={calendarProvenance} />
        </div>

        <div className="mt-3 flex flex-wrap items-center gap-2">
          <div
            role="group"
            aria-label="Calendar region filter"
            className="flex flex-wrap items-center gap-1"
          >
            {REGION_FILTERS.map((filter) => (
              <button
                key={filter.id}
                type="button"
                aria-pressed={calendarRegion === filter.id}
                onClick={() => setCalendarRegion(filter.id)}
                className={`${PILL_BASE} ${
                  calendarRegion === filter.id ? PILL_ACTIVE : PILL_IDLE
                }`}
              >
                {filter.label}
              </button>
            ))}
          </div>
          <div
            role="group"
            aria-label="Calendar impact filter"
            className="flex flex-wrap items-center gap-1"
          >
            {IMPACT_FILTERS.map((filter) => (
              <button
                key={filter.id}
                type="button"
                aria-pressed={calendarImpact === filter.id}
                onClick={() => setCalendarImpact(filter.id)}
                className={`${PILL_BASE} ${
                  calendarImpact === filter.id ? PILL_ACTIVE : PILL_IDLE
                }`}
              >
                {filter.label}
              </button>
            ))}
          </div>
        </div>

        <ul className="mt-3 flex flex-col gap-2">
          {loading && calendar.length === 0 ? (
            <li className="rounded-xl border border-dashed border-[var(--ql-border)] px-3 py-4 text-xs text-[var(--ql-muted)]">
              Loading macro calendar…
            </li>
          ) : null}
          {!loading && filteredCalendar.length === 0 ? (
            <li className="rounded-xl border border-dashed border-[var(--ql-border)] px-3 py-4 text-xs text-[var(--ql-muted)]">
              No upcoming macro events match the current filters.
            </li>
          ) : null}

          {filteredCalendar.map((event) => {
            const impact = (event.impact ?? "medium").toLowerCase();
            return (
              <li
                key={event.event_id}
                data-testid="macro-calendar-item"
                className="rounded-xl border border-[var(--ql-border)] bg-[var(--ql-surface-muted)] p-3"
              >
                <div className="flex flex-wrap items-center gap-1.5">
                  <span
                    className={`rounded-full border px-2 py-0.5 text-[9px] font-bold uppercase tracking-[0.08em] ${impactClass(
                      impact,
                    )}`}
                  >
                    {impact}
                  </span>
                  <span className="rounded-full border border-[var(--ql-border)] bg-[var(--ql-surface)] px-2 py-0.5 text-[9px] font-semibold uppercase tracking-[0.06em] text-[var(--ql-muted)]">
                    {event.region}
                  </span>
                  <span className="rounded-full border border-[var(--ql-border)] bg-[var(--ql-surface)] px-2 py-0.5 text-[9px] font-semibold uppercase tracking-[0.06em] text-[var(--ql-subtle)]">
                    {event.category}
                  </span>
                  <span className="tabular-nums ml-auto rounded-full border border-[var(--ql-accent)] bg-[var(--ql-accent-soft)] px-2 py-0.5 text-[10px] font-semibold text-[var(--ql-accent)]">
                    {formatCountdown(event)}
                  </span>
                </div>

                <div className="mt-1.5 flex flex-wrap items-baseline justify-between gap-2">
                  <h4 className="text-sm font-semibold leading-5">{event.title}</h4>
                  <span className="tabular-nums text-[10px] text-[var(--ql-subtle)]">
                    {formatTimestamp(event.date_utc)}
                  </span>
                </div>

                <div className="mt-1.5 flex flex-wrap items-center gap-x-4 gap-y-1 text-[11px] text-[var(--ql-muted)]">
                  <span>
                    Previous:{" "}
                    <strong className="tabular-nums text-[var(--ql-fg)]">
                      {event.previous ?? "—"}
                    </strong>
                  </span>
                  <span>
                    Forecast:{" "}
                    <strong className="tabular-nums text-[var(--ql-fg)]">
                      {event.forecast ?? "—"}
                    </strong>
                  </span>
                  <span>
                    Actual:{" "}
                    <strong className="tabular-nums text-[var(--ql-fg)]">
                      {event.actual ?? "—"}
                    </strong>
                  </span>
                </div>
              </li>
            );
          })}
        </ul>
      </section>
    </section>
  );
}

export default MacroWorkspace;
