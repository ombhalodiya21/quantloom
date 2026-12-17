/**
 * High-density single-row Decision OS header.
 *
 * Contains the QuantLoom mark, the eight-scope pill switcher, the Ctrl+K search
 * trigger, the free/BYO-API data-mode badge (opens the broker drawer), and the
 * dark/light theme toggle. No login or account affordance exists by design.
 */

import { KeyRound, Lock, Moon, Search, Sun } from "lucide-react";

import type { AssetScope, DeploymentMode, FeedMode } from "../types/workspace";
import type { Theme } from "../hooks/useTheme";

export interface ScopeDefinition {
  id: AssetScope;
  label: string;
  title: string;
}

/** The eight Decision OS scopes, in TopBar order. */
export const SCOPES: readonly ScopeDefinition[] = [
  { id: "india_equity", label: "India", title: "Indian equities (NSE)" },
  { id: "india_fno", label: "F&O", title: "Indian futures & options (NFO)" },
  { id: "global_index", label: "Indices", title: "Global indices" },
  { id: "commodity", label: "Commodities", title: "Commodities (COMEX / MCX)" },
  { id: "forex", label: "Forex", title: "Foreign exchange" },
  { id: "us_equity", label: "US", title: "US equities" },
  { id: "crypto", label: "Crypto", title: "Cryptocurrency (Binance)" },
  { id: "macro_news", label: "Macro/News", title: "Macro, news & filings" },
] as const;

export interface TopBarProps {
  scope: AssetScope;
  onScopeChange: (scope: AssetScope) => void;
  onOpenSearch: () => void;
  onOpenBroker: () => void;
  mode: DeploymentMode;
  feedMode: FeedMode;
  theme: Theme;
  onToggleTheme: () => void;
}

export function TopBar({
  scope,
  onScopeChange,
  onOpenSearch,
  onOpenBroker,
  mode,
  feedMode,
  theme,
  onToggleTheme,
}: TopBarProps) {
  const themeLabel = theme === "dark" ? "Switch to light mode" : "Switch to dark mode";
  const feedLabel = feedMode === "byo_api" ? "BYO-API" : "Free data";
  const modeLabel = mode === "public" ? "public · read-only" : "local";

  return (
    <header className="sticky top-0 z-30 border-b border-[var(--ql-border)] bg-[var(--ql-surface)]">
      <div className="flex w-full items-center gap-3 px-3 py-2 lg:px-4">
        <div className="flex shrink-0 items-center gap-2">
          <img src="/logo.svg" alt="" width={28} height={28} aria-hidden="true" />
          <div className="leading-tight">
            <h1 className="text-[15px] font-semibold tracking-tight">QuantLoom</h1>
            <p className="text-[10px] uppercase tracking-[0.16em] text-[var(--ql-subtle)]">
              Decision OS
            </p>
          </div>
        </div>

        <nav aria-label="Asset scopes" className="min-w-0 flex-1 overflow-x-auto">
          <div className="flex items-center gap-1">
            {SCOPES.map((item) => {
              const active = item.id === scope;
              return (
                <button
                  key={item.id}
                  type="button"
                  title={item.title}
                  aria-pressed={active}
                  onClick={() => onScopeChange(item.id)}
                  className={`shrink-0 rounded-lg border px-2.5 py-1.5 text-xs font-medium transition-colors focus:outline-none focus-visible:ring-2 focus-visible:ring-[var(--ql-focus-ring)] focus-visible:ring-offset-2 focus-visible:ring-offset-[var(--ql-surface)] ${
                    active
                      ? "border-[var(--ql-accent)] bg-[var(--ql-accent-soft)] text-[var(--ql-accent)]"
                      : "border-transparent text-[var(--ql-muted)] hover:border-[var(--ql-border)] hover:bg-[var(--ql-surface-muted)] hover:text-[var(--ql-fg)]"
                  }`}
                >
                  {item.label}
                </button>
              );
            })}
          </div>
        </nav>

        <div className="flex shrink-0 items-center gap-2">
          <button
            type="button"
            onClick={onOpenSearch}
            aria-label="Search symbols (Ctrl+K)"
            className="inline-flex items-center gap-2 rounded-lg border border-[var(--ql-border)] bg-[var(--ql-surface-muted)] px-2.5 py-1.5 text-xs font-medium text-[var(--ql-muted)] transition-colors hover:border-[var(--ql-accent)] hover:text-[var(--ql-fg)] focus:outline-none focus-visible:ring-2 focus-visible:ring-[var(--ql-focus-ring)] focus-visible:ring-offset-2 focus-visible:ring-offset-[var(--ql-surface)]"
          >
            <Search size={14} aria-hidden="true" />
            <span className="hidden sm:inline">Search symbols…</span>
            <kbd className="hidden rounded border border-[var(--ql-border)] bg-[var(--ql-surface)] px-1 py-0.5 text-[10px] font-semibold text-[var(--ql-subtle)] md:inline">
              Ctrl K
            </kbd>
          </button>

          <button
            type="button"
            onClick={onOpenBroker}
            title={
              mode === "public"
                ? "Public deployment is read-only — broker vault and execution are disabled"
                : "Open broker & data drawer"
            }
            aria-label={`Data mode ${feedLabel} (${modeLabel}). Open broker drawer`}
            className="inline-flex items-center gap-1.5 rounded-full border border-[var(--ql-amber-border)] bg-[var(--ql-amber-soft)] px-2.5 py-1.5 text-[11px] font-semibold text-[var(--ql-amber)] transition-colors hover:border-[var(--ql-amber)] focus:outline-none focus-visible:ring-2 focus-visible:ring-[var(--ql-focus-ring)] focus-visible:ring-offset-2 focus-visible:ring-offset-[var(--ql-surface)]"
          >
            {mode === "public" ? (
              <Lock size={12} aria-hidden="true" />
            ) : (
              <KeyRound size={12} aria-hidden="true" />
            )}
            <span>{feedLabel}</span>
            {mode === "public" ? (
              <span className="font-medium opacity-80">read-only</span>
            ) : null}
          </button>

          <button
            type="button"
            onClick={onToggleTheme}
            aria-label={themeLabel}
            title={themeLabel}
            className="inline-flex items-center gap-1.5 rounded-lg border border-[var(--ql-border)] bg-[var(--ql-surface-muted)] px-2.5 py-1.5 text-xs font-medium transition-colors hover:border-[var(--ql-accent)] hover:text-[var(--ql-fg)] focus:outline-none focus-visible:ring-2 focus-visible:ring-[var(--ql-focus-ring)] focus-visible:ring-offset-2 focus-visible:ring-offset-[var(--ql-surface)]"
          >
            {theme === "dark" ? (
              <Sun size={14} aria-hidden="true" />
            ) : (
              <Moon size={14} aria-hidden="true" />
            )}
            <span className="hidden lg:inline">{theme === "dark" ? "Light" : "Dark"}</span>
          </button>
        </div>
      </div>
    </header>
  );
}
