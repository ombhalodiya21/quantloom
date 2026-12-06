---
title: Binance Live/Testnet & 2026 WebSocket API User Data Stream
category: Live Brokers
order: 5
slug: binance-live
summary: Signed WebSocket API v3 account streams (`userDataStream.subscribe.signature`), Decimal exchange quantization, and order recovery.
---

## 2026 WebSocket API v3 Stream (`BinanceUserDataStream`)

Legacy REST `listenKey` polling endpoints are retired. QuantLoom's `BinanceLiveBroker` connects directly via Binance's signed WebSocket API v3 endpoints:

- **Live:** `wss://ws-api.binance.com:443/ws-api/v3`
- **Testnet:** `wss://ws-api.testnet.binance.vision/ws-api/v3`

On connect, `BinanceUserDataStream` signs and transmits a `userDataStream.subscribe.signature` JSON-RPC frame using HMAC-SHA256 without relying on REST `listenKey` lifecycle tokens.

## Strict Decimal Filter Quantization

Before risk checks or submission, `quantize_order_decimals` floors quantities and ticks cleanly against venue filters (`stepSize`, `marketStepSize`, `tickSize`) using `Decimal` `ROUND_FLOOR` / `ROUND_DOWN`, preventing floating-point lot-size rejections.

```python
from decimal import Decimal
from app.brokers.binance_adapter import quantize_decimal_floor, round_to_step

qty = quantize_decimal_floor(Decimal("0.123456"), Decimal("0.001"))  # Decimal('0.123')
px = round_to_step(96420.17, "0.10")  # 96420.1
```

## Ambiguous Fill Recovery & Idempotency

Every live submission includes a deterministic `client_order_id`. When transient timeouts occur, QuantLoom's `ExecutionReconciler` queries `get_order_by_client_id()` before ever attempting a retry.
