# Salvaged v1 Reference Code (Frozen)

This directory contains selected v1 files moved here during the Phase 1 bloat teardown so their original QuantLoom math and broker/market-data integration logic is preserved for future phase reference.

**Rules**

- This code is **frozen reference material** and is excluded from Ruff, packaging, and all runtime paths.
- Active application code (including `app.py`, `core/`, and `modules/`) MUST NEVER import from `salvaged/`.
- It is original QuantLoom project code (MIT, Copyright 2026 Om Bhalodiya). Any future re-adoption must be rewritten behind Phase-appropriate contracts, tests, and compliance boundaries.

## Contents

- `quant_math/black_scholes.py` — SciPy Black-Scholes-Merton pricing, exact Greeks, and implied volatility solver.
- `quant_math/dsr.py` — Bailey & López de Prado Deflated Sharpe Ratio via SciPy.
- `quant/greeks.py` — Decimal-wrapper option Greeks helper.
- `quant/decimal_utils.py` — Decimal quantization helpers used by salvaged adapters.
- `brokers/kotak_neo_adapter.py` — Kotak Neo broker adapter (SEBI 2026 guardrails, scrip master, freeze-qty slicing).
- `brokers/binance_adapter.py` — Binance Spot live/testnet adapter.
- `brokers/base.py` — Broker base protocol/exceptions used by salvaged adapters.
- `market_data/alpaca.py` — Alpaca IEX historical bars and snapshot quotes.
- `market_data/binance.py` — Binance public REST/WebSocket market data.
- `market_data/kotak_neo.py` — Kotak Neo market data provider.
- `market_data/base.py` — Market data base types used by salvaged providers.
- `config/nse_holidays_2026.json` — 2026 NSE holiday calendar used by the Kotak adapter.
- `schemas.py` — Shared schemas used by salvaged modules.
