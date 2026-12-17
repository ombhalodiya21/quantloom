# QuantLoom v2.0 — Salvage Audit Map (Phase 1.5)

Status: **Phase 1.5 audit complete**  
Scope: every file currently under `salvaged/` is mapped to a disposition, reusable logic summary, and clean-room refactor notes. Files in `salvaged/` remain frozen reference material and are not imported by active code.

## Status Key

| Status | Meaning |
|---|---|
| `KEEP_PHASE_8` | Worth preserving as reference for Phase 8 (market data, derivatives, quant math, and validation). Must be clean-room refactored behind Phase 8 contracts before runtime use. |
| `KEEP_PHASE_17` | Worth preserving as reference for Phase 17 (broker execution and 2026 SEBI/NSE compliance guardrails). Must be clean-room refactored behind Phase 17 contracts before runtime use. |
| `SAFE_TO_DELETE` | No unique reusable logic worth preserving; superseded by current docs/contracts or contains obsolete/banned v1 surfaces. |

## File-by-File Audit

| File | Status | Reusable Logic | Clean-Room Refactor Notes |
|---|---|---|---|
| `salvaged/README.md` | `SAFE_TO_DELETE` | Descriptive index of salvaged files; no runtime or mathematical logic. | Superseded by this authoritative `docs/SALVAGE_MAP.md`. Delete with leftover salvage files once future phases finish extraction. |
| `salvaged/schemas.py` | `SAFE_TO_DELETE` | Mixed v1 Pydantic models; only small concepts such as `OrderBookLevel`, `OrderBookSnapshot`, and order-result fields are worth re-deriving. | Contains banned/obsolete v1 surfaces (auth/session/step-up, live strategy/vault export, notification configs) and broken relative imports (`.backtest.strategy`, `.market_data.base`). Do not import; define minimal Phase 8/17 contracts from `docs/API_CONTRACTS.md` and phase specs. |
| `salvaged/quant/decimal_utils.py` | `KEEP_PHASE_8` | Exact `Decimal` parsing (`dec`), finite-safe quantization to JSON scalar (`json_num`), fixed precision constants, and `dec_sqrt`. | Reimplement in the Phase 8 quant/derivatives package with explicit tests for NaN/Infinity/string inputs. Replace `json.loads(str(...))` serialization with a safer Decimal-to-scalar helper if practical; share output with Phase 17 order sizing. |
| `salvaged/quant_math/black_scholes.py` | `KEEP_PHASE_8` | Vectorized Black-Scholes-Merton pricing, exact analytical delta/gamma/vega/theta/rho, dividend yield support, expiry/zero-vol boundaries, and Brent implied-volatility solver with no-arbitrage bounds. | Refactor into the Phase 8 derivatives engine using the established SciPy/NumPy dependencies. Add tests for boundary cases, unit conventions, put-call behavior, and solver failure paths; keep it behind Phase 8 contracts. |
| `salvaged/quant_math/dsr.py` | `KEEP_PHASE_8` | Bailey & López de Prado Deflated Sharpe Ratio, single-trial PSR fallback, skew/kurtosis adjustments, trial-count selection-bias correction, and equity-curve return derivation. | Rewrite in the Phase 8 validation module with tests for small samples, non-normal returns, and annualization. Decide how DSR metadata surfaces through `warnings`/provenance without copying v1 response models. |
| `salvaged/quant/greeks.py` | `KEEP_PHASE_8` | Decimal-wrapper Greeks helper and analytical NFO options-chain builder with PCR OI/volume metrics, ATM rounding, and expiry selection. | Do not copy the synthetic deterministic OI/IV generation or hardcoded spot/step fallbacks into production; replace with real chain data or clearly segregated test fixtures. Replace v1 `execution.reconciler` import with a local clean-room Decimal helper and consume the refactored BSM module. |
| `salvaged/market_data/base.py` | `KEEP_PHASE_8` | `MarketDataProvider` ABC, `OHLCVBar`, `LiveTick`, `ProviderStatus`, provider error types, and UTC timestamp normalization (seconds/ms/ISO strings with default timezone). | Rewrite into Phase 8 provider contracts with timezone-safe models, typed provenance matching `docs/API_CONTRACTS.md`, and explicit error/retry semantics. Add tests for timestamp edge cases and provider configuration states. |
| `salvaged/market_data/alpaca.py` | `KEEP_PHASE_8` | BYOK Alpaca IEX historical bars and snapshot quote mapping, timeframe map, async HTTP client with injectable transport, and US-market ISO timestamp parsing. | Refactor behind the Phase 8 provider contract using the encrypted local BYO vault and shared retry/rate-limit layer. Add mocked `httpx` tests and emit provenance (`source: "alpaca"`, `tier: "byo_api"`) plus warnings on fallback. |
| `salvaged/market_data/binance.py` | `KEEP_PHASE_8` | Public Binance REST klines/ticker mapping and WebSocket miniTicker stream with symbol normalization, ping/pong keepalive, scheduled pre-24h reconnect, and exponential backoff. | Refactor into Phase 8 provider with injected HTTP/WS factories and explicit task shutdown. Any added WebSocket dependency must pass the license gate; map ticks to the frozen `/ws/market` protocol rather than ad-hoc callbacks. Add rate-limit/compliance handling and tests. |
| `salvaged/market_data/kotak_neo.py` | `KEEP_PHASE_8` | BYOK Kotak Neo quote/depth and historical bars mapping, Asia/Kolkata timestamp normalization, and IPv4-bound HTTP client construction. | Refactor with the Phase 8 provider contract and encrypted credential vault boundary; verify endpoints against current official Kotak Neo API documentation and remove placeholder assumptions. Inject transport, handle session/auth failures explicitly, and test with mocks. |
| `salvaged/config/nse_holidays_2026.json` | `KEEP_PHASE_17` | 2026 NSE trading-holiday calendar used by market-hours and MIS cutoff checks. | Move into validated Phase 17 compliance configuration with schema checks, an annual update procedure, and verification against the official NSE holiday list before live execution. |
| `salvaged/brokers/base.py` | `KEEP_PHASE_17` | Broker ABC, typed balance/position/order/health models, broker error taxonomy (auth, timeout, static-IP mismatch, rate limit), and client-order-ID lookup fallback. | Refactor into the Phase 17 broker contract with dual-mode enforcement (public mode never exposes execution), Decimal/string order quantities, idempotency keys, and strict side/order-type enums. Remove dependency on legacy `schemas.py`; define `OrderBookLevel`/`OrderBookSnapshot` cleanly. |
| `salvaged/brokers/binance_adapter.py` | `KEEP_PHASE_17` | Decimal exchange-filter quantization (step/tick/min-notional), HMAC-SHA256 signed requests, server clock sync, WS API v3 user-data stream, timeout/`-1007` reconciliation, rate-limit header tracking, and depth book construction. | Rewrite behind the Phase 17 broker contract and encrypted vault with injected HTTP transport and response validation. Fix `modify_order` hardcoded `"side": "BUY"` behavior, remove relative imports into salvage, add live/testnet isolation tests and mocked reconciliation tests, and verify any added WS dependency license. |
| `salvaged/brokers/kotak_neo_adapter.py` | `KEEP_PHASE_17` | SEBI April 2026 guardrails: IPv4 static-IP verification, daily IST TOTP/MPIN session lifecycle, token-bucket order rate limiter (<10 orders/s), daily order cap, market-hours/holiday/MIS cutoff checks, Market Price Protection collar, freeze-quantity slicing, daily Scrip Master lookup, and SFeed reconnect bridge. | Rewrite in Phase 17 with injected SDK/HTTP clients and encrypted vault, removing v1 `/settings/brokers` route assumptions and hardcoded UI messages. Verify `pyotp` and any Kotak SDK dependency licenses and packages before adoption; split the large adapter into session, schedule, order-sizing, and streaming modules with deterministic compliance tests. |

## Active-Code Import Check

Confirmed **zero imports from `salvaged/`** exist in `app.py`, `core/`, `modules/`, or `web/`.

Commands run from repository root:

```sh
git grep -n -i "salvaged" -- app.py core modules web
# exit code 1 (no matches)

git grep -n -E "^\s*(from|import)\s+salvaged\b" -- app.py core modules web
# exit code 1 (no matches)
```

No runtime code path imports or references `salvaged/`. This audit does not delete any salvaged files; deletion occurs only when the owning future phase finishes any approved extraction.
