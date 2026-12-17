import { Activity, FlaskConical, Moon, Sun } from "lucide-react";
import { useEffect, useState } from "react";

type Theme = "dark" | "light";

type HealthPayload = {
  status: string;
  version: string;
  mode: "local" | "public";
  auth_required: boolean;
  broker_execution_enabled: boolean;
};

type HealthState =
  | { kind: "loading" }
  | { kind: "online"; data: HealthPayload }
  | { kind: "offline" };

function initialTheme(): Theme {
  return document.documentElement.classList.contains("dark") ? "dark" : "light";
}

export default function App() {
  const [theme, setTheme] = useState<Theme>(initialTheme);
  const [health, setHealth] = useState<HealthState>({ kind: "loading" });

  useEffect(() => {
    const root = document.documentElement;
    root.classList.toggle("dark", theme === "dark");
    root.dataset.theme = theme;
  }, [theme]);

  useEffect(() => {
    const controller = new AbortController();
    let active = true;

    async function loadHealth() {
      try {
        const response = await fetch("/api/health", { signal: controller.signal });
        if (!response.ok) {
          throw new Error(`Health check failed with ${response.status}`);
        }
        const data = (await response.json()) as HealthPayload;
        if (active) {
          setHealth({ kind: "online", data });
        }
      } catch (error) {
        if (controller.signal.aborted) {
          return;
        }
        if (active) {
          setHealth({ kind: "offline" });
        }
        console.warn("QuantLoom health check unavailable", error);
      }
    }

    void loadHealth();
    return () => {
      active = false;
      controller.abort();
    };
  }, []);

  const toggleTheme = () => {
    setTheme((current) => (current === "dark" ? "light" : "dark"));
  };

  const themeLabel = theme === "dark" ? "Switch to light mode" : "Switch to dark mode";

  return (
    <div className="flex min-h-screen flex-col">
      <header className="border-b border-[var(--ql-border)] bg-[var(--ql-surface)]">
        <div className="mx-auto flex w-full max-w-4xl items-center justify-between px-6 py-4">
          <div className="flex items-center gap-3">
            <span className="flex h-9 w-9 items-center justify-center rounded-lg bg-[var(--ql-accent)] text-white">
              <FlaskConical size={18} aria-hidden="true" />
            </span>
            <div>
              <h1 className="text-lg font-semibold tracking-tight">QuantLoom v2.0</h1>
              <p className="text-xs text-[var(--ql-muted)]">
                Local-First Multi-Asset Decision OS
              </p>
            </div>
          </div>
          <button
            type="button"
            onClick={toggleTheme}
            aria-label={themeLabel}
            title={themeLabel}
            className="inline-flex items-center gap-2 rounded-lg border border-[var(--ql-border)] bg-[var(--ql-surface-muted)] px-3 py-2 text-sm font-medium transition-colors hover:border-[var(--ql-accent)] focus:outline-none focus-visible:ring-2 focus-visible:ring-[var(--ql-accent)]"
          >
            {theme === "dark" ? (
              <Sun size={16} aria-hidden="true" />
            ) : (
              <Moon size={16} aria-hidden="true" />
            )}
            <span>{theme === "dark" ? "Light" : "Dark"}</span>
          </button>
        </div>
      </header>

      <main className="mx-auto flex w-full max-w-4xl flex-1 flex-col gap-6 px-6 py-10">
        <section
          className="rounded-2xl border border-[var(--ql-border)] bg-[var(--ql-surface)] p-6 shadow-sm"
          aria-labelledby="phase-status-title"
        >
          <div className="flex flex-wrap items-start justify-between gap-4">
            <div>
              <p className="text-xs font-semibold uppercase tracking-[0.18em] text-[var(--ql-accent)]">
                Phase 1 · Foundation
              </p>
              <h2 id="phase-status-title" className="mt-2 text-2xl font-semibold tracking-tight">
                Clean-room platform shell is online
              </h2>
              <p className="mt-2 max-w-xl text-sm leading-6 text-[var(--ql-muted)]">
                Repo freeze, legacy bloat teardown, dual-mode configuration, and AI guardrails are
                in place. Market data, derivatives, validation, and charting modules arrive in
                later phases.
              </p>
            </div>

            <div
              className={`inline-flex items-center gap-2 rounded-full px-3 py-1.5 text-xs font-medium ${
                health.kind === "online"
                  ? "bg-[var(--ql-success-soft)] text-[var(--ql-success)]"
                  : health.kind === "offline"
                    ? "bg-[var(--ql-accent-soft)] text-[var(--ql-danger)]"
                    : "bg-[var(--ql-surface-muted)] text-[var(--ql-muted)]"
              }`}
              data-testid="health-badge"
            >
              <Activity size={14} aria-hidden="true" />
              {health.kind === "online" && (
                <span>
                  API Online · {health.data.version} · {health.data.mode} · broker execution{" "}
                  {health.data.broker_execution_enabled ? "enabled" : "disabled"}
                </span>
              )}
              {health.kind === "loading" && <span>Checking /api/health…</span>}
              {health.kind === "offline" && <span>API Offline · /api/health unreachable</span>}
            </div>
          </div>

          <dl className="mt-6 grid gap-3 sm:grid-cols-3">
            <div className="rounded-xl border border-[var(--ql-border)] bg-[var(--ql-surface-muted)] p-4">
              <dt className="text-xs uppercase tracking-wide text-[var(--ql-muted)]">
                Auth Wall
              </dt>
              <dd className="mt-1 text-sm font-semibold">None · open local-first access</dd>
            </div>
            <div className="rounded-xl border border-[var(--ql-border)] bg-[var(--ql-surface-muted)] p-4">
              <dt className="text-xs uppercase tracking-wide text-[var(--ql-muted)]">Runtime</dt>
              <dd className="mt-1 text-sm font-semibold">
                {health.kind === "online" ? health.data.mode : "QUANTLOOM_MODE"}
              </dd>
            </div>
            <div className="rounded-xl border border-[var(--ql-border)] bg-[var(--ql-surface-muted)] p-4">
              <dt className="text-xs uppercase tracking-wide text-[var(--ql-muted)]">
                Deployment
              </dt>
              <dd className="mt-1 text-sm font-semibold">Zero-server · DuckDB + Parquet</dd>
            </div>
          </dl>
        </section>

        <p className="text-xs leading-5 text-[var(--ql-muted)]">
          Educational and research software only. QuantLoom is not a SEBI-registered investment
          adviser or research analyst and does not provide investment advice.
        </p>
      </main>

      <footer className="border-t border-[var(--ql-border)] bg-[var(--ql-surface)]">
        <div className="mx-auto flex w-full max-w-4xl flex-wrap items-center justify-between gap-2 px-6 py-4 text-xs text-[var(--ql-muted)]">
          <span>QuantLoom v2.0 · Phase 1 Foundation</span>
          <a
            href="https://www.tradingview.com"
            target="_blank"
            rel="noopener noreferrer"
            className="underline decoration-dotted underline-offset-4 hover:text-[var(--ql-accent)]"
          >
            Charting attribution: TradingView Lightweight Charts (Apache-2.0) — tradingview.com
          </a>
        </div>
      </footer>
    </div>
  );
}
