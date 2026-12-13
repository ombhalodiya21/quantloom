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
  <strong>Self-hostable, clean-room BYOK quantitative research IDE, zero-lookahead <code>Decimal</code> backtester, sandboxed research notebooks, 4-gate optimizer &amp; LoomAgent copilot, and risk-guarded Prop-Desk live execution workstation.</strong>
</p>

<p align="center">
  <img src="https://img.shields.io/badge/Release-v2.2.0-10B981.svg" alt="QuantLoom v2.2.0" />
  <a href="LICENSE"><img src="https://img.shields.io/badge/License-MIT-2563EB.svg" alt="MIT License" /></a>
  <a href=".github/workflows/ci.yml"><img src="https://img.shields.io/badge/CI-GitHub%20Actions-06B6D4.svg" alt="QuantLoom CI" /></a>
  <img src="https://img.shields.io/badge/Python-3.11%2B-3776AB.svg" alt="Python 3.11+" />
  <img src="https://img.shields.io/badge/FastAPI-Async-009688.svg" alt="FastAPI" />
  <img src="https://img.shields.io/badge/Next.js-15%20%2F%20TypeScript-111318.svg" alt="Next.js 15" />
  <img src="https://img.shields.io/badge/Docker-Multi--Arch%20Ready-2496ED.svg" alt="Docker Ready" />
  <a href="https://codespaces.new/ombhalodiya21/quantloom"><img src="https://img.shields.io/badge/Open%20in-GitHub%20Codespaces-F98309.svg" alt="Open in GitHub Codespaces" /></a>
</p>

---

## Dual-Theme Visual Tour (Auto Dark & Light Mode)

QuantLoom renders cleanly in both **Institutional Dark** (`#111318` canvas / `#F98309` brand accent) and **Clinical Light** (`#F6F7F9` canvas / `#D96B00` brand accent) via semantic CSS design tokens synced across Monaco Editor and TradingView Lightweight Charts — GitHub automatically matches your system theme below:

### Strategy IDE & Workstation (`/lab/[projectId]`)
<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/media/screenshots/lab-workstation-dark.png" />
    <source media="(prefers-color-scheme: light)" srcset="docs/media/screenshots/lab-workstation-light.png" />
    <img alt="QuantLoom Strategy Workstation IDE" src="docs/media/screenshots/lab-workstation-dark.png" width="100%" />
  </picture>
</p>

### Prop-Desk Live Execution Suite (`/live/[deploymentId]`)
<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/media/screenshots/live-propdesk-dark.png" />
    <source media="(prefers-color-scheme: light)" srcset="docs/media/screenshots/live-propdesk-light.png" />
    <img alt="QuantLoom Prop-Desk Live Results Dashboard" src="docs/media/screenshots/live-propdesk-dark.png" width="100%" />
  </picture>
</p>

### Landing Portal (`/`)
<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/media/screenshots/landing-dark.png" />
    <source media="(prefers-color-scheme: light)" srcset="docs/media/screenshots/landing-light.png" />
    <img alt="QuantLoom Dual-Theme Landing Portal" src="docs/media/screenshots/landing-dark.png" width="100%" />
  </picture>
</p>

### Specialized Quant & Execution Modules

| Visual Bracket / OCO Ladder | 2D Parameter Sensitivity Heatmap |
|---|---|
| ![Visual Bracket OCO Modal](docs/media/screenshots/bracket-oco-modal.png) | ![Optimizer 2D Sensitivity Heatmap](docs/media/screenshots/optimizer-heatmap.png) |

| Parallel Research Pipeline (`/pipeline`) | Sandboxed Research Notebook (`/research`) | Data Library & Catalog (`/data`) |
|---|---|---|
| ![Research Pipeline Kanban](docs/media/screenshots/pipeline-kanban.png) | ![Sandboxed Research Notebook](docs/media/screenshots/pipeline-notebook.png) | ![Data Library & Datasets Marketplace](docs/media/screenshots/docs-samples-data.png) |

---

## Feature Walkthroughs (Recorded Live Demos)

### 1. Strategy Workstation, Zero-Lookahead Backtest, Tear Sheet & LoomAgent Copilot
![Workstation Backtest & LoomAgent Demo](docs/media/demos/01-workstation-backtest-agent.gif)

### 2. Parameter Optimizer 2D Heatmap, Pipeline Kanban & Sandboxed Research Notebook
![Optimizer Pipeline & Notebook Demo](docs/media/demos/02-optimizer-and-notebook.gif)

### 3. Prop-Desk Live Suite, Telemetry Tabs & Visual Bracket OCO Builder
![Prop-Desk Live Suite & Bracket OCO Demo](docs/media/demos/03-live-propdesk-and-bracket.gif)

---

## Full Platform Capabilities (`v2.2.0`)

| Suite | Highlights |
|---|---|
| **Quant Strategy IDE (`/lab`)** | Locked `48px / 1fr / 28px` Swiss-grid workstation with collapsible left watchlist/workspace rails, Monaco Python editor with AST diagnostics, Visual Strategy Rule-Block Builder, TradingView Lightweight Charts with synchronized bar-by-bar **Market Replay**, Level-2 depth ladder, Quick-Trade Ticket, and `Ctrl+K` Command Palette. |
| **Backtest Engine & Reports (`/backtests`)** | Strict chronological `t -> t+1` replay with pure `Decimal` cash/price/fee/tax math (`decimal_utils.py`, Binance Spot/Perp + India April-2026 STT/stamp/SEBI/GST statutory breakdown), SHA-256 strategy/dataset attestation, persistent run comparison, and self-contained HTML/Print PDF tear sheets. |
| **Parameter Optimizer & 4-Gate AI (`/optimize`)** | Grid & DEAP Genetic optimizer sweeps (`WebSocket` live trial stream), 2D sensitivity heatmaps, Deflated Sharpe Ratio (DSR) & Probability of Backtest Overfitting (PBO), 4-window Walk-Forward Optimization (`70/30`), `1.5x` friction stress, 1,000-run Monte Carlo drawdown check, and strict `PAPER-READY` vs `REJECTED` gating. |
| **Research Notebooks & Pipeline (`/research`, `/pipeline`)** | Isolated Python cells with pre-injected `ql_data.ohlcv()` across Binance/Kotak/Alpaca/Synthetic, Pandas/NumPy/Lightweight Charts outputs, valid `nbformat v4` `.ipynb` import/export, and cross-market Hypothesis Kanban tracking. |
| **Prop-Desk Live Suite & Bracket OCO (`/live`)** | Real-time Live Equity vs Backtest Baseline `±1σ / ±2σ` drift cone, 8-KPI Objectives strip, Profit/Loss tick histogram, Risk LED pill (`low`/`medium`/`high`/`critical`), Visual Bracket OCO Risk/Reward ladder, crash auto-restart watchdog, double step-up confirmation, and Emergency Kill Switch. |
| **Zero-Trust Auth & Security (`/login`, `/signup`, `/settings`)** | Argon2id password hashing, email verification, FIDO2/WebAuthn Passkeys, RFC 6238 TOTP 2FA, Google/GitHub OAuth2, scoped API tokens, per-user SlowAPI rate limiting, Global Admin Console (`/admin`), GDPR JSON export/erasure, `MultiFernet` vault, and `SecretScrubberFilter`. |
| **Data, Community & Education (`/data`, `/strategies`, `/docs`, `/learn`, `/samples`)** | 5-category Data Quality & NFO Options/Parquet (`pyarrow`) marketplace, `nh3`-sanitized DSR leaderboard & community forum, markdown docs (`Ctrl+K`), learning tracks, and 21 runnable sample strategies. |
| **Broker Integrations & Compliance** | Encrypted BYOK vault (`SettingsPanel`), Binance Spot/Testnet + 2026 WS API (`userDataStream.subscribe.signature`), Kotak Neo SEBI 2026 guardrails (IPv4-only egress, static IPv4 pre-flight, `< 10 orders/s` rate cap, `algo_id`, MPP limit collar, F&O freeze-qty slicing, IST hours), Alpaca IEX/Paper, Finnhub, and extensible `BaseBroker` SDK. |

---

## Architecture

```mermaid
flowchart LR
  UI["Next.js 15 IDE + Lightweight Charts + Monaco"] -->|HTTP & WS| CADDY["Caddy TLS / Reverse Proxy"]
  CADDY -->|/api & /ws| API["FastAPI Core Engine"]
  CADDY -->|/| UI
  API --> HUB["MarketDataRegistry (Multiplexed WS Hub)"]
  HUB --> BIN["Binance Public / Live / Testnet (2026 WS API)"]
  HUB --> ALP["Alpaca IEX / Paper"]
  HUB --> FIN["Finnhub REST & WS"]
  HUB --> KN["Kotak Neo (SFeed + Static IPv4 + Rate Limiter)"]
  API --> BT["Sandboxed Event Backtester & Notebooks (AST + Subprocess)"]
  API --> PAPER["Async Paper & Live Reconciler (Decimal + SQLAlchemy)"]
  API --> RISK["Pre-Trade RiskManager + MultiFernet Vault + Audit Log"]
  RISK --> BIN
  RISK --> KN
```

---

## Execution Modes Comparison

| Capability | Backtest | AI Strategist & 4-Gate | Paper | Live |
|---|---|---|---|---|
| **Market Data Source** | Historical UTC OHLCV bars | Extended OHLCV history (`600-1000` bars) | Live WebSocket ticks (`MarketDataRegistry`) | Live broker feeds & `SFeed` |
| **Execution / Validation** | Strict `t` signal -> `t+1` open/limit fill | 4-Window WFO (`70/30`), `1.5x` Stress, 1,000x Monte Carlo, Scorecard | Immediate `MARKET` + live tick-matched `LIMIT` / `STOP_LOSS` / `BRACKET` | Live venue matching via `BaseBroker` |
| **Accounting Precision** | Exact `Decimal` cash/notional/PnL + Pandas tear sheet | Honest `PAPER-READY` vs `REJECTED` gating (no fabricated metrics) | Exact `Decimal` ledger persisted in async SQLite/PostgreSQL | Venue balances & real-time positions |
| **Sandbox / Isolation** | AST allow-list + isolated worker subprocess + timeout | Offline `$0` Quant Synthesizer + optional BYOK Gemini/OpenRouter/Ollama | Sandboxed persistent `live_worker` + managed async task | Mandatory `RiskManager` middleware on every order |
| **Venues Supported** | Any configured provider / synthetic series | All equity, crypto & index symbols | QuantLoom Local (`USD`/`INR`), Binance Spot Testnet, Alpaca Paper | Binance Spot Live/Testnet, Kotak Neo (`CNC`/`MIS`/`NRML`), Extensible Plugins |
| **Safety Controls** | Zero look-ahead + syntax/runtime traceback isolation | Never auto-deploys live capital | Kill Switch halts tasks + cancels working paper orders | Pre-trade caps, duplicate debounce, SEBI Static IP check, double-confirmed Flatten |

---

## 60-Second Zero-Key Quickstart (Binance Public `BTCUSDT`)

Try QuantLoom immediately without creating an exchange account or entering any API keys — market data streams directly from Binance public spot endpoints (`provider: auto`):

1. Start the stack (`docker compose up --build` or the local dev commands below) and open `http://localhost:3000`.
2. Sign up (or open **Samples** / **Docs**), launch `/lab`, and keep **`BTCUSDT`** (`1h`) + **`EMA Crossover`** loaded in Monaco.
3. Click **Run Backtest** to execute chronological `t -> t+1` replay inside the AST sandbox and inspect the **Tear Sheet** KPIs, equity curve, and chart markers — or open **LoomAgent** / **4-Gate AI** for Walk-Forward + 1,000-run Monte Carlo validation.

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
   - Landing & Workspace IDE: `http://localhost:3000`
   - Broker BYOK Vault: `http://localhost:3000/settings/brokers`
   - FastAPI Health / OpenAPI Docs: `http://localhost:8000/health` & `http://localhost:8000/docs`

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
   - Create an OCI Compute instance using **Always Free** **`VM.Standard.A1.Flex`** (`ARM64`, Ubuntu 24.04 LTS — recommended **2–4 OCPUs, 12–24 GB RAM**).
   - Do **not** deploy the full Docker stack onto 1 GB RAM micro instances; full-stack builds and runtime headroom require A1.Flex memory.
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
   Caddy uses the root [`Caddyfile`](Caddyfile) to automatically terminate Let's Encrypt HTTPS for `QUANTLOOM_DOMAIN` with HSTS/frame security headers, proxy `/api/*` and WebSockets (`/ws/*`) to FastAPI, and serve Next.js standalone on `/`. Schedule `./scripts/backup_db.sh` via cron for automated 7-day rolling snapshots.

### Deploy via Pre-Built GHCR Images ($0 Setup)

Pulls `ghcr.io/ombhalodiya21/quantloom-backend` and `ghcr.io/ombhalodiya21/quantloom-frontend` multi-arch (`linux/amd64`, `linux/arm64`) images:

```bash
export GITHUB_OWNER=ombhalodiya21
export IMAGE_TAG=v2.2.0   # or latest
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

- **Strategy & Notebook Isolation:** User strategies and notebook cells are validated via strict AST allow-lists and executed inside isolated subprocesses with scrubbed environments, restricted builtins, and CPU/memory/timeout limits.
- **Credential Encryption & Rotation:** Broker API secrets, TOTP keys, and MPINs are encrypted at rest with `MultiFernet` (`MASTER_ENCRYPTION_KEY`) and scrubbed from all structured logs via `SecretScrubberFilter`.
- **Vulnerability Reporting:** See [SECURITY.md](SECURITY.md) or open a [private GitHub Security Advisory](https://github.com/ombhalodiya21/quantloom/security/advisories/new) for sensitive disclosures. Do not commit `.env`, `.db`, or `.sqlite` artifacts.

---

## Local CLI (`ql`)

QuantLoom ships a clean-room Typer + Rich terminal workflow in `cli/`:

```bash
pip install -e ./cli
ql init my-momentum-bot --symbol BTCUSDT --timeframe 1h
ql login --url http://127.0.0.1:8000
ql push my-momentum-bot
ql backtest my-momentum-bot/strategy.py --symbol BTCUSDT --timeframe 1h --trials 10
ql greeks --spot 100 --strike 105 --rate 0.05 --vol 0.25 --days 30 --type call
ql status
```

## Optional Free Accounts (Zero Credit Card Required)

Every integration works 100% locally out of the box with built-in dev mocks (`/api/auth/dev-login`, Dev Mock Alert Inbox `/api/notifications/inbox`, and optional Docker `mailpit` on ports `1025`/`8025`). Optional free credentials can be added in `.env` anytime:

- **Google Cloud OAuth2 Client** & **GitHub OAuth App** (`GOOGLE_CLIENT_ID`, `GOOGLE_CLIENT_SECRET`, `GITHUB_CLIENT_ID`, `GITHUB_CLIENT_SECRET`)
- **Telegram Bot** via `@BotFather` (`TELEGRAM_BOT_TOKEN`, `TELEGRAM_CHAT_ID`)

---

## Contributing & Changelog

- **Contributing Guide:** See [CONTRIBUTING.md](CONTRIBUTING.md) for branch naming, backend/frontend quality checks, and the Broker Plugin PR checklist.
- **Release History:** See [CHANGELOG.md](CHANGELOG.md) for `v1.0.0`, `v1.1.0`, `v2.0.0`, `v2.1.0`, and `v2.2.0` release notes.

---

## Author & Ownership

**QuantLoom** is designed, built, and solely maintained by **Om Bhalodiya** (`ombhalodiya1177@gmail.com` · [@ombhalodiya21](https://github.com/ombhalodiya21)) — Copyright (c) 2026 **Om Bhalodiya**.

---

## Legal, Attribution & Risk Disclaimer

- **License:** Released under the [MIT License](LICENSE) (`Copyright (c) 2026 Om Bhalodiya`).
- **Third-Party Attributions:** See [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md) (including TradingView Lightweight Charts under Apache-2.0, Monaco Editor under MIT, FastAPI, Next.js, and Google Fonts under SIL OFL 1.1).
- **Important Risk Disclaimer:** See [DISCLAIMER.md](DISCLAIMER.md). QuantLoom is open-source research and automation software — **NOT** financial advice, **NOT** a SEBI-registered investment advisor or broker, and users remain solely responsible for compliance (including SEBI static IP / TOTP regulations and exchange market-data agreements) when trading with their own API keys.
