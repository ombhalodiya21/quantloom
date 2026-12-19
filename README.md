<p align="center">
  <img src="web/public/logo.svg" alt="QuantLoom logo" width="84" />
</p>

<h1 align="center">QuantLoom v3.0</h1>

<p align="center"><strong>Local-First, Dual-Deploy Multi-Asset Market Intelligence &amp; Decision OS</strong></p>

<p align="center">
  Indian equities &amp; F&amp;O · Global indices · Commodities · Forex · US markets · Cryptocurrency · Macro, filings &amp; news
</p>

<p align="center">
  <code>MIT License</code> · <code>Python 3.12+</code> · <code>React 19.3</code> · <code>DuckDB 2.0.1 LTS</code> · <code>Zero login wall</code>
</p>

<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/media/hero-command-center-dark.png" />
    <source media="(prefers-color-scheme: light)" srcset="docs/media/hero-command-center-light.png" />
    <img src="docs/media/hero-command-center-light.png" alt="QuantLoom v3.0 Command Center showing the RELIANCE candlestick chart, Macro Pulse strip and Market Intelligence Dock" width="100%" />
  </picture>
</p>

<p align="center">
  <em>One workspace for price action, macro drivers, filings, fundamentals, option-chain analytics and payoff simulation.</em>
</p>

---

## Watch the 20-second walkthrough

![QuantLoom v3.0 walkthrough — Command Center, Macro Pulse, Flow & Map, F&O chain and Strategy Builder](docs/media/quantloom-walkthrough.gif)

**Prefer full quality?** [Download the HD walkthrough video (`quantloom-v3.0.0-demo.mp4`)](https://github.com/ombhalodiya21/quantloom/releases/download/v3.0.0/quantloom-v3.0.0-demo.mp4)

---

## The problem QuantLoom solves

| The everyday pain | How QuantLoom v3.0 solves it |
|---|---|
| Market data, filings, macro releases and fundamentals live in disconnected tabs across eight asset classes | A single Decision OS with eight canonical scopes (India, F&O, Indices, Commodities, Forex, US, Crypto, Macro/News), a canonical contract master and one command palette (`Ctrl+K`) |
| Data is stale but looks live; sources are opaque | Every REST response carries a provenance envelope (`source`, `tier`, `freshness`, `fetched_at`, `latency_ms`), surfaced as freshness dots, provenance badges and cache/feed status |
| Macro context is buried in scattered headlines | Always-on Macro Pulse strip (DXY, US 10Y, Brent, USDINR, India VIX, NIFTY, S&amp;P 500, Bitcoin) plus a deduplicated catalyst wire and central-bank/CPI calendar |
| Annual reports hide accounting quality issues | Fundamentals &amp; Forensic Quality panel with CFO/PAT cash quality, receivables divergence, leverage &amp; solvency, capital efficiency and insider/ownership checks, historical P/E and EV/EBITDA bands, and sector peers |
| Indian F&amp;O analytics require expensive terminals | NSE option chain with Black-Scholes Greeks, implied volatility, PCR, max pain, ATM straddle, expected move, four-quadrant OI buildup, strike-level dealer GEX call/put walls and automatic snapshot archival |
| Payoff, margin and regulatory costs are hard to sanity-check before trading | Multi-leg Payoff &amp; Margin Simulator with six presets, expiry and T+0 curves, multi-breakeven log-normal probability of profit, What-If spot/IV/DTE controls, net Greeks, 2026 margin estimate and STT/charges preview |
| Trading tools demand accounts, subscriptions or a cloud stack | Zero-login, zero-server runtime: opens at `http://127.0.0.1:8000` from SQLite + DuckDB 2.0.1 LTS + local Parquet, with an optional public deployment on Cloudflare R2 + browser IndexedDB |

---

## Screenshot gallery

| | |
|---|---|
| **Command Center — Black-Glass dark theme**<br>RELIANCE daily candlesticks + volume via TradingView Lightweight Charts, live `/ws/market` stream, Macro Pulse strip and Watchlist dock. | **Command Center — Daylight light theme**<br>Full theme parity with token-driven surfaces. |
| ![Command Center dark](docs/media/hero-command-center-dark.png) | ![Command Center light](docs/media/hero-command-center-light.png) |
| **Macro Pulse workspace**<br>Cross-asset drivers, deduplicated catalysts &amp; news wire with category/impact filters, and upcoming macro calendar. | **Fundamentals &amp; forensic quality**<br>Live forensic flags (cash quality, receivables divergence, leverage, capital efficiency), valuation bands and peer context. |
| ![Macro Pulse workspace](docs/media/macro-pulse-workspace.png) | ![Fundamentals forensics](docs/media/fundamentals-forensics.png) |
| **India F&amp;O — option chain &amp; dealer GEX**<br>NIFTY chain summary, call/put open-interest bars, strike-level GEX walls and the full Greeks/OI/buildup chain table. | **Payoff &amp; margin strategy simulator**<br>Iron Condor with T+0 vs expiry payoff curve, max profit/loss, breakevens, probability of profit, net Greeks, 2026 margin and STT preview. |
| ![India F&O option chain and GEX](docs/media/india-fno-gex-chain.png) | ![Payoff strategy simulator](docs/media/payoff-strategy-simulator.png) |

---

## Markets &amp; capabilities

| Scope | Canonical examples | Highlights |
|---|---|---|
| **India equities** | `NSE:RELIANCE`, `NSE:TCS`, `NSE:HDFCBANK` | Candlestick + volume charts across 1m–1d, watchlist, delivery-% 20-day spikes, FII/DII cash flows, fundamentals &amp; forensic quality |
| **Indian F&amp;O** | `NFO:NIFTY`, `NFO:BANKNIFTY` | Dynamic contract master with holiday-shifted expiries and expiry-specific lot sizes, option chain, Greeks/IV, PCR, max pain, dealer GEX, snapshots, multi-leg payoff simulator |
| **Global indices** | `IDX:SPX`, `IDX:NDX`, `IDX:DXY`, `IDX:INDIAVIX` | Index levels, macro risk gauges, shared chart workspace |
| **Commodities** | `COMEX:GC`, `COMEX:BZ` | Gold and Brent crude context with charts and macro linkage |
| **Forex** | `FX:USDINR` | USD/INR tracking alongside rates, crude and indices |
| **US markets** | `US:NVDA`, `US:AAPL` | SEC EDGAR filings (Form 4, 8-K, 10-Q), US fundamentals, macro calendar |
| **Cryptocurrency** | `CRYPTO:BTCUSDT` | 24×7 live ticks via the WebSocket stream and exchange data |
| **Macro, filings &amp; news** | `FRED:DGS10`, `FRED:DGS2`, `FRED:T10Y2Y`, `FRED:VIXCLS` | NSE official XML announcements, SEC EDGAR receipts, FRED series, RBI/FOMC/CPI calendar, cross-source deduplicated news wire |

### Dual-mode deployment

| | `QUANTLOOM_MODE=local` (default) | `QUANTLOOM_MODE=public` |
|---|---|---|
| **Storage** | Embedded DuckDB 2.0.1 LTS + local Parquet + SQLite WAL | Cloudflare R2 Parquet via DuckDB 2.0 Async I/O + browser IndexedDB (Dexie.js) |
| **State** | Local SQLite user state (watchlists, preferences) | Browser-local state through the same dual-mode adapter |
| **Broker vault &amp; execution** | Local BYO-broker hooks, opt-in via `QUANTLOOM_BROKER_EXECUTION_ENABLED` | Hard-locked: broker vault/execution routes return HTTP `403`, `broker_execution_enabled` is always `false` |
| **Run surface** | `http://127.0.0.1:8000` from a single FastAPI process | Static frontend + public data bucket; no server-side secrets |
| **Data tiers** | Tier 1 free feeds out of the box; optional Tier 2 BYO API keys via environment | Cached Parquet snapshots with the same provenance envelope |

### Design principles

- **Black-glass dark / crisp daylight light** themes with a shared token system and full theme parity.
- **Data first, chrome second** — tabular numerals, right-aligned numeric cells, explicit sign/color/badge combinations so meaning is never color-only.
- **Provenance everywhere** — every dataframe-like panel shows its source, tier, freshness and latency.
- **Censored noise, not news** — the Macro Pulse wire deduplicates overlapping headlines and exchange filings before display.
- **No dark patterns** — no login walls, no billing, no subscription tiers, no payment webhooks, no community feeds, no embedded IDE.

---

## Architecture

```mermaid
flowchart LR
    subgraph Sources["Data Sources"]
        NSE["NSE / BSE feeds<br/>bhavcopy, announcements, option chain"]
        YF["yfinance / CCXT / Binance"]
        FRED["FRED / SEC EDGAR / RSS"]
        USER["Local user state<br/>watchlists, theme"]
    end

    subgraph Backend["FastAPI backend (app.py + core/ + modules/)"]
        ROUTER["Cache-first feed router<br/>tier 1 free + tier 2 BYO keys"]
        CAL["Contract master &amp; market calendar<br/>expiries, lots, corporate actions"]
        FNO["F&amp;O engine<br/>Black-Scholes, GEX, margin, payoff"]
        FUND["Fundamentals &amp; forensic engine<br/>statements, ratios, bands, peers"]
        MACRO["Macro intelligence<br/>pulse, calendar, filings, RSS, dedupe"]
        STORE["Storage layer<br/>DuckDB 2.0.1 + Parquet + SQLite"]
        REST["REST /api/*<br/>envelope + error contract"]
        WS["WebSocket /ws/market<br/>tick hub"]
    end

    subgraph Frontend["React 19 + Vite + Tailwind decision workspace"]
        SHELL["App shell<br/>8 scopes, Ctrl+K palette, theme"]
        CHART["Lightweight Charts v5<br/>candles + volume"]
        DOCK["Intelligence Dock<br/>Catalysts / Fundamentals / Watchlist"]
        FNOUI["F&amp;O Command Center<br/>chain, GEX, strategy builder"]
        MACROUI["Macro Pulse workspace<br/>drivers, wire, calendar"]
    end

    NSE --> ROUTER
    YF --> ROUTER
    FRED --> ROUTER
    USER --> STORE
    ROUTER --> STORE
    STORE --> CAL
    STORE --> FNO
    STORE --> FUND
    STORE --> MACRO
    CAL --> REST
    FNO --> REST
    FUND --> REST
    MACRO --> REST
    ROUTER --> WS
    REST --> SHELL
    WS --> CHART
    WS --> SHELL
    SHELL --> CHART
    SHELL --> DOCK
    SHELL --> FNOUI
    SHELL --> MACROUI
```

### Repository layout

```text
quantloom/
├── app.py                         # FastAPI application: REST routes, WS hub, static web/dist serving
├── pyproject.toml                 # Python 3.12+, dependency and lint configuration
├── install.bat / run.bat          # Windows one-click setup and launcher
├── install.sh  / run.sh           # macOS / Linux one-click setup and launcher
├── .env.example                   # Environment template (copy to .env)
├── CHANGELOG.md                   # Release history
├── THIRD_PARTY_NOTICES.md         # Permissive-license attributions
├── LICENSE                        # MIT License (Copyright 2026 Om Bhalodiya)
├── data/                          # Static calendar, holiday and RSS-source fixtures
├── docs/
│   ├── API_CONTRACTS.md           # Envelope, error shape and /ws/market protocol contract
│   ├── BRAND_AND_UI.md            # Design tokens, typography and visual rules
│   └── media/                     # README screenshots and walkthrough GIF
├── core/
│   ├── config.py                  # Settings (mode, data dir, user agents, keys)
│   ├── contracts.py               # Canonical ids, instruments and schemas
│   ├── calendar.py / calendar_master.py / corp_actions.py
│   ├── feed_router.py             # Cache-first dual-mode feed routing
│   ├── registry.py                # Canonical instrument registry
│   ├── storage.py / user_db.py    # DuckDB + Parquet + SQLite WAL storage
│   ├── ws_hub.py                  # /ws/market subscription + broadcast hub
│   └── providers/                 # yfinance, Binance and provider adapters
├── modules/
│   ├── derivatives/               # BS Greeks, IV solver, GEX, NSE chain, margin, payoff, snapshots
│   ├── fundamentals/              # normalize, forensic engine, yfinance & SEC XBRL providers
│   ├── macro/                     # pulse, calendar events, FRED, SEC EDGAR, RSS, deduplicator
│   ├── flow/                      # delivery-% spikes and FII/DII flows
│   └── …                          # roadmap domain packages (alerts, journal, screener, tax ledger)
├── web/
│   ├── package.json               # React 19.3, Vite 8.4, Tailwind CSS 4.3, Lightweight Charts 5.4
│   ├── public/logo.svg            # Original QuantLoom mark
│   └── src/
│       ├── App.tsx                # Scope + workspace shell (Command Center, Macro Pulse, Flow & Map…)
│       ├── components/            # TopBar, MarketChart, MacroPulseStrip, IntelligenceDock,
│       │                          # FundamentalsPanel, OptionChainWorkspace, StrategyBuilderDrawer…
│       ├── hooks/                 # useMarketData, useTheme
│       ├── services/              # apiClient, wsClient, userStateAdapter, localDb
│       ├── types/workspace.ts     # Typed contracts for every payload
│       └── __tests__/             # Vitest + Testing Library suites
├── scripts/
│   ├── check_licenses.py          # Zero-GPL/AGPL/LGPL Python dependency gate
│   └── ingest_eod.py              # EOD bhavcopy ingestion helper
└── tests/                         # Pytest suites, one per domain
```

---

## Quick start

### One-click launchers

| Platform | Install | Launch |
|---|---|---|
| **Windows** | double-click `install.bat` (or run it in terminal) | double-click `run.bat` — builds the frontend if needed and opens `http://127.0.0.1:8000` |
| **macOS / Linux** | `./install.sh` | `./run.sh` — builds the frontend if needed and opens `http://127.0.0.1:8000` |

### Manual setup

```bash
# 1. Backend (Python 3.12+)
python -m venv .venv
# Windows: .venv\Scripts\Activate.ps1   |   macOS/Linux: source .venv/bin/activate
pip install -e ".[dev]"

# 2. Frontend production build (served by FastAPI at the same origin)
cd web
npm install
npm run build
cd ..

# 3. Configure and launch
cp .env.example .env            # optional: edit for BYO keys or public mode
uvicorn app:app --host 127.0.0.1 --port 8000
```

Open **<http://127.0.0.1:8000>**. No account or login is required. For frontend development with hot reload, run `npm run dev` inside `web/` and point it at the running backend.

### Environment variables

| Variable | Default | Purpose |
|---|---|---|
| `QUANTLOOM_MODE` | `local` | `local` (embedded SQLite/DuckDB/Parquet + local vault hooks) or `public` (R2 Parquet + IndexedDB, broker routes locked at HTTP 403) |
| `QUANTLOOM_DATA_DIR` | `data` | Directory for local SQLite, DuckDB and Parquet files |
| `QUANTLOOM_HOST` | `127.0.0.1` | Bind host for local server instructions/launchers |
| `QUANTLOOM_PORT` | `8000` | Bind port for local server instructions/launchers |
| `QUANTLOOM_BROKER_EXECUTION_ENABLED` | unset / `false` | Opt-in for local BYO-broker execution; ignored and forced `false` in `public` mode |
| `SEC_USER_AGENT` | `QuantLoom/3.0 (local-research@quantloom.local)` | Descriptive User-Agent required by SEC EDGAR; set your contact address |
| `RSS_USER_AGENT` | browser-style UA | User-Agent for NSE archive and news RSS hosts |
| `FRED_API_KEY` | unset | Optional Tier 2 FRED API key (Tier 1 fixtures/cache work without it) |
| `FINNHUB_API_KEY` | unset | Optional Tier 2 market-news/market-data key |
| `EODHD_API_KEY` | unset | Optional Tier 2 EOD historical data key |
| `R2_ACCOUNT_ID`, `R2_ACCESS_KEY_ID`, `R2_SECRET_ACCESS_KEY`, `R2_BUCKET`, `R2_PUBLIC_BASE_URL` | unset | Public-mode Cloudflare R2 Parquet bucket configuration |

Never commit `.env`; only `.env.example` belongs in version control.

---

## API &amp; WebSocket surface

Every JSON success response uses the envelope `{ "data": ..., "provenance": { "source", "tier", "freshness", "fetched_at", "latency_ms" }, "warnings": [] }`; every error uses `{ "error": { "code", "message", "retryable" } }`. See [`docs/API_CONTRACTS.md`](docs/API_CONTRACTS.md) for the full contract.

| Method | Endpoint | Purpose |
|---|---|---|
| `GET` | `/api/health` | Liveness, version and mode check |
| `GET` | `/api/market/instruments` | List canonical instruments |
| `GET` | `/api/market/bars` | OHLCV bars for a canonical id and timeframe |
| `GET` | `/api/calendar/status` | Market-session open/closed status by scope |
| `GET` | `/api/calendar/expiries` | Holiday-shifted derivative expiries |
| `GET` | `/api/calendar/contract-lot` | Expiry-specific contract lot size |
| `GET` / `POST` | `/api/system/feed-mode` | Read or switch feed mode |
| `GET` | `/api/macro/pulse` | Cross-asset macro driver strip |
| `GET` | `/api/macro/news` | Deduplicated catalyst &amp; news wire (filters: `canonical_id`, `category`, `impact`, `q`, `limit`) |
| `GET` | `/api/macro/calendar` | Upcoming macro events (`days_ahead`) |
| `POST` | `/api/macro/refresh` | Force refresh of macro / filings / news caches |
| `GET` | `/api/fundamentals/{canonical_id}` | Statements, ratios, forensic flags, valuation bands, ownership |
| `GET` | `/api/fundamentals/{canonical_id}/peers` | Same-sector peer comparison |
| `GET` / `POST` | `/api/state/watchlists` | List or add watchlist instruments |
| `DELETE` | `/api/state/watchlists/{canonical_id}` | Remove a watchlist instrument |
| `GET` | `/api/fno/chain` | Option chain: quotes, Greeks, IV, OI, PCR, max pain, dealer GEX |
| `GET` | `/api/fno/snapshots` | Archived 5-minute IST chain snapshots |
| `GET` | `/api/fno/payoff/presets` | Strategy preset metadata |
| `POST` | `/api/fno/payoff/simulate` | Multi-leg payoff, Greeks, margin and STT/charges simulation |
| `GET` | `/api/india/flow/delivery` | Delivery-% 20-day spike scanner |
| `GET` | `/api/india/flow/fii-dii` | FII / DII cash-market net flows |
| `WS` | `/ws/market` | JSON tick stream with `subscribe` / `unsubscribe` / `ping` |

---

## Verification gates

Run the full release gate before shipping any change:

```bash
# Backend
ruff check .
pytest -q
python scripts/check_licenses.py
pip-licenses --fail-on="GPL;AGPL;LGPL"

# Frontend
cd web
npm run build
npm test
npm run license-check

# Secrets
gitleaks detect --source . --no-git --verbose
```

---

## Roadmap

- **Shipped in v3.0.0** — Command Center + Macro Pulse + Flow &amp; Map, eight canonical scopes, dual-mode storage, Macro Pulse wire &amp; calendar, fundamentals forensics &amp; peers, India F&amp;O option chain with GEX, multi-leg payoff &amp; 2026 margin/STT simulator, one-click launchers.
- **Validation &amp; Replay** — signal validation and historical bar replay over the same canonical datasets used by the Command Center.
- **Risk &amp; Journal** — trade journal, risk budgeting and review workflows tied to local state.
- **Rule alerts** — WebSocket alert frames from the `/ws/market` channel contract.
- **Screener &amp; tax ledger** — cross-scope screening and a capital-gains ledger on local SQLite storage.

---

## License, attribution &amp; disclaimer

### License

QuantLoom is original clean-room software released under the [MIT License](LICENSE) · Copyright 2026 Om Bhalodiya.

### Third-party attribution

- All Python and npm dependencies are permissively licensed (MIT, Apache 2.0, BSD-3-Clause); the repository enforces **zero GPL/AGPL/LGPL** dependencies through `scripts/check_licenses.py`, `pip-licenses --fail-on="GPL;AGPL;LGPL"` and `npm run license-check`.
- Charts are rendered with **TradingView Lightweight Charts™** (Apache License 2.0, <https://www.tradingview.com>). Every chart instance sets `attributionLogo: true` and the visible footer credit reads *TradingView Lightweight Charts attribution — tradingview.com*.
- The full list of dependency attributions is maintained in [`THIRD_PARTY_NOTICES.md`](THIRD_PARTY_NOTICES.md).

### Educational &amp; non-SEBI-advisory disclaimer

QuantLoom is an educational, research and decision-support tool only. Nothing in this software constitutes investment advice, a recommendation to buy or sell any security or derivative, portfolio management services, or a solicitation under applicable law. QuantLoom is **not** a SEBI-registered investment adviser, research analyst or portfolio manager, and is not affiliated with or endorsed by SEBI, NSE, BSE, or any broker or exchange. Market data may be delayed, incomplete or simulated. Quantitative outputs, forensic flags, valuation bands, payoff simulations, margin estimates and backtests are hypothetical and do not guarantee future results. Margin, STT and other charges shown are educational estimates — verify SPAN/ELM and statutory rates with your broker and current SEBI/NSE circulars before placing orders. You are solely responsible for your trading decisions and for compliance with all applicable laws, exchange rules and SEBI/NSE regulations (including 2026 retail algo compliance requirements). Use at your own risk.
