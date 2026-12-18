/**
 * QuantLoom v2.0 — Unified Decision OS shell (Phase 5).
 *
 * Opens straight into the Command Center chart workspace with zero login wall
 * and zero Monaco/IDE dependency. The five workflow tabs share one TopBar,
 * one command palette (Ctrl+K), one broker drawer, and one dual-mode state
 * adapter; tabs beyond Command Center are structured placeholders for the
 * upcoming workflow phases.
 */

import {
  Activity,
  ChartLine,
  Globe,
  Network,
  NotebookPen,
  Play,
  Sparkles,
} from "lucide-react";
import { useCallback, useEffect, useState } from "react";

import { BrokerDrawer } from "./components/BrokerDrawer";
import { CommandPalette } from "./components/CommandPalette";
import { IndiaFlowPanel } from "./components/IndiaFlowPanel";
import { IntelligenceDock } from "./components/IntelligenceDock";
import { MarketChart } from "./components/MarketChart";
import { OptionChainWorkspace } from "./components/OptionChainWorkspace";
import { TopBar } from "./components/TopBar";
import { WatchlistRail, type WatchlistSelection } from "./components/WatchlistRail";
import { useTheme } from "./hooks/useTheme";
import { fetchHealth, getFeedMode, setFeedMode as postFeedMode } from "./services/apiClient";
import type {
  ActiveInstrument,
  AssetClass,
  AssetScope,
  DeploymentMode,
  FeedMode,
  HealthPayload,
  Instrument,
  Timeframe,
  WorkflowTab,
} from "./types/workspace";

interface TabDefinition {
  id: WorkflowTab;
  label: string;
  icon: typeof ChartLine;
}

const TABS: readonly TabDefinition[] = [
  { id: "command", label: "Command Center", icon: ChartLine },
  { id: "macro", label: "Macro Pulse", icon: Globe },
  { id: "flow", label: "Flow & Map", icon: Network },
  { id: "validation", label: "Validation & Replay", icon: Play },
  { id: "journal", label: "Risk & Journal", icon: NotebookPen },
] as const;

/** Default instrument loaded when a TopBar scope is clicked. */
export const DEFAULT_INSTRUMENTS: Record<AssetClass, ActiveInstrument> = {
  india_equity: {
    canonicalId: "NSE:RELIANCE",
    symbol: "RELIANCE",
    name: "Reliance Industries Limited",
    venue: "NSE",
    assetClass: "india_equity",
  },
  india_fno: {
    canonicalId: "NFO:NIFTY",
    symbol: "NIFTY",
    name: "NIFTY 50 Index",
    venue: "NFO",
    assetClass: "india_fno",
  },
  global_index: {
    canonicalId: "IDX:SPX",
    symbol: "SPX",
    name: "S&P 500 Index",
    venue: "IDX",
    assetClass: "global_index",
  },
  commodity: {
    canonicalId: "COMEX:GC",
    symbol: "GC",
    name: "Gold Futures",
    venue: "COMEX",
    assetClass: "commodity",
  },
  forex: {
    canonicalId: "FX:USDINR",
    symbol: "USDINR",
    name: "US Dollar / Indian Rupee",
    venue: "FX",
    assetClass: "forex",
  },
  us_equity: {
    canonicalId: "US:NVDA",
    symbol: "NVDA",
    name: "NVIDIA Corporation",
    venue: "US",
    assetClass: "us_equity",
  },
  crypto: {
    canonicalId: "CRYPTO:BTCUSDT",
    symbol: "BTCUSDT",
    name: "Bitcoin / TetherUS",
    venue: "CRYPTO",
    assetClass: "crypto",
  },
};

interface MilestoneCard {
  phase: string;
  title: string;
  detail: string;
}

interface TabMilestone {
  eyebrow: string;
  title: string;
  summary: string;
  cards: MilestoneCard[];
}

const TAB_MILESTONES: Record<Exclude<WorkflowTab, "command" | "flow">, TabMilestone> = {
  macro: {
    eyebrow: "Upcoming · Phase 6 – 7",
    title: "Macro Pulse",
    summary:
      "Deep news, exchange filings, and macro catalysts will be normalized per instrument in this tab. The Phase 5 shell reserves the surface without shipping scrapers.",
    cards: [
      {
        phase: "Phase 6",
        title: "News & filings pipeline",
        detail: "Corporate announcements, exchange filings, and news sentiment keyed by canonical id.",
      },
      {
        phase: "Phase 7",
        title: "Macro calendar & catalysts",
        detail: "RBI / Fed events, economic releases, and event-driven catalyst tags.",
      },
    ],
  },
  validation: {
    eyebrow: "Upcoming · Phase 10 – 12",
    title: "Validation & Replay",
    summary:
      "Signal validation and historical replay will consume the same canonical bars shown in the Command Center.",
    cards: [
      {
        phase: "Phase 10",
        title: "Signal & strategy validation",
        detail: "Rule checks, hit-rate summaries, and guardrail enforcement before any strategy is trusted.",
      },
      {
        phase: "Phase 12",
        title: "Backtest & walk-forward replay",
        detail: "Deterministic replay of signals against DuckDB/Parquet history.",
      },
    ],
  },
  journal: {
    eyebrow: "Upcoming · Phase 15 – 18",
    title: "Risk & Journal",
    summary:
      "Risk limits, paper P&L, and the trading journal close the decision loop. Broker execution stays disabled here until Phase 17 wires the vault.",
    cards: [
      {
        phase: "Phase 15",
        title: "Risk limits & exposure",
        detail: "Position sizing, exposure caps, and drawdown guardrails per asset class.",
      },
      {
        phase: "Phase 18",
        title: "Trade journal & review",
        detail: "Annotated decisions, post-trade review, and compliance checks for 2026 SEBI/NSE rules.",
      },
    ],
  },
};

function TabPlaceholder({ tab }: { tab: Exclude<WorkflowTab, "command" | "flow"> }) {
  const milestone = TAB_MILESTONES[tab];
  return (
    <section
      aria-labelledby={`placeholder-${tab}`}
      className="rounded-2xl border border-[var(--ql-border)] bg-[var(--ql-surface)] p-6"
    >
      <p className="inline-flex items-center gap-1.5 text-[11px] font-semibold uppercase tracking-[0.16em] text-[var(--ql-accent)]">
        <Sparkles size={12} aria-hidden="true" />
        {milestone.eyebrow}
      </p>
      <h2 id={`placeholder-${tab}`} className="mt-2 text-xl font-semibold tracking-tight">
        {milestone.title}
      </h2>
      <p className="mt-2 max-w-2xl text-sm leading-6 text-[var(--ql-muted)]">{milestone.summary}</p>

      <div className="mt-5 grid gap-3 sm:grid-cols-2">
        {milestone.cards.map((card) => (
          <article
            key={card.phase}
            className="rounded-xl border border-dashed border-[var(--ql-border-strong)] bg-[var(--ql-surface-muted)] p-4"
          >
            <span className="rounded-full border border-[var(--ql-border)] px-2 py-0.5 text-[10px] font-semibold uppercase tracking-[0.08em] text-[var(--ql-subtle)]">
              {card.phase}
            </span>
            <h3 className="mt-2 text-sm font-semibold">{card.title}</h3>
            <p className="mt-1 text-xs leading-5 text-[var(--ql-muted)]">{card.detail}</p>
          </article>
        ))}
      </div>
    </section>
  );
}

export default function App() {
  const { theme, toggleTheme } = useTheme();

  const [tab, setTab] = useState<WorkflowTab>("command");
  const [scope, setScope] = useState<AssetScope>("india_equity");
  const [active, setActive] = useState<ActiveInstrument>(DEFAULT_INSTRUMENTS.india_equity);
  const [timeframe, setTimeframe] = useState<Timeframe>("1d");
  const [adjusted, setAdjusted] = useState(false);

  const [paletteOpen, setPaletteOpen] = useState(false);
  const [brokerOpen, setBrokerOpen] = useState(false);

  const [health, setHealth] = useState<HealthPayload | null>(null);
  const [healthOnline, setHealthOnline] = useState<boolean | null>(null);
  const [feedMode, setFeedModeState] = useState<FeedMode>("free");
  const [feedBusy, setFeedBusy] = useState(false);
  const [feedError, setFeedError] = useState<string | null>(null);

  const mode: DeploymentMode = health?.mode ?? "local";

  useEffect(() => {
    const controller = new AbortController();
    let mounted = true;

    fetchHealth(controller.signal)
      .then((payload) => {
        if (!mounted) return;
        setHealth(payload);
        setHealthOnline(true);
      })
      .catch(() => {
        if (mounted) setHealthOnline(false);
      });

    getFeedMode(controller.signal)
      .then((resolved) => {
        if (mounted) setFeedModeState(resolved);
      })
      .catch(() => {
        // Feed mode defaults to "free" when the endpoint is unreachable.
      });

    return () => {
      mounted = false;
      controller.abort();
    };
  }, []);

  useEffect(() => {
    const onKeyDown = (event: KeyboardEvent) => {
      if ((event.ctrlKey || event.metaKey) && event.key.toLowerCase() === "k") {
        event.preventDefault();
        setPaletteOpen((open) => !open);
        return;
      }
      if (event.key === "Escape") {
        setPaletteOpen(false);
        setBrokerOpen(false);
      }
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, []);

  const handleScopeChange = useCallback((next: AssetScope) => {
    setScope(next);
    if (next === "macro_news") {
      setTab("macro");
      return;
    }
    setActive(DEFAULT_INSTRUMENTS[next]);
    setTab("command");
  }, []);

  const handleSelectInstrument = useCallback((instrument: Instrument) => {
    setActive({
      canonicalId: instrument.canonical_id,
      symbol: instrument.symbol,
      name: instrument.name,
      venue: instrument.venue,
      assetClass: instrument.asset_class,
    });
    setScope(instrument.asset_class);
    setTab("command");
    setPaletteOpen(false);
  }, []);

  const handleWatchlistSelect = useCallback(
    (selection: WatchlistSelection) => {
      const assetClass = selection.assetClass ?? active.assetClass;
      setActive((current) => ({
        ...current,
        canonicalId: selection.canonicalId,
        symbol: selection.symbol,
        assetClass,
      }));
      if (selection.assetClass) setScope(selection.assetClass);
      setTab("command");
    },
    [active.assetClass],
  );

  const handleFeedModeChange = useCallback(async (next: FeedMode) => {
    setFeedBusy(true);
    setFeedError(null);
    try {
      const resolved = await postFeedMode(next);
      setFeedModeState(resolved);
    } catch (cause: unknown) {
      setFeedError(cause instanceof Error ? cause.message : "Could not switch feed mode.");
    } finally {
      setFeedBusy(false);
    }
  }, []);

  return (
    <div className="flex min-h-screen flex-col bg-[var(--ql-bg)] text-[var(--ql-fg)]">
      <TopBar
        scope={scope}
        onScopeChange={handleScopeChange}
        onOpenSearch={() => setPaletteOpen(true)}
        onOpenBroker={() => setBrokerOpen(true)}
        mode={mode}
        feedMode={feedMode}
        theme={theme}
        onToggleTheme={toggleTheme}
      />

      <div className="flex flex-wrap items-center justify-between gap-2 border-b border-[var(--ql-border)] bg-[var(--ql-surface)] px-3 lg:px-4">
        <div role="tablist" aria-label="Decision OS workflow" className="flex items-center gap-1 py-1.5">
          {TABS.map((item) => {
            const Icon = item.icon;
            const selected = item.id === tab;
            return (
              <button
                key={item.id}
                type="button"
                role="tab"
                aria-selected={selected}
                onClick={() => setTab(item.id)}
                className={`inline-flex items-center gap-1.5 rounded-lg px-2.5 py-1.5 text-xs font-semibold transition-colors focus:outline-none focus-visible:ring-2 focus-visible:ring-[var(--ql-focus-ring)] ${
                  selected
                    ? "bg-[var(--ql-accent-soft)] text-[var(--ql-accent)]"
                    : "text-[var(--ql-muted)] hover:bg-[var(--ql-surface-muted)] hover:text-[var(--ql-fg)]"
                }`}
              >
                <Icon size={14} aria-hidden="true" />
                {item.label}
              </button>
            );
          })}
        </div>

        <span
          data-testid="api-status"
          className={`inline-flex items-center gap-1.5 pr-1 text-[11px] ${
            healthOnline === false ? "text-[var(--ql-danger)]" : "text-[var(--ql-subtle)]"
          }`}
        >
          <Activity size={12} aria-hidden="true" />
          {healthOnline === false
            ? "API offline"
            : health
              ? `API online · v${health.version} · ${health.mode}`
              : "Checking API…"}
        </span>
      </div>

      <CommandPalette
        open={paletteOpen}
        onClose={() => setPaletteOpen(false)}
        onSelect={handleSelectInstrument}
      />

      <BrokerDrawer
        open={brokerOpen}
        onClose={() => setBrokerOpen(false)}
        mode={mode}
        feedMode={feedMode}
        onFeedModeChange={(next) => void handleFeedModeChange(next)}
        feedBusy={feedBusy}
        feedError={feedError}
      />

      <main className="flex flex-1 flex-col gap-4 px-3 py-4 lg:px-4">
        {tab === "command" ? (
          <div className="grid gap-4 xl:grid-cols-[minmax(0,1fr)_320px]">
            {active.assetClass === "india_fno" ? (
              <OptionChainWorkspace
                key={active.canonicalId}
                initialUnderlying={active.canonicalId}
              />
            ) : (
              <MarketChart
                canonicalId={active.canonicalId}
                symbol={active.symbol}
                timeframe={timeframe}
                onTimeframeChange={setTimeframe}
                adjusted={adjusted}
                onAdjustedChange={setAdjusted}
                theme={theme}
              />
            )}
            <IntelligenceDock
              title={active.assetClass === "india_fno" ? "F&O Intelligence Dock" : "Market Intelligence Dock"}
              subtitle={
                active.assetClass === "india_fno"
                  ? "Option-chain workspace context and pinned instruments."
                  : "Session status, pinned instruments, and chart context."
              }
            >
              <WatchlistRail
                activeCanonicalId={active.canonicalId}
                activeSymbol={active.symbol}
                activeAssetClass={active.assetClass}
                mode={mode}
                onSelect={handleWatchlistSelect}
              />
            </IntelligenceDock>
          </div>
        ) : tab === "flow" ? (
          <IndiaFlowPanel />
        ) : (
          <TabPlaceholder tab={tab} />
        )}
      </main>

      <footer className="border-t border-[var(--ql-border)] bg-[var(--ql-surface)] px-3 py-3 text-[11px] leading-5 text-[var(--ql-muted)] lg:px-4">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <span className="max-w-3xl">
            Educational and research software only. QuantLoom is not a SEBI-registered investment
            adviser or research analyst and does not provide investment advice.
          </span>
          <a
            href="https://www.tradingview.com"
            target="_blank"
            rel="noopener noreferrer"
            className="underline decoration-dotted underline-offset-4 hover:text-[var(--ql-accent)]"
          >
            TradingView Lightweight Charts attribution — tradingview.com
          </a>
        </div>
      </footer>
    </div>
  );
}
