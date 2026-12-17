# QuantLoom v2.0 — Agent & Contributor Guardrails

This file is the canonical engineering contract for all AI agents and contributors working on QuantLoom v2.0. An identical mirror lives at `.github/copilot-instructions.md`.

## Mission

QuantLoom v2.0 is a **Local-First, Dual-Deploy Multi-Asset Decision OS** (`QUANTLOOM_MODE=local|public`) covering Indian stocks, Indian F&O, global indices, commodities, forex, US markets, cryptocurrency, and deep news/filings.

## Clean-Room & License Rules (Non-Negotiable)

- Write 100% original code from scratch. Never copy or reference code from third-party dashboards or external repositories.
- Every Python and npm dependency MUST be MIT, Apache 2.0, or BSD-3-Clause. Zero GPL/AGPL/LGPL packages are allowed.
- Preserve the MIT `LICENSE` (Copyright 2026 Om Bhalodiya) and keep `THIRD_PARTY_NOTICES.md` current, including TradingView Lightweight Charts (Apache 2.0) attribution and `https://www.tradingview.com`.
- Keep the educational / non-SEBI-advisory disclaimer in `README.md`.
- Salvaged v1 reference code lives under `salvaged/`. Active code (including `app.py`) must NEVER import from `salvaged/`.

## Stack Versions

### Backend
- Python 3.12+
- FastAPI >= 0.168.1
- DuckDB 2.0.1 LTS
- Pydantic v2 (with `pydantic-settings`)
- SciPy
- CCXT

### Frontend (`web/`)
- React 19.3
- TypeScript
- Vite 8.4
- Tailwind CSS 4.3 via `@tailwindcss/vite`
- TradingView Lightweight Charts 5.4 using the `addSeries` API with `attributionLogo: true`
- Dexie.js

## Dual-Mode Contract

| Mode | Storage & Data | Broker Execution |
|---|---|---|
| `QUANTLOOM_MODE=local` | SQLite + local Parquet + encrypted local BYO-broker vault | Local BYO-broker execution may be enabled (`QUANTLOOM_BROKER_EXECUTION_ENABLED`) |
| `QUANTLOOM_MODE=public` | Cloudflare R2 Parquet via DuckDB 2.0 Async I/O + browser IndexedDB via Dexie | Server broker vault/execution routes MUST return HTTP 403; `broker_execution_enabled` is ALWAYS `False` |

## Permanently Banned Features

Never add or reintroduce:
- Mandatory login walls or user-account authentication gates
- Billing, subscription tiers, payment webhooks, or pricing pages
- Community feeds, social tabs, or multi-project cloud workspaces
- The full Monaco coding IDE (`@monaco-editor/*` and IDE views)
- Docker Compose or PostgreSQL server requirements (QuantLoom v2.0 runs zero-server via DuckDB 2.0.1 LTS + Parquet + SQLite/IndexedDB)
- Unauthorized automated retail algo broadcasting (enforce 2026 SEBI/NSE compliance rules in Phase 17)

## DuckDB 2.0 Engineering Rules

- Never use global `duckdb.sql()` across FastAPI threads.
- Always open explicit per-operation `duckdb.connect()` contexts and close them deterministically.
- Keep bound-parameter queries on embedded connections.

## Phase Workflow (Required 4-Step Sequence)

1. **Contracts** — define schemas, interfaces, and mode/compliance boundaries first.
2. **Tests** — write failing tests covering the contracts and failure modes.
3. **Implementation** — build only the current phase's deliverables.
4. **Lint / License / Secret Gate** — run `ruff check .`, `pytest -q`, `scripts/check_licenses.py`, `pip-licenses --fail-on="GPL;AGPL;LGPL"`, `npm run build`, `npm test`, `npm run license-check`, and gitleaks secret scanning.

## Scope Discipline

Build only the deliverables of the current phase. Do not prematurely implement market providers, option chains, DuckDB tables, UI charts, or other future-phase features.
