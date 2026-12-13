# Changelog

All notable changes to **QuantLoom** are documented in this file.

The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [2.2.0] - 2026-12-13

Full-stack security, quant precision, and institutional UI/UX release solely authored by **Om Bhalodiya** (`ombhalodiya1177@gmail.com`).

### Added
- **Zero-Trust Auth & Passkeys (`0017_security_auth_gdpr`):** Full `/login`, `/signup`, `/verify-email`, `/forgot-password`, and `/reset-password` flows with Argon2id hashing, WebAuthn/FIDO2 Passkeys (`backend/app/accounts/webauthn.py`), RFC 6238 TOTP 2FA, OAuth2 state binding, scoped API tokens, per-user rate limits, and GDPR JSON export/erasure.
- **Interactive Strategy Authoring & Market Replay:** Visual Rule-Block Strategy Builder (`VisualBuilderDrawer`, `visual_compiler.py`) compiling deterministically into QuantLoom Python code, synchronized bar-by-bar Historical Market Replay (`MarketReplayToolbar`), and expanded `CommandPalette` jumping across symbols, projects, backtests, deployments, and theme modes.
- **Exact `Decimal` Financial & Tax Ledger:** Centralized `decimal_utils.py` enforcing exact `Decimal` precision across paper/live ledgers, order tickets, commission models, margin checks, and backtest reporting.

### Changed & Fixed
- **Institutional Dual-Theme System & Zero-Overlap Swiss-Grid Layout:** Upgraded semantic CSS tokens (`#111318`/`#F98309` Dark and `#F6F7F9`/`#D96B00` Light), added deterministic [themePalette.ts](frontend/src/lib/themePalette.ts) eliminating dark/light chart and Monaco theme-toggle race conditions, locked `/lab`, `/live`, and `/research` to overflow-safe `48px / minmax(0,1fr) / 28px` grids verified at `1024x768`, `1280x720`, `1366x768`, and `1440x900`, and fixed `mypy` strict annotations and `check_docs.py` ignore paths.

---

## [2.1.0] - 2026-12-07

Production hardening and full-platform release authored solely by **Om Bhalodiya** — delivering Multi-Deployment Supervision, Crash Auto-Restart Watchdog, Multi-Channel Alerts, Institutional Data Quality & NFO Options/Parquet Marketplace, Community DSR Leaderboard & Reviews, Dynamic Docs/Changelog, Interactive Landing Demo, Legal Compliance, and SEO/OG Cards.

### Added
- **Multi-Deployment Supervisor & Drift Cone (`/live`):** Concurrent `PAPER`/`LIVE` strategy supervision (`0015_pack_a_live_data`), per-user deployment quota, crash auto-restart watchdog (`5s -> 15s -> 45s`, halting cleanly at `CRASH_LOOP_HALTED` after 3 crashes within 15 minutes with a `CRITICAL` alert), per-deployment stop/liquidate isolation, live vs baseline backtest `±1σ`/`±2σ` drift cone (`/vs-expectation`), and searchable logs.
- **Multi-Channel Alerting & Notification Center (`/settings/notifications`):** Encrypted BYOK dispatch across Email, Telegram, `ntfy.sh`/Discord/Slack/Generic Webhooks, SMS, and In-App inbox (`NotificationBell`) with per-event toggles and timezone-aware quiet hours (`CRITICAL` overrides quiet hours cleanly).
- **Institutional Data Marketplace & Quality Engine (`/data`):** 5-category catalog (`Spot & Equities`, `Futures & Perps`, `Options Chains & Greeks`, `Fundamentals`, `Alternative & Sentiment`), Black-Scholes NFO Options Chain with Call/Put OI & PCR, `Decimal` Data Quality Analyzer (coverage, gaps, zero-vol bars, `>15σ` outlier spikes, staleness, badge), symbol search, 1-click `ql_data` snippet copy, and Apache Parquet (`pyarrow`) exports.
- **Community DSR Leaderboard, Star Ratings & `nh3` XSS Protection (`/strategies`, `/community/*`, `/samples`, `/changelog`):** Deduplicated 1–5 star reviews (`0016_sprint1_community_public`), anti-gaming leaderboard qualification (`>=30` trades & `PAPER-READY`), Rust-backed `nh3` sanitization across user-submitted content, 21 AST-validated smoke-tested strategy samples, 9 docs (`quantloom-cli` & Genetic DSR), and live `/changelog` parsed from `CHANGELOG.md`.
- **Interactive Demo, 30-Day Uptime Status, Legal & SEO (`/`, `/status`, `/legal/*`):** Client interactive tear-sheet preview on `/` (zero Monaco bundle), 30-day rolling `ServiceHeartbeat` uptime bars on `/status`, `/legal/terms`, `/legal/privacy`, and `/legal/disclaimer` synced with `DISCLAIMER.md`, plus dynamic `next/og` social share cards, `sitemap.xml`, and `robots.txt`.

### Security
- Rust-backed `nh3` XSS/HTML sanitization across community posts, reviews, and public contact forms; Kotak Neo 2026 IPv4 egress binding and SEBI April 2026 static IP / MPP / freeze-qty safeguards; verified zero secret leaks across tracked files and git history.

---

## [2.0.0] - 2026-12-06

Major platform release authored by **Om Bhalodiya**, introducing a dual-theme terminal workstation, multi-project workspaces, persistent tear-sheet reporting, optimization sweeps, sandboxed research notebooks, interactive education/docs, community & dataset hubs, Prop-Desk Live Suite, and LoomAgent copilot.

### Added
- **Dual-Theme Design Token Architecture & Navigation:** Semantic Obsidian Dark (`#090B0E`) and Sunlit Brushed-Aluminum Light (`#F7F8FA`) CSS token system (`frontend/src/styles/tokens.css`), theme-adaptive SVG/React emblem & lockup variants, SSR-safe `ThemeToggle`, `MarketingNav`, Workspace `TopNav`, multi-timezone telemetry status bar, and command palette across 48 Next.js App Router routes.
- **Multi-User Accounts, Orgs & Project Workspaces:** Argon2 password hashing, JWT cookie/header auth lifecycle, scoped `ApiToken` management, organization workspaces, multi-file strategy projects, and interactive chart `SnapshotModal`.
- **Persistent Backtest History, Comparison & Self-Contained Report Export:** Database-persisted `BacktestRun` telemetry (`0006_reports_optimizer`), multi-run `/backtests/compare` benchmark view, standalone HTML & Print-PDF tear sheet export, and full India April-2026 statutory tax + Binance Spot/Perp fee breakdowns in pure `Decimal`.
- **Parameter Optimization Suite:** Grid (exhaustive) and Randomized parameter sweep engine (`0006_reports_optimizer`) with live WebSocket progress streaming, interactive 2D sensitivity heatmaps, sortable trial leaderboard, and one-click AST parameter injection into project files.
- **Sandboxed Research Notebooks & Parallel Pipeline:** Isolated Python notebook execution (`0007_notebook_pipeline`, `/research/[projectId]`) with pre-injected `ql_data.ohlcv()`, Pandas/NumPy, Lightweight Charts JSON & Matplotlib outputs, valid `nbformat v4` `.ipynb` import/export, and cross-market Kanban Research Pipeline (`/pipeline`).
- **Documentation Hub, Progressive Courses & 15 Sample Algorithms:** Structured Markdown documentation (`/docs`, `Ctrl+K` search), interactive learning tracks with persisted lesson completion (`0008_learn_progress`), and 15 runnable sample algorithms across Crypto, India NSE/NFO, and US Equities (`/samples`).
- **Data Library, Strategy Explorer & Community Forum:** Curated dataset catalog (`/data`) with interactive chart preview & rate-limited CSV/JSON export, sanitized snapshot publishing to `/strategies`, and moderated research/forum feeds (`0009_data_community`).
- **Prop-Desk Live Suite, Visual Bracket OCO Ladder & LoomAgent:** Live Equity vs Backtest Baseline overlay (`/live/[deploymentId]`), 8-KPI Objectives Strip, `RiskLedPill`, Profit/Loss tick histogram, Visual Bracket OCO Risk/Reward ladder (`BracketOrderModal`), and in-IDE `LoomAgent` copilot (`POST /api/ai/agent`) strictly restricted from auto-deploying live real capital without explicit human step-up confirmation.
- **Automated Visual QA & Dual-Theme README Showcase:** Idempotent demo seeder (`scripts/seed_demo_showcase.py`), Playwright QA & media capture script (`scripts/capture_showcase_media.mjs`), Light/Dark 2× screenshots and animated walkthrough GIFs (`< 8 MB`) in `docs/media/`, and upgraded [README.md](README.md).

### Security & Reliability
- Zero `float(` ledger math inside `backend/app/quant` and `backend/app/execution`, zero `NotImplementedError` stubs or bare `except: pass`, verified Binance 2026 WS API v3 (`userDataStream.subscribe.signature`), Kotak Neo SEBI 2026 guardrails (static IPv4 check, `< 10 orders/s` bucket, `algo_id`, MPP, freeze-qty slicing), clean 9-step Alembic migration path (`0001`–`0009`), and Playwright UI QA with 0 runtime/console/HTTP-5xx errors.

### Removed
- Removed unused legacy >10 MB GIF (`docs/screenshots/quantloom-v5-2x.gif`) replaced by compact <6 MB `docs/media/demos/*.gif` captures.

---

## [1.1.0] - 2026-12-06

### Added
- **Hardened Sandbox & Quantitative Realism:** Expanded AST validator blocking Python introspection/gadget escapes (`__subclasses__`, `__globals__`, `mro`, `getattr`, etc.), added Docker `--network none --read-only --cap-drop ALL --user 10001:10001` strategy runner config (`docker-compose.yml` & `docker-compose.prod.yml`), reported `sandbox_mode` on `GET /health`, enforced pure `Decimal` backtest accounting with `worst_case` intrabar SL/TP tie-breaker and bar-volume participation cap, Binance maker/taker + 8h funding-rate costs, and April 2026 India statutory charges module (`backend/app/quant/india_charges.py`).
- **Live Core Execution Resilience:** Added write-ahead `OrderIntent` ledger with deterministic `QL_<run6>_<seq>_<hash4>` IDs and timeout resolution, `ExecutionReconciler` (`GET /api/execution/reconciliation/status`, step-up `POST /api/execution/reconciliation/sync`) with startup + 60s drift auto-pause (`PAUSED_DRIFT`), feed staleness watchdog (5s Binance / 10s Kotak IST market hours) gating signals, and persistent DB `trading_halted` Kill Switch recovery across restarts.
- **Binance Hardening & 2026 WS API v3:** Replaced legacy REST `listenKey` pattern with Binance WS API v3 signed `userDataStream.subscribe.signature` (`wss://ws-api.binance.com:443/ws-api/v3` live / `wss://ws-api.testnet.binance.vision/ws-api/v3` testnet), pure `Decimal` `exchangeInfo` `LOT_SIZE`/`MARKET_LOT_SIZE`/`PRICE_FILTER`/`MIN_NOTIONAL` quantization before risk validation, `X-MBX-USED-WEIGHT-1M` rate header tracking, and strict `BINANCE_TESTNET` vs `BINANCE_LIVE` isolation.
- **Kotak Neo & SEBI April 2026 Compliance:** Implemented daily IST session lifecycle (`UNAUTHENTICATED`, `ACTIVE`, `EXPIRED_NEEDS_TOTP`) + live `POST /api/v1/brokers/kotak_neo/reauth`, daily Scrip Master lookup (`NSE_CM`, `BSE_CM`, `NSE_FO`, `BSE_FO`) with exact lot multiples and F&O `freeze_qty` order slicer, `algo_id` audit tagging, Market Price Protection (`MPP %`) limit collar, and 2026 NSE holiday + `09:15–15:25 IST` / `15:10 MIS` cutoff guards (`backend/app/config/nse_holidays_2026.json`).
- **Alerts, Live-Ops UI & Tooling:** Added MultiFernet-encrypted async rate-limited/deduped Telegram & Webhook notification dispatcher (`GET/PUT /api/notifications/config`, `POST /api/notifications/test`), Live Execution Health Strip in telemetry bar, Kotak SEBI + alerts UI on `/settings/brokers`, upgraded `scripts/preflight_check.py`, and added `scripts/e2e_binance_testnet.py`.

### Changed
- **Repository & Casing Standardization:** Standardized mixed-case `QuantLoom` references across `README.md`, `frontend/`, `backend/pyproject.toml`, `.github/ISSUE_TEMPLATE/`, and `docs/` to lowercase `ombhalodiya21/quantloom` and `ghcr.io/ombhalodiya21/quantloom-*`.
- **Gitleaks Allowlist Tightening:** Replaced stale deleted-path rules in `.gitleaksignore` with strictly scoped verified documentation false-positive line entries (`AWS` example user placeholder).
- **Production Hardware & OS Parity Docs:** Replaced `VM.Standard.E2.1.Micro` recommendation in `README.md` with OCI Always Free `VM.Standard.A1.Flex` (`ARM64`, 2–4 OCPUs, 12–24 GB RAM) and 4 GB swapfile configuration guidance; added macOS/Linux virtual environment activation commands alongside Windows PowerShell in local dev instructions.

### Fixed
- **Frontend Docker Build (`ERR_REQUIRE_ESM`):** Upgraded `frontend/Dockerfile` base images (`deps`, `builder`, `runner`) from `node:20.18.1-alpine` to `node:22.15.0-alpine` (plus matching `node-version: "22"` in `ci.yml` / `release.yml`), resolving `@tailwindcss/node` `require()` ESM errors on `magic-string` during `next build` and eliminating `EBADENGINE` warnings. Also ignored host `tsconfig.tsbuildinfo` in `frontend/.dockerignore`.
- **Trivy Action Tag & Node 24 CI Alignment:** Fixed broken `aquasecurity/trivy-action@0.28.0` reference in `.github/workflows/docker-publish.yml` to `aquasecurity/trivy-action@v0.36.0`, updated Node-24 compatible GitHub Action versions across `ci.yml`, `docker-publish.yml`, `release.yml`, and `codeql.yml`, enabled `release/**` CI triggers, and removed 6 obsolete legacy template workflows (`basic-ci.yml`, `mcp-ci.yml`, `openapi-ci.yml`, `reuse.yml`, `security-ci.yml`, `dco.yml`) referencing non-existent directories.

### Added
- **60-Second Zero-Key Quickstart:** Added immediate Binance public `BTCUSDT` sandbox backtest instructions (`UI` and `POST /api/v1/backtest/run`) plus offline `$0` AI Strategist walkthrough in `README.md`.
- **Screenshot Capture Slots:** Reserved clean placeholder SVGs (`ide-workspace.svg`, `tear-sheet.svg`, `kill-switch.svg`) and slot guide in `docs/screenshots/`.
- **Open-Source Governance:** Added root [`SECURITY.md`](SECURITY.md), [`CONTRIBUTING.md`](CONTRIBUTING.md), and [`CHANGELOG.md`](CHANGELOG.md), and updated `scripts/publish_github.sh` root Markdown allowlist.

---

## [1.0.0] - 2026-12-05

Initial clean-room public release authored by **Om Bhalodiya**.

### Added
- **Next.js 15 Quantitative IDE:** Split-pane workspace with TradingView Lightweight Charts (Apache-2.0, `attributionLogo: true`), Monaco Python Strategy Editor, Dark (`#0D1117`) & Light (`#E2E8F0`) themes, `Cmd/Ctrl + K` Command Palette, and multi-timezone (`UTC` / `IST` / `EST`) Telemetry Status Bar.
- **Zero-Lookahead Sandboxed Backtester:** Chronological `t -> t+1` execution engine with AST import/builtin allow-list enforcement, isolated subprocess worker execution, exact `Decimal` accounting, slippage bps, statutory fee models, and NumPy/Pandas Tear Sheets.
- **AI Quant Strategist:** Dual-mode generator (`Mode B` `$0` offline deterministic Local Quantitative Synthesizer + optional BYOK Gemini / OpenRouter / Ollama) gated by 4-window Walk-Forward Optimization (`70/30`), `1.5x` friction stress test, 1,000-iteration Monte Carlo drawdown simulation, and Statistical Edge Scorecard.
- **Async Paper Trading Engine:** SQLAlchemy async ledger (`SQLite` / `PostgreSQL`) supporting `MARKET`, `LIMIT`, `STOP_LOSS`, and `BRACKET` orders plus managed Paper-Live tasks streaming logs via `WS /ws/logs/{run_id}`.
- **Multi-Broker BYOK Vault & Institutional Risk:** `FernetCredentialVault`, `SecretScrubberFilter` + HTTP 500 redaction, `MarketDataRegistry` multiplexed WebSockets (Binance public spot, Alpaca IEX, Finnhub, Kotak Neo), `BaseBroker` plugin registry, Kotak Neo static-IPv4 pre-flight + `< 10 orders/s` rate limiter, pre-trade `RiskManager`, and Emergency Kill Switch.
- **Container & CI/CD Stack:** Multi-stage Dockerfiles, `docker-compose.yml` (dev), `docker-compose.prod.yml` + `Caddyfile` HTTPS proxy, `Makefile`, `scripts/preflight_check.py`, `scripts/publish_github.sh`, and GitHub Actions (`ci.yml`, `docker-publish.yml`, `release.yml`, `codeql.yml`).
