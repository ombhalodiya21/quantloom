from __future__ import annotations

import asyncio
import re
import time
from datetime import datetime
from decimal import Decimal
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest
from fastapi.testclient import TestClient

from app import main as main_mod
from app.brokers import (
    BaseBroker,
    BrokerBalance,
    BrokerHealth,
    BrokerOrderModifyRequest,
    BrokerOrderRequest,
    BrokerOrderResult,
    BrokerPosition,
    BrokerTimeoutError,
)
from app.execution import ExecutionReconciler, OrderIntentManager, generate_client_order_id
from app.market_data import MarketDataRegistry
from app.paper import create_paper_engine, create_paper_session_factory, init_paper_db
from app.risk import OrderIntent, RiskAuditLog, RiskManager
from app.schemas import OrderBookLevel, OrderBookSnapshot


class FlakyTimeoutBroker(BaseBroker):
    broker_id = "mock_timeout"
    display_name = "Mock Timeout Broker"
    supported_asset_classes = ("CRYPTO",)

    def __init__(self) -> None:
        self.place_calls = 0
        self.cancel_attempts = 0
        self.venue_orders: list[BrokerOrderResult] = []
        self.venue_positions: list[BrokerPosition] = []
        self.venue_balances: list[BrokerBalance] = [
            BrokerBalance(asset="USDT", free=1000.0, locked=0.0, total=1000.0)
        ]

    async def connect(self) -> BrokerHealth:
        return BrokerHealth(
            broker=self.broker_id,
            connected=True,
            environment="live",
            checked_at=datetime.now(),
        )

    async def disconnect(self) -> None:
        return None

    async def get_balances(self) -> list[BrokerBalance]:
        return list(self.venue_balances)

    async def get_positions(self) -> list[BrokerPosition]:
        return list(self.venue_positions)

    async def get_open_orders(self) -> list[BrokerOrderResult]:
        return list(self.venue_orders)

    async def place_order(self, order: BrokerOrderRequest) -> BrokerOrderResult:
        self.place_calls += 1
        if self.place_calls == 1:
            # Venue actually accepted it before network timed out on response
            accepted = BrokerOrderResult(
                broker=self.broker_id,
                order_id="venue-oid-9001",
                client_order_id=order.client_order_id,
                symbol=order.symbol,
                side=order.side,
                order_type=order.order_type,
                status="OPEN",
                qty=order.qty,
                filled_qty=0.0,
            )
            self.venue_orders.append(accepted)
            raise BrokerTimeoutError("Simulated read timeout after submit")
        res = BrokerOrderResult(
            broker=self.broker_id,
            order_id=f"venue-oid-{9000 + self.place_calls}",
            client_order_id=order.client_order_id,
            symbol=order.symbol,
            side=order.side,
            order_type=order.order_type,
            status="OPEN",
            qty=order.qty,
            filled_qty=0.0,
        )
        self.venue_orders.append(res)
        return res

    async def modify_order(
        self, order_id: str, changes: BrokerOrderModifyRequest
    ) -> BrokerOrderResult:
        raise NotImplementedError

    async def cancel_order(self, order_id: str, symbol: str | None = None) -> BrokerOrderResult:
        self.cancel_attempts += 1
        if self.cancel_attempts == 1:
            raise BrokerTimeoutError("Transient cancel failure #1")
        return BrokerOrderResult(
            broker=self.broker_id,
            order_id=order_id,
            symbol=symbol or "BTCUSDT",
            side="BUY",
            order_type="LIMIT",
            status="CANCELLED",
            qty=1.0,
        )

    async def get_order_book(self, symbol: str, depth: int = 10) -> OrderBookSnapshot:
        return OrderBookSnapshot(
            symbol=symbol,
            provider=self.broker_id,
            bids=[OrderBookLevel(price=100.0, size=1.0)],
            asks=[OrderBookLevel(price=101.0, size=1.0)],
        )

    async def health_check(self) -> BrokerHealth:
        return await self.connect()


def test_deterministic_client_order_id_format() -> None:
    cid1 = generate_client_order_id("run-abc-123456", 7, {"symbol": "BTCUSDT", "qty": "0.1"})
    cid2 = generate_client_order_id("run-abc-123456", 7, {"qty": "0.1", "symbol": "BTCUSDT"})
    assert cid1 == cid2
    assert len(cid1) <= 36
    assert re.fullmatch(r"^QL_[A-Z0-9]{6}_\d+_[A-F0-9]{4}$", cid1)


def test_write_ahead_order_intent_timeout_resolution_prevents_duplicate(
    tmp_path: Path,
) -> None:
    async def _run() -> None:
        db_file = tmp_path / "p4_intent.db"
        engine = create_paper_engine(f"sqlite+aiosqlite:///{db_file}")
        session_factory = create_paper_session_factory(engine)
        await init_paper_db(engine)

        broker = FlakyTimeoutBroker()
        mgr = OrderIntentManager(session_factory=session_factory)
        req = BrokerOrderRequest(
            symbol="BTCUSDT",
            side="BUY",
            order_type="LIMIT",
            qty=0.25,
            price=50000.0,
            client_order_id="QL_RUN001_1_AAAA",
        )
        resolved = await mgr.dispatch_with_intent(
            broker=broker,
            broker_id="mock_timeout",
            order=req,
            run_id="run001",
            seq=1,
        )
        assert resolved.order_id == "venue-oid-9001"
        assert broker.place_calls == 1

        async with session_factory() as session:
            intent = await session.get(OrderIntent, 1)
            assert intent is not None
            assert intent.status == "SUBMITTED"
            assert intent.broker_order_id == "venue-oid-9001"

        await engine.dispose()

    asyncio.run(_run())


def test_execution_reconciler_detects_decimal_drift_and_syncs(tmp_path: Path) -> None:
    async def _run() -> None:
        db_file = tmp_path / "p4_reconcile.db"
        engine = create_paper_engine(f"sqlite+aiosqlite:///{db_file}")
        session_factory = create_paper_session_factory(engine)
        await init_paper_db(engine)

        broker = FlakyTimeoutBroker()
        broker.venue_positions.append(
            BrokerPosition(symbol="BTCUSDT", side="LONG", qty=1.5, avg_entry_price=60000.0)
        )
        paused_calls: list[str] = []

        async def _pause(status_label: str) -> list[str]:
            paused_calls.append(status_label)
            return ["live-run-1"]

        reconciler = ExecutionReconciler(
            session_factory=session_factory,
            active_brokers={"mock_timeout": broker},
        )
        reconciler.expected_positions_by_broker["mock_timeout"] = {"BTCUSDT": Decimal("0.5")}
        reconciler.expected_cash_by_broker["mock_timeout"] = Decimal("2500.00")
        reconciler.register_pause_callback(_pause)

        snap = await reconciler.reconcile_all(trigger="test")
        assert snap["state"] == "DRIFT"
        assert snap["drifted"] is True
        assert paused_calls == ["PAUSED_DRIFT"]
        kinds = {d["kind"] for d in snap["discrepancies"]}
        assert "POSITION_QTY_DRIFT" in kinds
        assert "CASH_BALANCE_DRIFT" in kinds

        async with session_factory() as session:
            rows = (await session.scalars(RiskAuditLog.__table__.select())).all()  # type: ignore[arg-type]
            assert len(rows) >= 1

        synced = await reconciler.sync_from_venue()
        assert synced["state"] == "SYNCED"
        assert synced["drifted"] is False
        assert reconciler.expected_positions_by_broker["mock_timeout"]["BTCUSDT"] == Decimal("1.5")

        await engine.dispose()

    asyncio.run(_run())


def test_feed_staleness_watchdog_thresholds_and_recovery() -> None:
    hub = MarketDataRegistry()
    now_mono = time.monotonic()

    # Binance 24/7 > 5.0s -> stale
    hub.mark_tick_received("BTCUSDT", mono_ts=now_mono - 7.0)
    stale, age, thresh = hub.is_feed_stale("BTCUSDT", now_mono=now_mono)
    assert stale is True
    assert thresh == 5.0
    assert age >= 6.5

    # Must see 3 consecutive fresh ticks to clear stale latch
    hub.mark_tick_received("BTCUSDT", mono_ts=now_mono + 1.0)
    assert hub.is_feed_stale("BTCUSDT", now_mono=now_mono + 1.5)[0] is True
    hub.mark_tick_received("BTCUSDT", mono_ts=now_mono + 2.0)
    assert hub.is_feed_stale("BTCUSDT", now_mono=now_mono + 2.5)[0] is True
    hub.mark_tick_received("BTCUSDT", mono_ts=now_mono + 3.0)
    assert hub.is_feed_stale("BTCUSDT", now_mono=now_mono + 3.5)[0] is False

    # Kotak NSE during IST market hours (Tuesday 11:00 IST) -> 10s threshold
    ist = ZoneInfo("Asia/Kolkata")
    in_hours = datetime(2026, 4, 7, 11, 0, tzinfo=ist)
    after_hours = datetime(2026, 4, 7, 18, 0, tzinfo=ist)
    hub.mark_tick_received("RELIANCE.NS", mono_ts=now_mono - 12.0)
    assert hub.is_feed_stale("RELIANCE.NS", now_mono=now_mono, now_ist=in_hours)[0] is True
    assert hub.is_feed_stale("RELIANCE.NS", now_mono=now_mono, now_ist=after_hours)[0] is False


def test_kill_switch_persistent_halt_and_retry_cancel_across_restart(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    db_file = tmp_path / "p4_halt.db"
    engine = create_paper_engine(f"sqlite+aiosqlite:///{db_file}")
    session_factory = create_paper_session_factory(engine)
    asyncio.run(init_paper_db(engine))

    monkeypatch.setattr(main_mod, "paper_db_engine", engine)
    monkeypatch.setattr(main_mod, "paper_session_factory", session_factory)
    monkeypatch.setattr(main_mod, "risk_manager", RiskManager(session_factory=session_factory))
    monkeypatch.setattr(main_mod, "_paper_db_initialized", False)
    monkeypatch.setitem(main_mod._KILL_SWITCH_STATE, main_mod.EnvironmentMode.LIVE, False)
    monkeypatch.setitem(main_mod._KILL_SWITCH_STATE, main_mod.EnvironmentMode.PAPER, False)

    broker = FlakyTimeoutBroker()
    monkeypatch.setitem(main_mod.connected_live_brokers, "binance", broker)
    main_mod.live_open_orders.append(("binance", "oid-retry-1", "BTCUSDT"))

    with TestClient(main_mod.app) as client:
        ks_resp = client.post("/api/v1/risk/kill-switch", json={"reason": "E2E halt test"})
        assert ks_resp.status_code == 200
        assert ks_resp.json()["halted"] is True
        assert ks_resp.json()["cancelled_orders"] >= 1
        assert broker.cancel_attempts == 2  # failed once, retried and succeeded

        # Simulate container restart while preserving DB
        monkeypatch.setattr(main_mod, "_paper_db_initialized", False)
        monkeypatch.setitem(main_mod._KILL_SWITCH_STATE, main_mod.EnvironmentMode.LIVE, False)
        asyncio.run(main_mod._ensure_paper_ready())
        assert main_mod._KILL_SWITCH_STATE[main_mod.EnvironmentMode.LIVE] is True

        rec_status = client.get("/api/execution/reconciliation/status")
        assert rec_status.status_code == 200
        assert rec_status.json()["state"] in {"SYNCED", "DRIFT"}

        step_up = client.post("/api/auth/step-up", json={"action": "reconcile_sync"})
        assert step_up.status_code == 200
        token = step_up.json()["step_up_token"]
        sync_resp = client.post(
            "/api/execution/reconciliation/sync",
            headers={"X-Step-Up-Token": token},
        )
        assert sync_resp.status_code == 200
        assert sync_resp.json()["state"] == "SYNCED"

        client.post("/api/v1/risk/kill-switch/reset")

    asyncio.run(engine.dispose())
