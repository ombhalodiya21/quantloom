# QuantLoom v2.0 — Decision OS

**Local-First, Dual-Deploy Multi-Asset Decision OS** covering Indian stocks, Indian F&O, global indices, commodities, forex, US markets, cryptocurrency, and deep news/filings.

> **Status:** Phase 1 — Repo Freeze, Bloat Teardown, Clean-Room Scaffolding & AI Guardrails (`2.0.0-alpha.1`).

## Dual-Deploy Architecture

- **`QUANTLOOM_MODE=local`** — zero-server mode using SQLite, local Parquet files, DuckDB 2.0.1 LTS, and an encrypted local BYO-broker vault.
- **`QUANTLOOM_MODE=public`** — Cloudflare R2 Parquet queried via DuckDB 2.0 Async I/O, browser IndexedDB via Dexie.js, and server broker vault/execution routes that always return HTTP 403 (`broker_execution_enabled=False`).

## Stack

- **Backend:** Python 3.12+, FastAPI >=0.168.1, Pydantic v2, DuckDB 2.0.1 LTS, SciPy, CCXT
- **Frontend (`web/`):** React 19.3, TypeScript, Vite 8.4, Tailwind CSS 4.3 (`@tailwindcss/vite`), TradingView Lightweight Charts 5.4 (`addSeries` API, `attributionLogo: true`), Dexie.js

## Quick Start

```bash
python -m venv .venv
# Windows: .venv\Scripts\Activate.ps1  |  POSIX: source .venv/bin/activate
pip install -e ".[dev]"
uvicorn app:app --reload --port 8000
```

In a second terminal:

```bash
cd web
npm install
npm run dev
```

Open <http://localhost:5173>. The UI fetches live health from `GET /api/health`.

## Verification Gates

```bash
ruff check .
pytest -q
python scripts/check_licenses.py
pip-licenses --fail-on="GPL;AGPL;LGPL"

cd web
npm run build
npm test
npm run license-check
```

## Clean-Room, Licensing & Attribution

- QuantLoom is original clean-room code licensed under the [MIT License](LICENSE) (Copyright 2026 Om Bhalodiya).
- All Python and npm dependencies are permissive (MIT, Apache 2.0, BSD-3-Clause; zero GPL/AGPL/LGPL).
- Charting is powered by **TradingView Lightweight Charts** (Apache License 2.0, <https://www.tradingview.com>). Attribution is retained in the app footer and all chart instances must set `attributionLogo: true`. See [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).
- Salvaged v1 reference code lives in `salvaged/` and is never imported by active code.

## Educational & Non-SEBI-Advisory Disclaimer

QuantLoom is an educational, research, and decision-support tool only. Nothing in this software constitutes investment advice, a recommendation to buy or sell any security or derivative, portfolio management services, or a solicitation under applicable law. QuantLoom is **not** a SEBI-registered investment adviser, research analyst, or portfolio manager, and is not affiliated with or endorsed by SEBI, NSE, BSE, or any broker or exchange. Market data may be delayed, incomplete, or simulated. Quantitative outputs, backtests, signals, and AI briefings are hypothetical and do not guarantee future results. You are solely responsible for your trading decisions and compliance with all applicable laws, exchange rules, and SEBI/NSE regulations (including 2026 retail algo compliance requirements). Use at your own risk.
