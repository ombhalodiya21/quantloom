# Changelog

All notable changes to QuantLoom are documented in this file.

## v3.0.0 — 2026-12-18

QuantLoom v3.0.0 is the first complete **Local-First, Dual-Deploy Multi-Asset Market Intelligence & Decision OS**. It opens straight into a zero-login Decision OS workspace at `http://127.0.0.1:8000` and ships eight canonical market scopes behind one cache-first, dual-mode data layer.

### Added

- **Dynamic Contract Master & Market Calendar**: holiday-shifted NSE Tuesday / BSE Thursday expiries, expiry-specific dynamic lot sizes, split/bonus backward adjustment, and 2026–2027 exchange holiday fixtures.
- **Black-Glass Dark & Daylight Light Decision OS Workspace**: unified workspace with `Ctrl+K` global command palette, live WebSocket streaming, theme parity, Data Provenance badges, and visible TradingView Lightweight Charts v5 attribution.
- **Deep Macro Pulse, Exchange Filings & Deduplicated News Wire**: NSE official XML announcements, US SEC EDGAR Form 4 / 8-K / 10-Q receipts, FRED single-series yields, RBI / FOMC / CPI macro calendar, cross-source deduplication, and DuckDB `VARIANT` catalyst storage.
- **Equity Fundamentals, Valuation Bands & Forensic Quality Engine**: 5-year annual and 8-quarter quarterly statements for Indian and US equities, ROE / ROCE / CFO-to-PAT / receivables divergence checks, banking-aware solvency checks, historical P/E and EV/EBITDA valuation bands, and sector peer comparison.
- **Indian Equities Flow & Deep F&O Command Center**: Black-Scholes with Brentq implied-volatility solver, Delta / Gamma / Theta / Vega, PCR, Max Pain, ATM Straddle, four-quadrant OI buildup, strike-level Dealer GEX Call/Put walls, automatic 5-minute IST Parquet archival, NSE delivery-% 20-day spikes, and FII / DII cash-market flows.
- **Interactive Multi-Leg F&O Payoff & 2026 Margin Simulator**: one-click Iron Condor, Short Strangle, Iron Fly, Bull Call Spread, Bear Put Spread, and Call Calendar Spread presets; T+0 and expiry SVG payoff curves; multi-breakeven Log-Normal probability of profit; What-If Spot / IV / DTE controls; net Greeks; and cost-adjusted payoff extremes.
- **One-click launchers**: `install.bat` / `run.bat` for Windows and `install.sh` / `run.sh` for macOS and Linux.

### Architecture

- **Dual deployment modes**: `QUANTLOOM_MODE=local` (embedded DuckDB 2.0.1 LTS + local Parquet + SQLite WAL + encrypted local vault hooks) and `QUANTLOOM_MODE=public` (Cloudflare Pages + Cloudflare R2 Parquet + DuckDB 2.0 Async I/O + Dexie IndexedDB, with local mutation and broker routes hard-locked at HTTP 403).
- **Cache-first Dual-Mode Feed Router** covering eight canonical scopes: India Equities, Indian F&O, Global Indices, Commodities, Forex, US Markets, Cryptocurrency, and Macro & Filings.
- **Tier 1 Free Data out of the box** with Tier 2 BYO-API keys ready through environment configuration.
- **Zero-server runtime**: no PostgreSQL, no Docker Compose, no Monaco IDE, no auth wall, no billing, and no community clutter.

### Regulatory & Cost Accuracy

- **April 2026 Union Budget STT preview**: 0.10% STT on option sale premium and 0.125% STT on exercised intrinsic value, alongside exchange, SEBI turnover, IPFT, stamp-duty, and GST estimates.
- **2026 SEBI expiry-day warnings**: extra +2% Extreme Loss Margin on short index options expiring on the evaluation day and loss of calendar-spread margin/ELM offset when a leg expires on the evaluation day, with explicit educational-estimate disclaimers.

### Changed

- Version bumped to `3.0.0` across backend, frontend, health endpoint, and package metadata.
- Repository organized into domain-named test suites and clean production packaging.
- Third-party license notices refreshed for all permissive dependencies with TradingView Lightweight Charts Apache 2.0 attribution.
