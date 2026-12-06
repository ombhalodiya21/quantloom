#!/usr/bin/env python3
"""End-to-end Binance Spot Testnet smoke verification: quantize, place far LIMIT, check openOrders, cancel."""

from __future__ import annotations

import asyncio
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))

from app.brokers.base import BrokerOrderRequest  # noqa: E402
from app.brokers.binance_adapter import BinanceLiveBroker  # noqa: E402


async def run_e2e_smoke(symbol: str = "BTCUSDT") -> int:
    api_key = os.environ.get("BINANCE_TESTNET_API_KEY", "").strip()
    api_secret = os.environ.get("BINANCE_TESTNET_API_SECRET", "").strip()
    if not api_key or not api_secret:
        print("Set BINANCE_TESTNET_API_KEY and BINANCE_TESTNET_API_SECRET to run live Testnet E2E.")
        return 1

    broker = BinanceLiveBroker(api_key=api_key, api_secret=api_secret, testnet=True)
    health = await broker.connect()
    print(f"[1/4] Connected: {health.message}")

    book = await broker.get_order_book(symbol, depth=5)
    best_bid = book.bids[0].price if book.bids else 50000.0
    far_limit_px = round(best_bid * 0.50, 2)  # 50% below best bid so order will not fill

    raw_order = BrokerOrderRequest(
        symbol=symbol,
        side="BUY",
        order_type="LIMIT",
        qty=0.0012345,
        price=far_limit_px,
        client_order_id=f"QL_SMOKE_{symbol}_1",
    )
    quantized = await broker.quantize_order(raw_order, reference_price=far_limit_px)
    placed = await broker.place_order(quantized)
    print(f"[2/4] Placed LIMIT BUY order_id={placed.order_id} qty={placed.qty} @ {quantized.price}")

    open_orders = await broker.get_open_orders()
    matched = [o for o in open_orders if o.order_id == placed.order_id]
    print(f"[3/4] Verified in openOrders: {len(matched) > 0} (total open={len(open_orders)})")

    cancelled = await broker.cancel_order(placed.order_id, symbol=symbol)
    print(f"[4/4] Cancelled order_id={cancelled.order_id} -> status={cancelled.status}")
    await broker.disconnect()
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(run_e2e_smoke()))
