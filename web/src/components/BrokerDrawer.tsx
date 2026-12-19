/**
 * Broker & Data drawer.
 *
 * A left slide-over that explains the active deployment mode, the Tier 1 free
 * data feeds, the Tier 2 BYO-API toggle (local mode only), and the broker
 * connection cards wired to the local broker vault. Public mode is explicitly read-only:
 * the BYO-API switch is disabled and the server rejects vault/execution routes
 * with HTTP 403.
 */

import { Database, Info, KeyRound, Lock, ShieldCheck, X } from "lucide-react";
import { useEffect } from "react";

import type { DeploymentMode, FeedMode } from "../types/workspace";

const BROKER_PLACEHOLDERS = [
  {
    name: "Kotak Neo",
    detail: "Indian equities & F&O order routing, positions, and holdings.",
  },
  {
    name: "Binance",
    detail: "Crypto spot execution and private account streams.",
  },
  {
    name: "Alpaca",
    detail: "US equity paper and live execution.",
  },
] as const;

export interface BrokerDrawerProps {
  open: boolean;
  onClose: () => void;
  mode: DeploymentMode;
  feedMode: FeedMode;
  onFeedModeChange: (mode: FeedMode) => void;
  feedBusy?: boolean;
  feedError?: string | null;
}

export function BrokerDrawer({
  open,
  onClose,
  mode,
  feedMode,
  onFeedModeChange,
  feedBusy = false,
  feedError = null,
}: BrokerDrawerProps) {
  useEffect(() => {
    if (!open) return;
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key === "Escape") onClose();
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [open, onClose]);

  if (!open) return null;

  const publicMode = mode === "public";
  const byoEnabled = feedMode === "byo_api" && !publicMode;

  return (
    <div className="fixed inset-0 z-40 flex">
      <div className="absolute inset-0 bg-black/40" onClick={onClose} aria-hidden="true" />
      <aside
        role="dialog"
        aria-modal="true"
        aria-label="Broker and data drawer"
        className="relative flex h-full w-full max-w-sm flex-col overflow-y-auto border-r border-[var(--ql-border)] bg-[var(--ql-surface)] shadow-2xl"
      >
        <div className="flex items-center justify-between border-b border-[var(--ql-border)] px-4 py-3">
          <div>
            <h2 className="text-sm font-semibold">Broker &amp; Data</h2>
            <p className="text-[11px] text-[var(--ql-subtle)]">
              Deployment mode, feed tiers, and broker connections
            </p>
          </div>
          <button
            type="button"
            onClick={onClose}
            aria-label="Close broker drawer"
            className="rounded-lg border border-[var(--ql-border)] p-1.5 text-[var(--ql-muted)] transition-colors hover:border-[var(--ql-accent)] hover:text-[var(--ql-fg)] focus:outline-none focus-visible:ring-2 focus-visible:ring-[var(--ql-focus-ring)]"
          >
            <X size={14} aria-hidden="true" />
          </button>
        </div>

        <div className="flex flex-col gap-4 p-4">
          <section
            aria-labelledby="deployment-mode-heading"
            className="rounded-xl border border-[var(--ql-border)] bg-[var(--ql-surface-muted)] p-3"
          >
            <h3
              id="deployment-mode-heading"
              className="text-[10px] font-semibold uppercase tracking-[0.16em] text-[var(--ql-muted)]"
            >
              Active deployment
            </h3>
            <div className="mt-2 flex items-center justify-between gap-2">
              <span className="inline-flex items-center gap-2 text-sm font-semibold">
                {publicMode ? (
                  <Lock size={14} aria-hidden="true" className="text-[var(--ql-amber)]" />
                ) : (
                  <ShieldCheck size={14} aria-hidden="true" className="text-[var(--ql-success)]" />
                )}
                {publicMode ? "Public" : "Local"}
              </span>
              <code className="rounded border border-[var(--ql-border)] px-1.5 py-0.5 text-[11px] text-[var(--ql-subtle)]">
                QUANTLOOM_MODE={mode}
              </code>
            </div>
            <p className="mt-2 text-[11px] leading-5 text-[var(--ql-muted)]">
              {publicMode
                ? "Cloudflare R2 Parquet + DuckDB read path. Browser state lives in IndexedDB; broker vault and execution routes return HTTP 403."
                : "Local SQLite + Parquet with an encrypted BYO-broker vault. Broker execution can be enabled by the operator."}
            </p>
          </section>

          <section aria-labelledby="tier-one-heading">
            <h3
              id="tier-one-heading"
              className="text-[10px] font-semibold uppercase tracking-[0.16em] text-[var(--ql-muted)]"
            >
              Tier 1 · Free data
            </h3>
            <div className="mt-2 space-y-2">
              <div className="flex items-start gap-2 rounded-xl border border-[var(--ql-border)] p-3">
                <Database size={14} aria-hidden="true" className="mt-0.5 text-[var(--ql-accent)]" />
                <div>
                  <p className="text-xs font-semibold">Yahoo Finance · delayed</p>
                  <p className="text-[11px] leading-5 text-[var(--ql-muted)]">
                    Indian equities, F&amp;O, global indices, commodities, forex, and US equities.
                  </p>
                </div>
              </div>
              <div className="flex items-start gap-2 rounded-xl border border-[var(--ql-border)] p-3">
                <Database size={14} aria-hidden="true" className="mt-0.5 text-[var(--ql-accent)]" />
                <div>
                  <p className="text-xs font-semibold">Binance · 24/7 public WS</p>
                  <p className="text-[11px] leading-5 text-[var(--ql-muted)]">
                    Streaming crypto quotes with no API key required.
                  </p>
                </div>
              </div>
            </div>
          </section>

          <section aria-labelledby="tier-two-heading">
            <h3
              id="tier-two-heading"
              className="text-[10px] font-semibold uppercase tracking-[0.16em] text-[var(--ql-muted)]"
            >
              Tier 2 · BYO-API
            </h3>
            <div className="mt-2 rounded-xl border border-[var(--ql-border)] p-3">
              <div className="flex items-center justify-between gap-3">
                <span className="inline-flex items-center gap-2 text-xs font-semibold">
                  <KeyRound size={14} aria-hidden="true" className="text-[var(--ql-amber)]" />
                  Route through my own keys
                </span>
                <button
                  type="button"
                  role="switch"
                  aria-checked={byoEnabled}
                  aria-label="Toggle BYO-API feed routing"
                  disabled={publicMode || feedBusy}
                  onClick={() => onFeedModeChange(feedMode === "byo_api" ? "free" : "byo_api")}
                  className={`relative h-5 w-9 shrink-0 rounded-full border transition-colors focus:outline-none focus-visible:ring-2 focus-visible:ring-[var(--ql-focus-ring)] disabled:cursor-not-allowed disabled:opacity-50 ${
                    byoEnabled
                      ? "border-[var(--ql-accent)] bg-[var(--ql-accent)]"
                      : "border-[var(--ql-border-strong)] bg-[var(--ql-surface-muted)]"
                  }`}
                >
                  <span
                    className={`absolute top-0.5 h-3.5 w-3.5 rounded-full bg-white transition-all ${
                      byoEnabled ? "left-[18px]" : "left-[2px]"
                    }`}
                  />
                </button>
              </div>
              <p className="mt-2 text-[11px] leading-5 text-[var(--ql-muted)]">
                {publicMode
                  ? "Disabled in public mode. BYO-API keys never leave the local vault, so this deployment stays read-only."
                  : "Enabled. Requests route through the encrypted local broker vault instead of the free providers."}
              </p>
              {publicMode ? (
                <p className="mt-2 inline-flex items-start gap-1.5 rounded-lg border border-[var(--ql-amber-border)] bg-[var(--ql-amber-soft)] px-2 py-1.5 text-[11px] leading-5 text-[var(--ql-amber)]">
                  <Info size={12} aria-hidden="true" className="mt-0.5 shrink-0" />
                  Read-only deployment — broker vault and execution routes return HTTP 403.
                </p>
              ) : null}
              {feedError ? (
                <p className="mt-2 text-[11px] text-[var(--ql-danger)]">{feedError}</p>
              ) : null}
            </div>
          </section>

          <section aria-labelledby="broker-connections-heading">
            <h3
              id="broker-connections-heading"
              className="text-[10px] font-semibold uppercase tracking-[0.16em] text-[var(--ql-muted)]"
            >
              Broker connections
            </h3>
            <div className="mt-2 space-y-2">
              {BROKER_PLACEHOLDERS.map((broker) => (
                <div
                  key={broker.name}
                  className="rounded-xl border border-dashed border-[var(--ql-border-strong)] p-3"
                >
                  <div className="flex items-center justify-between gap-2">
                    <p className="text-xs font-semibold">{broker.name}</p>
                    <span className="rounded-full border border-[var(--ql-border)] px-2 py-0.5 text-[10px] font-semibold uppercase tracking-[0.08em] text-[var(--ql-subtle)]">
                      Broker Vault
                    </span>
                  </div>
                  <p className="mt-1 text-[11px] leading-5 text-[var(--ql-muted)]">{broker.detail}</p>
                </div>
              ))}
            </div>
          </section>
        </div>
      </aside>
    </div>
  );
}
