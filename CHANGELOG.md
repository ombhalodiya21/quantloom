# Changelog

All notable changes to **QuantLoom** are documented in this file.

The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [1.1.0] - 2026-12-06

### Added
- **Hardened Sandbox & Quantitative Realism (`P3`):** Expanded AST validator blocking Python introspection/gadget escapes (`__subclasses__`, `__globals__`, `mro`, `getattr`, etc.), added Docker `--network none --read-only --cap-drop ALL --user 10001:10001` strategy runner config (`docker-compose.yml` & `docker-compose.prod.yml`), reported `sandbox_mode` on `GET /health`, enforced pure `Decimal` backtest accounting with `worst_case` intrabar SL/TP tie-breaker and bar-volume participation cap, Binance maker/taker + 8h funding-rate costs, and April 2026 India statutory charges module (`backend/app/quant/india_charges.py`).
- **Live Core Execution Resilience (`P4`):** Added write-ahead `OrderIntent` ledger with deterministic `QL_<run6>_<seq>_<hash4>` IDs and timeout resolution, `ExecutionReconciler` (`GET /api/execution/reconciliation/status`, step-up `POST /api/execution/reconciliation/sync`) with startup + 60s drift auto-pause (`PAUSED_DRIFT`), feed staleness watchdog (5s Binance / 10s Kotak IST market hours) gating signals, and persistent DB `trading_halted` Kill Switch recovery across restarts.
- **Binance Hardening & 2026 WS API v3 (`P5`):** Replaced legacy REST `listenKey` pattern with Binance WS API v3 signed `userDataStream.subscribe.signature` (`wss://ws-api.binance.com:443/ws-api/v3` live / `wss://ws-api.testnet.binance.vision/ws-api/v3` testnet), pure `Decimal` `exchangeInfo` `LOT_SIZE`/`MARKET_LOT_SIZE`/`PRICE_FILTER`/`MIN_NOTIONAL` quantization before risk validation, `X-MBX-USED-WEIGHT-1M` rate header tracking, and strict `BINANCE_TESTNET` vs `BINANCE_LIVE` isolation.
- **Kotak Neo & SEBI April 2026 Compliance (`P6`):** Implemented daily IST session lifecycle (`UNAUTHENTICATED`, `ACTIVE`, `EXPIRED_NEEDS_TOTP`) + live `POST /api/v1/brokers/kotak_neo/reauth`, daily Scrip Master lookup (`NSE_CM`, `BSE_CM`, `NSE_FO`, `BSE_FO`) with exact lot multiples and F&O `freeze_qty` order slicer, `algo_id` audit tagging, Market Price Protection (`MPP %`) limit collar, and 2026 NSE holiday + `09:15–15:25 IST` / `15:10 MIS` cutoff guards (`backend/app/config/nse_holidays_2026.json`).
- **Alerts, Live-Ops UI & Tooling (`P7`):** Added MultiFernet-encrypted async rate-limited/deduped Telegram & Webhook notification dispatcher (`GET/PUT /api/notifications/config`, `POST /api/notifications/test`), Live Execution Health Strip in telemetry bar, Kotak SEBI + alerts UI on `/settings/brokers`, upgraded `scripts/preflight_check.py`, and added `scripts/e2e_binance_testnet.py`.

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
