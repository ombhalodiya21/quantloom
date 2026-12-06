---
title: Kotak Neo Live & SEBI 2026 Compliance
category: Live Brokers
order: 6
slug: kotak-neo-sebi
summary: Static IPv4 pinning, daily TOTP+MPIN IST sessions, Algo ID tagging, Market Price Protection (MPP), and NFO freeze-quantity slicing.
---

## SEBI April 2026 Algorithmic Compliance (`KotakNeoLiveBroker`)

QuantLoom enforces SEBI retail/API algorithmic guardrails cleanly inside `backend/app/brokers/kotak_neo_adapter.py`:

1. **Static IPv4 Verification**: Verifies the host's outbound public IPv4 address matches the whitelisted brokerage IP before trading (`StaticIpMismatchError` otherwise).
2. **Daily IST TOTP + MPIN Re-Authentication**: Sessions expire daily under `Asia/Kolkata` (`IST_ZONE`), with scheduled morning re-auth alerts via `NotificationDispatcher`.
3. **Mandatory Algo ID (`algo_id`)**: Every live order request carries an explicit registered `algo_id` tag (`QL-ALGO-01` default).
4. **Rate Limiter (`< 10 orders/sec`)**: Token/window pacing rejects bursts exceeding SEBI's API order-per-second cap (`RateLimitExceededError`).

## Market Price Protection (MPP) Collars

Unbounded pure market orders risk severe flash-wick slippage and regulatory blocks. `KotakNeoLiveBroker` requires `mpp_pct > 0` (`[MPP_REQUIRED]`) on market orders and converts them cleanly into collared limit orders around the reference price:

- `BUY`: `reference_price * (1 + mpp_pct / 100)` floored to `tick_size`.
- `SELL`: `reference_price * (1 - mpp_pct / 100)` floored to `tick_size`.

## Scrip Master & Freeze-Quantity Auto-Slicing

`ScripMasterEntry` parses daily exchange contracts in exact `Decimal` precision (`lot_size`, `tick_size`, `freeze_qty`). Oversized F&O orders automatically invoke `slice_order_by_freeze_qty()` to emit compliant lot-aligned legs without breaching NSE/BSE freeze quantities.
