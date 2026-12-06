<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/assets/quantloom-banner-dark.png" />
    <source media="(prefers-color-scheme: light)" srcset="docs/assets/quantloom-banner-light.png" />
    <img alt="QuantLoom — Quantitative Research & Algorithmic Execution IDE" src="docs/assets/quantloom-banner-dark.png" width="100%" />
  </picture>
</p>

<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/assets/quantloom-lockup-dark.png" />
    <source media="(prefers-color-scheme: light)" srcset="docs/assets/quantloom-lockup-light.png" />
    <img alt="QuantLoom Lockup" src="docs/assets/quantloom-lockup-dark.png" width="240" />
  </picture>
</p>

<p align="center">
  <strong>Clean-room, BYOK quantitative research IDE, zero-lookahead backtester, async paper trading engine, and SEBI/global risk-guarded live execution workstation.</strong>
</p>

<p align="center">
  <a href="LICENSE"><img src="https://img.shields.io/badge/License-MIT-2563EB.svg" alt="MIT License" /></a>
  <a href=".github/workflows/ci.yml"><img src="https://img.shields.io/badge/CI-GitHub%20Actions-06B6D4.svg" alt="QuantLoom CI" /></a>
  <img src="https://img.shields.io/badge/Python-3.11%2B-3776AB.svg" alt="Python 3.11+" />
  <img src="https://img.shields.io/badge/FastAPI-Async-009688.svg" alt="FastAPI" />
  <img src="https://img.shields.io/badge/Next.js-15%20%2F%20TypeScript-0D1117.svg" alt="Next.js 15" />
  <img src="https://img.shields.io/badge/Docker-Multi--Arch%20Ready-2496ED.svg" alt="Docker Ready" />
  <a href="https://codespaces.new/ombhalodiya21/quantloom"><img src="https://img.shields.io/badge/Open%20in-GitHub%20Codespaces-2563EB.svg" alt="Open in GitHub Codespaces" /></a>
</p>

---

## Overview

**QuantLoom** unifies institutional-grade quantitative strategy development, event-driven historical replay, real-time paper brokerage simulation, and risk-gated live execution inside a self-hosted monorepo:

- **Zero Look-Ahead Backtesting:** Chronological `t -> t+1` execution inside an AST-validated subprocess sandbox (`Decimal` ledger math, slippage bps, Binance/Kotak statutory tax models, NumPy/Pandas Tear Sheets, and full tracebacks on syntax/runtime bugs).
- **AI Strategist & 4-Gate Validation Pipeline:** Dual-mode generator ($0 offline deterministic Local Quantitative Synthesizer + optional BYOK Gemini / OpenRouter / Ollama) gated by 4-window Walk-Forward Optimization (`70/30`), `1.5x` friction stress testing, 1,000-iteration Monte Carlo drawdown resampling, and Statistical Edge Scorecard (`PAPER-READY` vs `REJECTED: OVERFIT / WEAK EDGE`).
- **Live & Simulated Market Feeds:** Multiplexed WebSocket fan-out supporting Binance public spot streams (zero keys needed), Alpaca IEX, Finnhub (429 backoff + 50-symbol WS tier), and Kotak Neo (Indian NSE/BSE/NFO).
- **Async Paper Trading Engine:** SQLAlchemy async ledger (`SQLite` or `PostgreSQL`) supporting `MARKET`, `LIMIT`, `STOP_LOSS`, and OCO `BRACKET` orders matched against live ticks, plus managed **Paper-Live** strategy tasks with `WS /ws/logs/{run_id}` streaming.
- **Institutional Risk Guardrails & Vault:** Fernet-encrypted BYOK credential vault, `SecretScrubberFilter` structured log redaction, mandatory pre-trade `RiskManager` (max qty, max notional, daily loss circuit breaker, orders/sec cap, duplicate debounce), Kotak Neo SEBI static IPv4 pre-flight check + token bucket `< 10 orders/s`, and a top-bar **Emergency Kill Switch** with immutable audit logging.

---

## Architecture

```mermaid
flowchart LR
  UI["Next.js 15 IDE + Lightweight Charts + Monaco"] -->|HTTP & WS| CADDY["Caddy TLS / Reverse Proxy"]
  CADDY -->|/api & /ws| API["FastAPI Core Engine"]
  CADDY -->|/| UI
  API --> HUB["MarketDataRegistry (Multiplexed WS Hub)"]
  HUB --> BIN["Binance Public / Live / Testnet"]
  HUB --> ALP["Alpaca IEX / Paper"]
  HUB --> FIN["Finnhub REST & WS"]
  HUB --> KN["Kotak Neo (SFeed + Static IP + Rate Limiter)"]
  API --> BT["Sandboxed Event Backtester (AST + Subprocess)"]
  API --> PAPER["Async Paper Matching Engine (Decimal + SQLAlchemy)"]
  API --> RISK["Pre-Trade RiskManager + Fernet Vault + Audit Log"]
  RISK --> BIN
  RISK --> KN
```

---

## Execution Modes Comparison

| Capability | Backtest | AI Strategist | Paper | Live |
|---|---|---|---|---|
| **Market Data Source** | Historical UTC OHLCV bars | Extended OHLCV history (`600-1000` bars) | Live WebSocket ticks (`MarketDataRegistry`) | Live broker feeds & `SFeed` |
| **Execution / Validation** | Strict `t` signal -> `t+1` open/limit fill | 4-Window WFO (`70/30`), `1.5x` Stress, 1,000x Monte Carlo, Scorecard | Immediate `MARKET` + live tick-matched `LIMIT` / `STOP_LOSS` / `BRACKET` | Live venue matching via `BaseBroker` |
| **Accounting Precision** | Exact `Decimal` cash/notional/PnL + Pandas tear sheet | Honest `PAPER-READY` vs `REJECTED` gating (no fabricated metrics) | Exact `Decimal` ledger persisted in async SQLite/PostgreSQL | Venue balances & real-time positions |
| **Sandbox / Isolation** | AST allow-list + isolated worker subprocess + timeout | Offline `$0` Quant Synthesizer + optional BYOK Gemini/OpenRouter/Ollama | Sandboxed persistent `live_worker` + managed async task | Mandatory `RiskManager` middleware on every order |
| **Venues Supported** | Any configured provider / synthetic series | All equity, crypto & index symbols | QuantLoom Local (`USD`/`INR`), Binance Spot Testnet, Alpaca Paper | Binance Spot Live/Testnet, Kotak Neo (`CNC`/`MIS`/`NRML`), Extensible Plugins |
| **Safety Controls** | Zero look-ahead + syntax/runtime traceback isolation | Never auto-deploys live capital | Kill Switch halts tasks + cancels working paper orders | Pre-trade caps, duplicate debounce, SEBI Static IP check, double-confirmed Flatten |

---

## 60-Second Zero-Key Quickstart (Binance Public `BTCUSDT`)

Try QuantLoom immediately without creating an account or entering any exchange API keys — market data streams directly from Binance public spot endpoints (`provider: auto`):

1. Start the stack (`docker compose up --build` or the local dev commands below) and open `http://localhost:3000`.
2. Keep the default **`BTCUSDT`** (`1h`) chart and **`EMA Crossover`** template (`EmaCrossoverStrategy`, 9/21 EMA) loaded in the Monaco Editor.
3. Click **Run Backtest** to execute chronological `t -> t+1` replay inside the AST sandbox and inspect the **Tear Sheet** KPIs, equity curve, and chart markers — or open **AI Strategist** and click **Generate & Validate Strategy** (`Mode B` offline Local Quantitative Synthesizer) for 4-window Walk-Forward + 1,000-run Monte Carlo validation with `$0` LLM cost.

Or trigger a zero-key sandbox backtest directly via the FastAPI endpoint:

```bash
curl -sS -X POST http://127.0.0.1:8000/api/v1/backtest/run \
  -H "Content-Type: application/json" \
  -d '{
    "symbol": "BTCUSDT",
    "timeframe": "1h",
    "provider": "auto",
    "limit": 120,
    "initial_capital": 100000,
    "code": "from app.backtest.strategy import BarEvent, Strategy, StrategyContext\n\nclass QuickstartEma(Strategy):\n    def on_bar(self, context: StrategyContext, bar: BarEvent) -> None:\n        if len(context.history) < 21:\n            return\n        closes = [b.close for b in context.history]\n        fast = sum(closes[-9:]) / 9.0\n        slow = sum(closes[-21:]) / 21.0\n        qty = context.positions.get(context.symbol, 0.0)\n        if fast > slow and qty <= 0:\n            self.buy(context.symbol, round((context.cash * 0.5) / bar.close, 4))\n        elif fast < slow and qty > 0:\n            self.sell(context.symbol, qty)\n"
  }' | python3 -m json.tool | head -n 30
```

---

## Workstation Preview (Capture Slots)

> Reserved capture slots in [`docs/screenshots/`](docs/screenshots/README.md) — ready to be swapped for live `1920x1080` PNG captures:

| IDE Workspace & Live Chart | Quantitative Tear Sheet | Paper & Emergency Kill Switch |
|---|---|---|
| ![QuantLoom IDE Workspace](docs/screenshots/ide-workspace.svg) | ![QuantLoom Tear Sheet](docs/screenshots/tear-sheet.svg) | ![QuantLoom Emergency Kill Switch](docs/screenshots/kill-switch.svg) |

---

## 5-Minute Local Docker Setup

1. **Clone & configure environment variables:**
   ```bash
   git clone https://github.com/ombhalodiya21/quantloom.git quantloom
   cd quantloom
   cp .env.example .env
   ```
2. **Generate a Fernet `MASTER_ENCRYPTION_KEY`** (never commit `.env`):
   ```bash
   python3 -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
   ```
   Paste the output into `.env` as `MASTER_ENCRYPTION_KEY=<generated-key>`.
3. **Start both services:**
   ```bash
   docker compose up --build
   ```
4. **Open the IDE:**
   - Workspace IDE: `http://localhost:3000`
   - Broker BYOK Vault: `http://localhost:3000/settings/brokers`
   - FastAPI Health / Docs: `http://localhost:8000/health` & `http://localhost:8000/docs`

### Local Development (Without Docker)

**Backend — macOS / Linux (`bash` / `zsh`):**

```bash
cd backend
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
uvicorn app.main:app --reload --port 8000
```

**Backend — Windows (PowerShell):**

```powershell
cd backend
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
uvicorn app.main:app --reload --port 8000
```

**Frontend — All Platforms (`Node.js 20+`):**

```bash
cd frontend
npm install
npm run dev
```

---

## $0 Oracle Cloud Always Free Deployment (Static IPv4 for Kotak Neo / SEBI Rules)

Indian brokers (including Kotak Neo under SEBI 2026 retail algo guidelines) require API orders to originate from a **whitelisted static IPv4 address** alongside daily TOTP + MPIN authentication. You can run QuantLoom 24/7 for **$0/month** on an **Oracle Cloud Infrastructure (OCI) Always Free ARM64 VM**:

1. **Provision an Always Free ARM64 VM (`VM.Standard.A1.Flex`):**
   - Create an OCI Compute instance using the **Always Free** **`VM.Standard.A1.Flex`** (`ARM64`, Ubuntu 24.04 LTS — recommended **2–4 OCPUs, 12–24 GB RAM**).
   - Do **not** deploy the full Docker stack (FastAPI + Next.js + Caddy + SQLite/Postgres) onto 1 GB RAM micro instances; full-stack builds and runtime headroom require A1.Flex memory.
2. **Configure a 4 GB Swapfile (Recommended Headroom):**
   ```bash
   sudo fallocate -l 4G /swapfile
   sudo chmod 600 /swapfile
   sudo mkswap /swapfile
   sudo swapon /swapfile
   echo '/swapfile none swap sw 0 0' | sudo tee -a /etc/fstab
   sudo sysctl -w vm.swappiness=10
   ```
3. **Attach a Reserved Static Public IPv4:**
   - In OCI Console → **Networking → IP Management → Reserved Public IPs**, reserve a permanent public IPv4 address and attach it to your VM's VNIC.
   - Whitelist this exact static IPv4 in your broker developer portal (e.g., Kotak Neo) and set `whitelisted_static_ip` in QuantLoom Broker Credentials.
4. **Open Firewall Ports (`80` and `443`):**
   - In OCI VCN Security List, allow inbound TCP `80` and `443` from `0.0.0.0/0` (Caddy obtains free Let's Encrypt HTTPS certificates automatically).
   - Inside Ubuntu, open `80/tcp` and `443/tcp` (`sudo ufw allow 80,443/tcp` or `iptables`), then install Docker Engine & Docker Compose v2.
5. **Run Pre-Flight Check, Configure `.env` & Launch `docker-compose.prod.yml`:**
   ```bash
   cp .env.example .env
   # Set QUANTLOOM_DOMAIN=quant.yourdomain.com
   # Set NEXT_PUBLIC_API_URL=https://quant.yourdomain.com
   # Set CORS_ORIGINS=["https://quant.yourdomain.com"]
   # Set EXPECTED_STATIC_IPV4=<your-oci-reserved-static-ipv4>
   # Set MASTER_ENCRYPTION_KEY=<32-byte-fernet-key>
   # Set QUANTLOOM_API_TOKEN=<strong-random-bearer-token>
   docker compose -f docker-compose.prod.yml up -d --build
   python3 scripts/preflight_check.py
   ```
   Caddy uses the root `./Caddyfile` to automatically terminate Let's Encrypt HTTPS for `QUANTLOOM_DOMAIN` with HSTS/frame security headers, proxy `/api/*` and WebSockets (`/ws/*`) to FastAPI, and serve Next.js standalone on `/`. Schedule `./scripts/backup_db.sh` via cron for automated 7-day rolling snapshots.

### Deploy via Pre-Built GHCR Images ($0 Setup)

Pulls `ghcr.io/ombhalodiya21/quantloom-backend` and `ghcr.io/ombhalodiya21/quantloom-frontend` multi-arch (`linux/amd64`, `linux/arm64`) images:

```bash
export GITHUB_OWNER=ombhalodiya21
export IMAGE_TAG=v1.0.0   # or latest
make prod-pull
```

### Operator `Makefile` Commands

| Target | Purpose |
|---|---|
| `make dev` | Start hot-reload development containers (`:3000` UI, `:8000` API) |
| `make prod-up` / `make prod-down` | Start / stop production Caddy HTTPS + isolated bridge stack |
| `make prod-pull` | Pull latest multi-arch GHCR images & recreate containers |
| `make logs` | Tail structured JSON logs with timestamps |
| `make test` | Run backend pytest & frontend checks inside clean containers |
| `make preflight` | Verify `.env`, Fernet key, DB access & Kotak Neo static IPv4 |
| `make backup` / `make restore` | Snapshot SQLite/PostgreSQL with 7-day rolling retention |
| `make clean` | Prune dangling images/build cache (preserves persistent volumes) |

---

## Broker Plugin Contribution Guide

All live brokers implement `BaseBroker` in [`backend/app/brokers/base.py`](backend/app/brokers/base.py) and register with `broker_plugin_registry` in [`backend/app/brokers/__init__.py`](backend/app/brokers/__init__.py). You can easily add **Zerodha Kite**, **Interactive Brokers**, **Upstox**, or **Dhan**:

```python
from app.brokers.base import BaseBroker, BrokerOrderRequest, BrokerOrderResult
from app.brokers import BrokerPluginSpec, broker_plugin_registry

class ZerodhaKiteBroker(BaseBroker):
    broker_id = "zerodha_kite"
    display_name = "Zerodha Kite Connect"
    supported_asset_classes = ("IN_EQUITY", "IN_FNO")

    async def connect(self): ...
    async def disconnect(self): ...
    async def get_balances(self): ...
    async def get_positions(self): ...
    async def place_order(self, order: BrokerOrderRequest) -> BrokerOrderResult: ...
    async def modify_order(self, order_id, changes): ...
    async def cancel_order(self, order_id, symbol=None): ...
    async def get_order_book(self, symbol, depth=10): ...
    async def health_check(self): ...

broker_plugin_registry.register(
    BrokerPluginSpec(
        broker_id="zerodha_kite",
        display_name="Zerodha Kite Connect",
        asset_classes=("IN_EQUITY", "IN_FNO"),
        supports_testnet=False,
        requires_static_ip=True,
        factory=ZerodhaKiteBroker,
    )
)
```

---

## Security & Sandbox Architecture

- **Strategy Code Isolation:** User strategy scripts are validated via strict AST allow-lists and executed inside isolated subprocesses with clean environments, restricted builtins, and CPU/memory/timeout limits.
- **Credential Encryption:** Broker API secrets, TOTP keys, and MPINs are encrypted at rest with `cryptography.fernet` (`MASTER_ENCRYPTION_KEY`) and never returned in API responses.
- **Vulnerability Reporting:** See [SECURITY.md](SECURITY.md) or open a [private GitHub Security Advisory](https://github.com/ombhalodiya21/quantloom/security/advisories/new) for sensitive disclosures. Do not commit `.env`, `.db`, or `.sqlite` artifacts.

---

## Contributing & Changelog

- **Contributing Guide:** See [CONTRIBUTING.md](CONTRIBUTING.md) for branch naming, backend/frontend quality checks, and the Broker Plugin PR checklist.
- **Release History:** See [CHANGELOG.md](CHANGELOG.md) for `v1.0.0` baseline notes and `[Unreleased] / v1.1.0` changes.

---

## Author & Ownership

**QuantLoom** is designed, built, and solely maintained by **Om Bhalodiya** ([@ombhalodiya21](https://github.com/ombhalodiya21)) — Copyright (c) 2026 **Om Bhalodiya**.

---

## Legal, Attribution & Risk Disclaimer

- **License:** Released under the [MIT License](LICENSE) (`Copyright (c) 2026 Om Bhalodiya`).
- **Third-Party Attributions:** See [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md) (including TradingView Lightweight Charts under Apache-2.0, Monaco Editor under MIT, FastAPI, Next.js, and Google Fonts under SIL OFL 1.1).
- **Important Risk Disclaimer:** See [DISCLAIMER.md](DISCLAIMER.md). QuantLoom is open-source research and automation software — **NOT** financial advice, **NOT** a SEBI-registered investment advisor or broker, and users remain solely responsible for compliance (including SEBI static IP / TOTP regulations and exchange market-data agreements) when trading with their own API keys.
