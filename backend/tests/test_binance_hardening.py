from __future__ import annotations

import asyncio
import hashlib
import hmac
from decimal import Decimal
from pathlib import Path
from urllib.parse import urlencode

import httpx
import pytest

from app.brokers.base import BrokerAuthError, BrokerError, BrokerOrderRequest
from app.brokers.binance_adapter import (
    BinanceLiveBroker,
    BinanceUserDataStream,
    quantize_order_decimals,
)


def test_decimal_quantization_lot_size_market_lot_and_min_notional() -> None:
    filters = {
        "stepSize": "0.00100000",
        "minQty": "0.00100000",
        "maxQty": "100.0",
        "marketStepSize": "0.01000000",
        "marketMinQty": "0.01000000",
        "tickSize": "0.10",
        "minNotional": "10.00",
    }

    # Limit order floors qty to stepSize=0.001 and price to tickSize=0.10
    limit_order = BrokerOrderRequest(
        symbol="BTCUSDT",
        side="BUY",
        order_type="LIMIT",
        qty=0.1239,
        price=60000.19,
    )
    q_qty, q_px, _ = quantize_order_decimals(order=limit_order, filters=filters)
    assert q_qty == Decimal("0.123")
    assert q_px == Decimal("60000.10")

    # Market order uses MARKET_LOT_SIZE step=0.01
    mkt_order = BrokerOrderRequest(symbol="BTCUSDT", side="BUY", order_type="MARKET", qty=0.129)
    mq_qty, _, _ = quantize_order_decimals(
        order=mkt_order, filters=filters, reference_price=60000.0
    )
    assert mq_qty == Decimal("0.12")

    # minNotional check rejects small notional BEFORE dispatch
    tiny_order = BrokerOrderRequest(
        symbol="BTCUSDT",
        side="BUY",
        order_type="LIMIT",
        qty=0.001,
        price=5000.0,  # notional 5.0 < 10.0 minNotional
    )
    with pytest.raises(BrokerError, match="MIN_NOTIONAL"):
        quantize_order_decimals(order=tiny_order, filters=filters)


def test_binance_ws_api_user_data_stream_v3_no_listen_key() -> None:
    src = (
        Path(__file__).resolve().parents[1]
        / "app"
        / "brokers"
        / "binance_adapter.py"
    ).read_text(encoding="utf-8")
    assert "/api/v3/userDataStream" not in src
    assert "listenKey" not in src

    live_stream = BinanceUserDataStream(
        api_key="live-k",
        api_secret="live-sec",
        testnet=False,
        time_offset_ms=100,
    )
    test_stream = BinanceUserDataStream(api_key="test-k", api_secret="test-sec", testnet=True)
    assert live_stream.ws_url == "wss://ws-api.binance.com:443/ws-api/v3"
    assert test_stream.ws_url == "wss://ws-api.testnet.binance.vision/ws-api/v3"

    sub = live_stream.build_subscribe_request(request_id="sub-1")
    assert sub["method"] == "userDataStream.subscribe.signature"
    params = sub["params"]
    expected_qs = urlencode([("apiKey", "live-k"), ("timestamp", str(params["timestamp"]))])
    expected_sig = hmac.new(b"live-sec", expected_qs.encode("utf-8"), hashlib.sha256).hexdigest()
    assert params["signature"] == expected_sig

    # Subscription ack + wrapped executionReport & outboundAccountPosition frames
    live_stream.handle_ws_frame({"id": "sub-1", "status": 200, "result": {"subscriptionId": 42}})
    assert live_stream.subscription_id == 42
    assert live_stream.connected is True

    exec_event = live_stream.handle_ws_frame(
        {
            "subscriptionId": 42,
            "event": {
                "e": "executionReport",
                "s": "BTCUSDT",
                "c": "QL_000001_1_ABCD",
                "S": "BUY",
                "X": "FILLED",
                "i": 998877,
                "z": "0.025",
                "L": "64000.00",
                "n": "0.000025",
                "N": "BTC",
            },
        }
    )
    assert exec_event is not None
    assert live_stream.orders_by_id["998877"]["status"] == "FILLED"
    assert live_stream.orders_by_id["QL_000001_1_ABCD"]["filled_qty"] == Decimal("0.025")
    assert live_stream.commissions[0]["asset"] == "BTC"

    bal_event = live_stream.handle_ws_frame(
        {
            "subscriptionId": 42,
            "event": {
                "e": "outboundAccountPosition",
                "B": [{"a": "USDT", "f": "15250.50", "l": "250.00"}],
            },
        }
    )
    assert bal_event is not None
    assert live_stream.balances["USDT"]["free"] == Decimal("15250.50")


def test_binance_rate_limit_headers_and_environment_isolation(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    exchange_calls = 0

    class MockClient:
        def __init__(self, *args: object, **kwargs: object) -> None:
            return None

        async def __aenter__(self) -> MockClient:
            return self

        async def __aexit__(self, *args: object) -> None:
            return None

        async def get(self, url: str, params: dict[str, object] | None = None) -> httpx.Response:
            nonlocal exchange_calls
            if "/api/v3/time" in url:
                return httpx.Response(200, json={"serverTime": 1700000000000})
            if "/api/v3/exchangeInfo" in url:
                exchange_calls += 1
                return httpx.Response(
                    200,
                    json={
                        "symbols": [
                            {
                                "symbol": "ETHUSDT",
                                "filters": [
                                    {
                                        "filterType": "LOT_SIZE",
                                        "stepSize": "0.01",
                                        "minQty": "0.01",
                                    },
                                    {"filterType": "PRICE_FILTER", "tickSize": "0.01"},
                                    {"filterType": "NOTIONAL", "minNotional": "10.0"},
                                ],
                            }
                        ]
                    },
                )
            return httpx.Response(404)

        async def request(
            self, method: str, url: str, headers: dict[str, str] | None = None
        ) -> httpx.Response:
            return httpx.Response(
                200,
                json={"balances": [{"asset": "USDT", "free": "500.0", "locked": "0.0"}]},
                headers={"X-MBX-USED-WEIGHT-1M": "123", "X-MBX-ORDER-COUNT-10S": "2"},
            )

    monkeypatch.setattr(httpx, "AsyncClient", MockClient)

    async def _run() -> None:
        live_with_testnet_key = BinanceLiveBroker(
            api_key="my-testnet-key-123",
            api_secret="sec",
            testnet=False,
        )
        health = await live_with_testnet_key.health_check()
        assert health.connected is False
        assert "BINANCE_LIVE" in health.message

        with pytest.raises(BrokerAuthError):
            await live_with_testnet_key.connect()

        broker = BinanceLiveBroker(api_key="real-key", api_secret="real-sec", testnet=True)
        await broker.connect()
        assert broker.last_used_weight_1m == 123
        assert broker.last_order_count_10s == 2

        await broker.get_symbol_filters("ETHUSDT")
        await broker.get_symbol_filters("ETHUSDT")
        assert exchange_calls == 1  # cached within TTL

    asyncio.run(_run())
