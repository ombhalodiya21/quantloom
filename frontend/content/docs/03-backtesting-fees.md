---
title: Backtesting, Slippage, Binance Fees & India April-2026 Statutory Taxes
category: Research & Validation
order: 3
slug: backtesting-fees
summary: Deterministic fill simulation, slippage modeling, Binance fee tiers, and April 2026 SEBI statutory tax calculations.
---

## Realistic Fill & Slippage Controls

QuantLoom models adverse execution rather than mid-price fantasy fills:

- **Slippage (`slippage_bps`)**: Configurable basis-point impact applied unfavorably to buys and sells.
- **Volume Participation (`max_volume_participation`)**: Caps order fills against bar volume (default `5%`).
- **Tie-Breaker Mode (`worst_case`)**: Evaluates intra-bar stop-loss vs take-profit hits conservatively.

## Binance Commission Models

Supported commission presets include `binance_spot`, `binance_perp`, and `custom`, with optional explicit `maker_fee_bps`, `taker_fee_bps`, and perpetual `funding_rate_bps` tracked in statutory fee ledgers.

## India April-2026 Statutory Charges (`india_charges.py`)

`calculate_india_charges(segment, side, notional)` computes exact `Decimal` regulatory levies rounded per Indian exchange conventions:

| Segment | Buy STT | Sell STT | Exchange Txn | Stamp Duty (Buy) |
| --- | --- | --- | --- | --- |
| `NSE_EQ_CNC` | 0.10% | 0.10% | 0.00297% | 0.015% |
| `NSE_EQ_MIS` | 0% | 0.025% | 0.00297% | 0.003% |
| `NFO_FUT` | 0% | 0.05% | 0.00173% | 0.002% |
| `NFO_OPT` | 0% | 0.15% (premium) | 0.03503% | 0.003% |

Additional charges include SEBI Turnover Fee (`0.0001%` / INR 10 per crore) and `18%` GST across brokerage, exchange transaction fees, and SEBI charges. Every backtest tear sheet (`GET /api/backtests/{id}/report`) renders this breakdown in dark, light, and print-ready A4 PDF themes.
