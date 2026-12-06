from __future__ import annotations

import asyncio
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import httpx
import pyotp
import pytest
from cryptography.fernet import Fernet
from fastapi.testclient import TestClient

from app import main as main_mod
from app import security as sec_mod
from app.brokers import (
    BaseBroker,
    BinanceLiveBroker,
    BrokerBalance,
    BrokerHealth,
    BrokerOrderModifyRequest,
    BrokerOrderRequest,
    BrokerOrderResult,
    BrokerPluginSpec,
    BrokerPosition,
    KotakNeoBroker,
    RateLimitExceededError,
    StaticIpMismatchError,
    TokenBucketRateLimiter,
    broker_plugin_registry,
    round_to_step,
)
from app.paper import create_paper_engine, create_paper_session_factory
from app.risk import FernetCredentialVault, RiskManager, RiskViolationError
from app.schemas import OrderBookSnapshot


class DummyPluginBroker(BaseBroker):
    broker_id = "zerodha_kite"
    display_name = "Zerodha Kite Mock"
    supported_asset_classes = ("IN_EQUITY",)

    def __init__(self, api_key: str = "") -> None:
        self.api_key = api_key

    async def connect(self) -> BrokerHealth:
        return BrokerHealth(
            broker=self.broker_id, connected=True, environment="live", checked_at=datetime.now(UTC)
        )

    async def disconnect(self) -> None:
        return None

    async def get_balances(self) -> list[BrokerBalance]:
        return [BrokerBalance(asset="INR", free=100000.0, locked=0.0, total=100000.0)]

    async def get_positions(self) -> list[BrokerPosition]:
        return []

    async def place_order(self, order: BrokerOrderRequest) -> BrokerOrderResult:
        return BrokerOrderResult(
            broker=self.broker_id,
            order_id="kite-1",
            symbol=order.symbol,
            side=order.side,
            order_type=order.order_type,
            status="OPEN",
            qty=order.qty,
        )

    async def modify_order(
        self, order_id: str, changes: BrokerOrderModifyRequest
    ) -> BrokerOrderResult:
        return BrokerOrderResult(
            broker=self.broker_id,
            order_id=order_id,
            symbol=changes.symbol or "INFY",
            side="BUY",
            order_type="LIMIT",
            status="OPEN",
            qty=changes.qty or 1.0,
        )

    async def cancel_order(self, order_id: str, symbol: str | None = None) -> BrokerOrderResult:
        return BrokerOrderResult(
            broker=self.broker_id,
            order_id=order_id,
            symbol=symbol or "INFY",
            side="BUY",
            order_type="LIMIT",
            status="CANCELLED",
            qty=1.0,
        )

    async def get_order_book(self, symbol: str, depth: int = 10) -> OrderBookSnapshot:
        return OrderBookSnapshot(symbol=symbol, spread=0.0, bids=[], asks=[])

    async def health_check(self) -> BrokerHealth:
        return await self.connect()


def test_broker_plugin_registry_extensibility() -> None:
    plugins = {item["broker_id"] for item in broker_plugin_registry.list_plugins()}
    assert {"binance", "kotak_neo"}.issubset(plugins)

    broker_plugin_registry.register(
        BrokerPluginSpec(
            broker_id="zerodha_kite",
            display_name="Zerodha Kite",
            asset_classes=("IN_EQUITY",),
            supports_testnet=False,
            requires_static_ip=True,
            factory=DummyPluginBroker,
        )
    )
    inst = broker_plugin_registry.create("zerodha_kite", api_key="zk-1")
    assert isinstance(inst, BaseBroker)


def test_binance_signing_time_sync_lot_rounding_and_timeout_reconciliation(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    assert round_to_step(0.123987, "0.001") == pytest.approx(0.123)
    assert round_to_step(96421.789, "0.10") == pytest.approx(96421.7)

    requests_seen: list[tuple[str, str]] = []

    class FakeAsyncClient:
        def __init__(self, *args: Any, **kwargs: Any) -> None:
            pass

        async def __aenter__(self) -> FakeAsyncClient:
            return self

        async def __aexit__(self, *args: Any) -> None:
            return None

        async def get(self, url: str, params: dict[str, Any] | None = None) -> httpx.Response:
            if "/api/v3/time" in url:
                return httpx.Response(200, json={"serverTime": 1_700_000_005_000})
            if "/api/v3/exchangeInfo" in url:
                return httpx.Response(
                    200,
                    json={
                        "symbols": [
                            {
                                "symbol": "BTCUSDT",
                                "filters": [
                                    {
                                        "filterType": "LOT_SIZE",
                                        "stepSize": "0.001",
                                        "minQty": "0.001",
                                    },
                                    {"filterType": "PRICE_FILTER", "tickSize": "0.10"},
                                ],
                            }
                        ]
                    },
                )
            return httpx.Response(404, json={})

        async def request(
            self, method: str, url: str, headers: dict[str, str] | None = None
        ) -> httpx.Response:
            requests_seen.append((method, url))
            if method == "POST" and "/api/v3/order" in url:
                return httpx.Response(
                    504,
                    json={"code": -1007, "msg": "Timeout waiting for backend server."},
                )
            if method == "GET" and "/api/v3/order" in url:
                return httpx.Response(
                    200,
                    json={
                        "orderId": 777123,
                        "clientOrderId": "ql-fixed-client-id",
                        "symbol": "BTCUSDT",
                        "side": "BUY",
                        "type": "LIMIT",
                        "status": "FILLED",
                        "origQty": "0.123",
                        "executedQty": "0.123",
                        "cummulativeQuoteQty": "11859.687",
                    },
                )
            return httpx.Response(200, json={})

    monkeypatch.setattr(httpx, "AsyncClient", FakeAsyncClient)

    async def scenario() -> None:
        broker = BinanceLiveBroker(api_key="pub", api_secret="sec", testnet=True)
        signed = broker.sign_sorted_params({"z": "2", "a": "1"})
        assert signed.startswith("a=1&z=2&signature=")

        await broker.sync_time()
        assert broker.time_offset_ms != 0

        res = await broker.place_order(
            BrokerOrderRequest(
                symbol="BTCUSDT",
                side="BUY",
                order_type="LIMIT",
                qty=0.12399,
                price=96420.19,
                client_order_id="ql-fixed-client-id",
            )
        )
        assert res.status == "FILLED"
        assert res.order_id == "777123"
        assert res.qty == pytest.approx(0.123)
        assert any(
            "origClientOrderId=ql-fixed-client-id" in url
            for m, url in requests_seen
            if m == "GET"
        )

    asyncio.run(scenario())


def test_kotak_neo_static_ip_totp_mpin_products_and_rate_limiter(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    public_ip_value = "203.0.113.42"

    class FakeIpClient:
        def __init__(self, *args: Any, **kwargs: Any) -> None:
            pass

        async def __aenter__(self) -> FakeIpClient:
            return self

        async def __aexit__(self, *args: Any) -> None:
            return None

        async def get(self, url: str) -> httpx.Response:
            return httpx.Response(200, json={"ip": public_ip_value})

    monkeypatch.setattr(httpx, "AsyncClient", FakeIpClient)

    class FakeNeoSDK:
        def __init__(self) -> None:
            self.on_message: Any = None
            self.placed: list[dict[str, Any]] = []

        def totp_login(self, **kwargs: Any) -> dict[str, Any]:
            assert len(str(kwargs["totp"])) == 6
            return {"data": {"token": "sid-1"}}

        def totp_validate(self, **kwargs: Any) -> dict[str, Any]:
            assert kwargs["mpin"] == "123456"
            return {"data": {"session": "ok"}}

        def place_order(self, **kwargs: Any) -> dict[str, Any]:
            self.placed.append(kwargs)
            return {"stat": "Ok", "nOrdNo": f"KN-{len(self.placed)}"}

        def limits(self) -> dict[str, Any]:
            return {"data": {"Net": 250000.0, "MarginUsed": 10000.0}}

        def positions(self) -> dict[str, Any]:
            return {"data": []}

        def subscribe(self, **kwargs: Any) -> None:
            if callable(self.on_message):
                self.on_message({"tk": "1594", "ltp": "1315.40"})

        def subscribe_to_orderfeed(self) -> None:
            if callable(self.on_message):
                self.on_message({"nOrdNo": "KN-1", "ordSt": "complete"})

    async def scenario() -> None:
        # 1. Static IP mismatch raises StaticIpMismatchError
        bad_ip_broker = KotakNeoBroker(
            consumer_key="ck",
            mobile_number="+919999999999",
            totp_secret=pyotp.random_base32(),
            mpin="123456",
            whitelisted_static_ip="198.51.100.10",
            sdk_client=FakeNeoSDK(),
        )
        with pytest.raises(StaticIpMismatchError):
            await bad_ip_broker.connect()

        # 2. Matching IP + TOTP + MPIN connects and places MIS / L order cleanly
        sdk = FakeNeoSDK()
        kotak = KotakNeoBroker(
            consumer_key="ck",
            mobile_number="+919999999999",
            totp_secret=pyotp.random_base32(),
            mpin="123456",
            whitelisted_static_ip=public_ip_value,
            rate_limit_per_sec=9.0,
            fail_fast_rate_limit=True,
            sdk_client=sdk,
        )
        health = await kotak.connect()
        assert health.connected is True
        assert health.static_ip_verified is True

        res = await kotak.place_order(
            BrokerOrderRequest(
                symbol="RELIANCE-EQ",
                side="BUY",
                order_type="L",
                qty=10,
                price=1310.0,
                product="MIS",
                exchange_segment="nse_cm",
            )
        )
        assert res.order_id == "KN-1"
        assert sdk.placed[0]["product"] == "MIS"
        assert sdk.placed[0]["order_type"] == "L"

        # 3. Rate limiter must reject rate >= 10 orders/s and enforce burst ceiling
        with pytest.raises(ValueError):
            TokenBucketRateLimiter(rate_per_sec=10.0)
        strict_limiter = TokenBucketRateLimiter(rate_per_sec=9.0, capacity=2)
        await strict_limiter.acquire(fail_fast=True)
        await strict_limiter.acquire(fail_fast=True)
        with pytest.raises(RateLimitExceededError):
            await strict_limiter.acquire(fail_fast=True)

        # 4. Async SFeed bridge delivers callbacks onto asyncio loop
        received: list[dict[str, Any]] = []

        async def handle_sfeed(msg: dict[str, Any]) -> None:
            received.append(msg)

        pump_task = await kotak.start_sfeed_stream(
            instrument_tokens=[{"instrument_token": "1594", "exchange_segment": "nse_cm"}],
            on_message=handle_sfeed,
        )
        await asyncio.sleep(0.05)
        pump_task.cancel()
        assert len(received) >= 1

    asyncio.run(scenario())


def _step_up_headers(client: TestClient, action: str) -> dict[str, str]:
    sec_mod.step_up_rate_limiter.reset()
    sec_mod.kill_switch_rate_limiter.reset()
    sec_mod.broker_api_rate_limiter.reset()
    res = client.post(
        "/api/auth/step-up",
        json={"action": action, "confirm_phrase": "CONFIRM"},
    )
    assert res.status_code == 200
    return {"X-QuantLoom-Step-Up": str(res.json()["step_up_token"])}


def test_fernet_vault_risk_manager_and_kill_switch_e2e(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    master_key = Fernet.generate_key().decode("utf-8")
    db_engine = create_paper_engine(
        f"sqlite+aiosqlite:///{(tmp_path / 'phase5_risk.db').as_posix()}"
    )
    session_factory = create_paper_session_factory(db_engine)
    vault = FernetCredentialVault(session_factory=session_factory, master_key=master_key)
    risk = RiskManager(session_factory=session_factory)

    monkeypatch.setattr(main_mod, "paper_db_engine", db_engine)
    monkeypatch.setattr(main_mod, "paper_session_factory", session_factory)
    monkeypatch.setattr(main_mod.paper_engine, "session_factory", session_factory)
    monkeypatch.setattr(main_mod.paper_strategy_manager, "session_factory", session_factory)
    monkeypatch.setattr(main_mod, "credential_vault", vault)
    monkeypatch.setattr(main_mod, "risk_manager", risk)
    monkeypatch.setattr(main_mod, "_paper_db_initialized", False)

    fake_broker = DummyPluginBroker(api_key="secret-live-key")
    fake_broker_positions = [
        BrokerPosition(symbol="BTCUSDT", side="LONG", qty=0.25, avg_entry_price=50000.0)
    ]
    placed_orders: list[BrokerOrderRequest] = []
    cancelled_ids: list[str] = []

    async def fake_place(order: BrokerOrderRequest) -> BrokerOrderResult:
        placed_orders.append(order)
        return BrokerOrderResult(
            broker="binance",
            order_id=f"ord-{len(placed_orders)}",
            symbol=order.symbol,
            side=order.side,
            order_type=order.order_type,
            status="OPEN",
            qty=order.qty,
        )

    async def fake_cancel(order_id: str, symbol: str | None = None) -> BrokerOrderResult:
        cancelled_ids.append(order_id)
        return BrokerOrderResult(
            broker="binance",
            order_id=order_id,
            symbol=symbol or "BTCUSDT",
            side="BUY",
            order_type="LIMIT",
            status="CANCELLED",
            qty=1.0,
        )

    async def fake_positions() -> list[BrokerPosition]:
        return fake_broker_positions

    fake_broker.place_order = fake_place  # type: ignore[method-assign]
    fake_broker.cancel_order = fake_cancel  # type: ignore[method-assign]
    fake_broker.get_positions = fake_positions  # type: ignore[method-assign]
    monkeypatch.setitem(main_mod.connected_live_brokers, "binance", fake_broker)

    with TestClient(main_mod.app) as client:
        # 1. Save secret via API -> encrypted at rest, never returned in GET/POST
        save_res = client.post(
            "/api/v1/brokers/credentials",
            headers=_step_up_headers(client, "vault_update"),
            json={
                "broker_id": "binance",
                "environment": "testnet",
                "api_key": "SUPER_SECRET_API_KEY_9876",
                "api_secret": "ULTRA_SECRET_VALUE_XYZ",
            },
        )
        assert save_res.status_code == 200
        assert "SUPER_SECRET_API_KEY_9876" not in save_res.text
        assert "ULTRA_SECRET_VALUE_XYZ" not in save_res.text
        assert save_res.json()["api_key_masked"] == "••••9876"

        list_res = client.get("/api/v1/brokers/credentials")
        assert list_res.status_code == 200
        assert "ULTRA_SECRET_VALUE_XYZ" not in list_res.text

        # 2. Configure tight risk guardrails
        client.put(
            "/api/v1/risk/limits",
            json={
                "max_order_qty": 5.0,
                "max_order_notional": 10000.0,
                "max_daily_loss": 1000.0,
                "max_orders_per_sec": 3,
                "max_orders_per_day": 50,
                "duplicate_debounce_seconds": 5.0,
            },
        )

        # Max Qty violation -> 403
        qty_fail = client.post(
            "/api/v1/brokers/binance/orders",
            headers=_step_up_headers(client, "live_order"),
            json={
                "symbol": "BTCUSDT",
                "side": "BUY",
                "order_type": "LIMIT",
                "qty": 10.0,
                "price": 100.0,
            },
        )
        assert qty_fail.status_code == 403
        assert "MAX_QTY" in qty_fail.json()["detail"]

        # Max Notional violation -> 403
        notional_fail = client.post(
            "/api/v1/brokers/binance/orders",
            headers=_step_up_headers(client, "live_order"),
            json={
                "symbol": "BTCUSDT",
                "side": "BUY",
                "order_type": "LIMIT",
                "qty": 1.0,
                "price": 20000.0,
            },
        )
        assert notional_fail.status_code == 403
        assert "MAX_NOTIONAL" in notional_fail.json()["detail"]

        # Valid order passes RiskManager -> reaches broker
        ok_res = client.post(
            "/api/v1/brokers/binance/orders",
            headers=_step_up_headers(client, "live_order"),
            json={
                "symbol": "ETHUSDT",
                "side": "BUY",
                "order_type": "LIMIT",
                "qty": 1.0,
                "price": 2000.0,
            },
        )
        assert ok_res.status_code == 200
        assert ok_res.json()["order_id"] == "ord-1"

        # Immediate identical order -> blocked by DUPLICATE_DEBOUNCE
        dup_res = client.post(
            "/api/v1/brokers/binance/orders",
            headers=_step_up_headers(client, "live_order"),
            json={
                "symbol": "ETHUSDT",
                "side": "BUY",
                "order_type": "LIMIT",
                "qty": 1.0,
                "price": 2000.0,
            },
        )
        assert dup_res.status_code == 403
        assert "DUPLICATE_DEBOUNCE" in dup_res.json()["detail"]

        # 3. Kill Switch without confirm_flatten fails safely; with confirm_flatten flattens & logs
        unconfirmed = client.post(
            "/api/v1/risk/kill-switch",
            json={"reason": "Test", "flatten_positions": True, "confirm_flatten": False},
        )
        assert unconfirmed.status_code == 400
        assert "CONFIRM_FLATTEN_REQUIRED" in unconfirmed.json()["detail"]

        confirmed = client.post(
            "/api/v1/risk/kill-switch",
            headers=_step_up_headers(client, "flatten_all"),
            json={"reason": "Emergency halt", "flatten_positions": True, "confirm_flatten": True},
        )
        assert confirmed.status_code == 200
        assert confirmed.json()["halted"] is True
        assert confirmed.json()["cancelled_orders"] >= 1
        assert confirmed.json()["flattened_positions"] == 1
        assert "ord-1" in cancelled_ids

        # Audit logs contain immutable records
        logs_res = client.get("/api/v1/risk/audit-logs")
        assert logs_res.status_code == 200
        event_types = {row["event_type"] for row in logs_res.json()}
        assert "POSITIONS_FLATTENED" in event_types
        assert "ORDER_BLOCKED" in event_types

        # Also test daily loss circuit breaker after resetting Kill Switch
        client.post("/api/v1/risk/kill-switch/reset")

        async def _check_daily_loss() -> None:
            with pytest.raises(RiskViolationError) as exc_info:
                await risk.validate_live_order(
                    broker_id="binance",
                    order=BrokerOrderRequest(
                        symbol="SOLUSDT", side="BUY", order_type="MARKET", qty=1.0
                    ),
                    reference_price=200.0,
                    current_daily_pnl=-1500.0,
                )
            assert exc_info.value.rule == "MAX_DAILY_LOSS"

        asyncio.run(_check_daily_loss())


def test_runaway_strategy_25_orders_blocks_11_plus_and_logs_without_hitting_broker(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    db_engine = create_paper_engine(
        f"sqlite+aiosqlite:///{(tmp_path / 'runaway_risk.db').as_posix()}"
    )
    session_factory = create_paper_session_factory(db_engine)
    risk = RiskManager(session_factory=session_factory)
    vault = FernetCredentialVault(
        session_factory=session_factory,
        master_key=Fernet.generate_key().decode("utf-8"),
    )

    monkeypatch.setattr(main_mod, "paper_db_engine", db_engine)
    monkeypatch.setattr(main_mod, "paper_session_factory", session_factory)
    monkeypatch.setattr(main_mod.paper_engine, "session_factory", session_factory)
    monkeypatch.setattr(main_mod.paper_strategy_manager, "session_factory", session_factory)
    monkeypatch.setattr(main_mod, "credential_vault", vault)
    monkeypatch.setattr(main_mod, "risk_manager", risk)
    monkeypatch.setattr(main_mod, "_paper_db_initialized", False)

    broker_calls: list[BrokerOrderRequest] = []
    broker = DummyPluginBroker(api_key="test-key")

    async def tracked_place(order: BrokerOrderRequest) -> BrokerOrderResult:
        broker_calls.append(order)
        return BrokerOrderResult(
            broker="binance",
            order_id=f"run-{len(broker_calls)}",
            symbol=order.symbol,
            side=order.side,
            order_type=order.order_type,
            status="OPEN",
            qty=order.qty,
        )

    broker.place_order = tracked_place  # type: ignore[method-assign]
    monkeypatch.setitem(main_mod.connected_live_brokers, "binance", broker)

    with TestClient(main_mod.app) as client:
        client.post("/api/v1/risk/kill-switch/reset")
        client.put(
            "/api/v1/risk/limits",
            json={
                "max_order_qty": 100.0,
                "max_order_notional": 100000.0,
                "max_daily_loss": 10000.0,
                "max_orders_per_sec": 10,
                "max_orders_per_day": 100,
                "duplicate_debounce_seconds": 0.0,
            },
        )

        statuses: list[int] = []
        for idx in range(25):
            res = client.post(
                "/api/v1/brokers/binance/orders",
                headers=_step_up_headers(client, "live_order"),
                json={
                    "symbol": "ETHUSDT",
                    "side": "BUY",
                    "order_type": "LIMIT",
                    "qty": 1.0,
                    "price": 100.0 + idx,
                },
            )
            statuses.append(res.status_code)

        assert statuses[:10] == [200] * 10
        assert statuses[10:] == [403] * 15
        assert len(broker_calls) == 10

        audit_rows = client.get("/api/v1/risk/audit-logs?limit=50").json()
        blocked_rows = [
            row
            for row in audit_rows
            if row["event_type"] == "ORDER_BLOCKED" and "RATE_LIMIT_SEC" in row["details"]
        ]
        assert len(blocked_rows) == 15


def test_binance_spot_testnet_end_to_end_order_placement_and_cancellation(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    db_engine = create_paper_engine(
        f"sqlite+aiosqlite:///{(tmp_path / 'binance_testnet_e2e.db').as_posix()}"
    )
    session_factory = create_paper_session_factory(db_engine)
    vault = FernetCredentialVault(
        session_factory=session_factory,
        master_key=Fernet.generate_key().decode("utf-8"),
    )
    risk = RiskManager(session_factory=session_factory)

    monkeypatch.setattr(main_mod, "paper_db_engine", db_engine)
    monkeypatch.setattr(main_mod, "paper_session_factory", session_factory)
    monkeypatch.setattr(main_mod.paper_engine, "session_factory", session_factory)
    monkeypatch.setattr(main_mod.paper_strategy_manager, "session_factory", session_factory)
    monkeypatch.setattr(main_mod, "credential_vault", vault)
    monkeypatch.setattr(main_mod, "risk_manager", risk)
    monkeypatch.setattr(main_mod, "_paper_db_initialized", False)
    main_mod.connected_live_brokers.clear()
    main_mod.live_open_orders.clear()

    testnet_calls: list[tuple[str, str]] = []

    class FakeTestnetClient:
        def __init__(self, *args: Any, **kwargs: Any) -> None:
            pass

        async def __aenter__(self) -> FakeTestnetClient:
            return self

        async def __aexit__(self, *args: Any) -> None:
            return None

        async def get(self, url: str, params: dict[str, Any] | None = None) -> httpx.Response:
            testnet_calls.append(("GET", url))
            if "/api/v3/time" in url:
                return httpx.Response(200, json={"serverTime": 1_700_000_000_000})
            if "/api/v3/exchangeInfo" in url:
                return httpx.Response(
                    200,
                    json={
                        "symbols": [
                            {
                                "symbol": "BTCUSDT",
                                "filters": [
                                    {
                                        "filterType": "LOT_SIZE",
                                        "stepSize": "0.00001000",
                                        "minQty": "0.00001000",
                                    },
                                    {"filterType": "PRICE_FILTER", "tickSize": "0.01000000"},
                                ],
                            }
                        ]
                    },
                )
            return httpx.Response(404, json={})

        async def request(
            self, method: str, url: str, headers: dict[str, str] | None = None
        ) -> httpx.Response:
            from urllib.parse import urlparse

            testnet_calls.append((method, url))
            parsed_url = urlparse(url)
            assert parsed_url.scheme == "https"
            assert parsed_url.netloc == "testnet.binance.vision"
            if method == "GET" and "/api/v3/account" in url:
                return httpx.Response(
                    200, json={"balances": [{"asset": "USDT", "free": "10000.0", "locked": "0.0"}]}
                )
            if method == "POST" and "/api/v3/order" in url:
                return httpx.Response(
                    200,
                    json={
                        "orderId": 55001,
                        "clientOrderId": "ql-testnet-check",
                        "symbol": "BTCUSDT",
                        "side": "BUY",
                        "type": "LIMIT",
                        "status": "NEW",
                        "origQty": "0.00100000",
                        "executedQty": "0.00000000",
                        "price": "20000.00",
                    },
                )
            if method == "DELETE" and "/api/v3/order" in url:
                return httpx.Response(
                    200,
                    json={
                        "orderId": 55001,
                        "symbol": "BTCUSDT",
                        "side": "BUY",
                        "type": "LIMIT",
                        "status": "CANCELED",
                        "origQty": "0.00100000",
                        "executedQty": "0.00000000",
                    },
                )
            return httpx.Response(400, json={})

    monkeypatch.setattr(httpx, "AsyncClient", FakeTestnetClient)

    with TestClient(main_mod.app) as client:
        client.post(
            "/api/v1/brokers/credentials",
            headers=_step_up_headers(client, "vault_update"),
            json={
                "broker_id": "binance",
                "environment": "testnet",
                "api_key": "testnet-api-key",
                "api_secret": "testnet-api-secret",
            },
        )
        conn_res = client.post("/api/v1/brokers/binance/connect")
        assert conn_res.status_code == 200
        assert conn_res.json()["connected"] is True
        assert conn_res.json()["environment"] == "testnet"

        order_res = client.post(
            "/api/v1/brokers/binance/orders",
            headers=_step_up_headers(client, "live_order"),
            json={
                "symbol": "BTCUSDT",
                "side": "BUY",
                "order_type": "LIMIT",
                "qty": 0.001,
                "price": 20000.0,
            },
        )
        assert order_res.status_code == 200
        order_id = order_res.json()["order_id"]
        assert order_res.json()["status"] == "OPEN"

        cancel_res = client.delete(f"/api/v1/brokers/binance/orders/{order_id}?symbol=BTCUSDT")
        assert cancel_res.status_code == 200
        assert cancel_res.json()["status"] == "CANCELLED"
        assert any(m == "POST" and "/api/v3/order" in u for m, u in testnet_calls)
        assert any(m == "DELETE" and "/api/v3/order" in u for m, u in testnet_calls)


def test_kotak_neo_totp_balances_positions_small_limit_and_kill_switch_cancel(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    db_engine = create_paper_engine(
        f"sqlite+aiosqlite:///{(tmp_path / 'kotak_e2e.db').as_posix()}"
    )
    session_factory = create_paper_session_factory(db_engine)
    vault = FernetCredentialVault(
        session_factory=session_factory,
        master_key=Fernet.generate_key().decode("utf-8"),
    )
    risk = RiskManager(session_factory=session_factory)

    monkeypatch.setattr(main_mod, "paper_db_engine", db_engine)
    monkeypatch.setattr(main_mod, "paper_session_factory", session_factory)
    monkeypatch.setattr(main_mod.paper_engine, "session_factory", session_factory)
    monkeypatch.setattr(main_mod.paper_strategy_manager, "session_factory", session_factory)
    monkeypatch.setattr(main_mod, "credential_vault", vault)
    monkeypatch.setattr(main_mod, "risk_manager", risk)
    monkeypatch.setattr(main_mod, "_paper_db_initialized", False)
    main_mod.connected_live_brokers.clear()
    main_mod.live_open_orders.clear()

    static_ip = "203.0.113.77"

    class FakeIpLookup:
        def __init__(self, *args: Any, **kwargs: Any) -> None:
            pass

        async def __aenter__(self) -> FakeIpLookup:
            return self

        async def __aexit__(self, *args: Any) -> None:
            return None

        async def get(self, url: str) -> httpx.Response:
            return httpx.Response(200, json={"ip": static_ip})

    monkeypatch.setattr(httpx, "AsyncClient", FakeIpLookup)

    class FakeNeoClient:
        def __init__(self, **kwargs: Any) -> None:
            self.sequence: list[str] = []
            self.cancelled_orders: list[str] = []

        def totp_login(self, **kwargs: Any) -> dict[str, Any]:
            self.sequence.append("totp_login")
            return {"data": {"sid": "s-1"}}

        def totp_validate(self, **kwargs: Any) -> dict[str, Any]:
            self.sequence.append("totp_validate")
            return {"data": {"ok": True}}

        def limits(self) -> dict[str, Any]:
            self.sequence.append("limits")
            return {"data": {"Net": 250000.0, "MarginUsed": 0.0}}

        def positions(self) -> dict[str, Any]:
            self.sequence.append("positions")
            return {"data": []}

        def place_order(self, **kwargs: Any) -> dict[str, Any]:
            self.sequence.append("place_order")
            assert kwargs["quantity"] == "1"
            assert kwargs["price"] == "100.0"
            assert kwargs["order_type"] == "L"
            assert kwargs["product"] == "CNC"
            return {"stat": "Ok", "nOrdNo": "KN-FAR-LIMIT-1"}

        def cancel_order(self, **kwargs: Any) -> dict[str, Any]:
            self.sequence.append("cancel_order")
            self.cancelled_orders.append(str(kwargs["order_id"]))
            return {"stat": "Ok", "nOrdNo": kwargs["order_id"]}

    fake_sdk = FakeNeoClient()

    class FakePluginSpecFactory:
        @staticmethod
        def build(**kwargs: Any) -> KotakNeoBroker:
            return KotakNeoBroker(
                consumer_key=kwargs.get("consumer_key", "ck"),
                mobile_number=kwargs.get("mobile_number", "+919876543210"),
                totp_secret=kwargs.get("totp_secret", ""),
                mpin=kwargs.get("mpin", "123456"),
                whitelisted_static_ip=kwargs.get("whitelisted_static_ip", ""),
                sdk_client=fake_sdk,
            )

    monkeypatch.setitem(
        main_mod.broker_plugin_registry._plugins,
        "kotak_neo",
        BrokerPluginSpec(
            broker_id="kotak_neo",
            display_name="Kotak Neo Mock",
            asset_classes=("IN_EQUITY", "IN_FNO"),
            supports_testnet=False,
            requires_static_ip=True,
            factory=FakePluginSpecFactory.build,
        ),
    )

    with TestClient(main_mod.app) as client:
        client.post(
            "/api/v1/brokers/credentials",
            headers=_step_up_headers(client, "vault_update"),
            json={
                "broker_id": "kotak_neo",
                "environment": "prod",
                "consumer_key": "kn-consumer-key",
                "mobile_number": "+919876543210",
                "ucc": "UCC01",
                "totp_secret": pyotp.random_base32(),
                "mpin": "123456",
                "whitelisted_static_ip": static_ip,
            },
        )
        conn_res = client.post("/api/v1/brokers/kotak_neo/connect")
        assert conn_res.status_code == 200
        assert conn_res.json()["static_ip_verified"] is True

        bal_res = client.get("/api/v1/brokers/kotak_neo/balances")
        assert bal_res.status_code == 200
        assert bal_res.json()[0]["asset"] == "INR"

        pos_res = client.get("/api/v1/brokers/kotak_neo/positions")
        assert pos_res.status_code == 200
        assert pos_res.json() == []

        # Place 1 share CNC limit order far below market price
        order_res = client.post(
            "/api/v1/brokers/kotak_neo/orders",
            headers=_step_up_headers(client, "live_order"),
            json={
                "symbol": "RELIANCE-EQ",
                "side": "BUY",
                "order_type": "L",
                "qty": 1.0,
                "price": 100.0,
                "product": "CNC",
                "exchange_segment": "nse_cm",
            },
        )
        assert order_res.status_code == 200
        assert order_res.json()["order_id"] == "KN-FAR-LIMIT-1"

        # Kill Switch immediately cancels the open Kotak Neo limit order and writes audit log
        ks_res = client.post(
            "/api/v1/risk/kill-switch",
            json={
                "reason": "Kotak verification cancel",
                "flatten_positions": False,
                "confirm_flatten": False,
            },
        )
        assert ks_res.status_code == 200
        assert ks_res.json()["halted"] is True
        assert ks_res.json()["cancelled_orders"] >= 1
        assert "KN-FAR-LIMIT-1" in fake_sdk.cancelled_orders
        assert fake_sdk.sequence == [
            "totp_login",
            "totp_validate",
            "limits",
            "positions",
            "place_order",
            "cancel_order",
        ]

