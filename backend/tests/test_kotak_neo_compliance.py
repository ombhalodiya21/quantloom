from __future__ import annotations

import asyncio
from datetime import datetime
from decimal import Decimal
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

import httpx
import pyotp
import pytest
from cryptography.fernet import Fernet
from fastapi.testclient import TestClient

from app import main as main_mod
from app.brokers import (
    BrokerAuthError,
    BrokerError,
    BrokerOrderRequest,
    BrokerPluginSpec,
    KotakNeoBroker,
    ScripMasterEntry,
    StaticIpMismatchError,
)
from app.paper import create_paper_engine, create_paper_session_factory
from app.risk import FernetCredentialVault, RiskManager

IST = ZoneInfo("Asia/Kolkata")


class MockKotakSDK:
    def __init__(self, *, expire_on_limits: bool = False) -> None:
        self.expire_on_limits = expire_on_limits
        self.placed_payloads: list[dict[str, Any]] = []
        self.subscribed = False

    def totp_login(self, **kwargs: Any) -> dict[str, Any]:
        return {"data": {"sid": "sid-kotak-1"}}

    def totp_validate(self, **kwargs: Any) -> dict[str, Any]:
        return {"data": {"ok": True}}

    def limits(self) -> dict[str, Any]:
        if self.expire_on_limits:
            return {"stat": "Not_Ok", "errMsg": "401 Invalid JWT session expired"}
        return {"data": {"Net": 500000.0, "MarginUsed": 0.0}}

    def positions(self) -> dict[str, Any]:
        return {"data": []}

    def place_order(self, **kwargs: Any) -> dict[str, Any]:
        self.placed_payloads.append(kwargs)
        return {"stat": "Ok", "nOrdNo": f"KN-ORD-{len(self.placed_payloads)}"}

    def modify_order(self, **kwargs: Any) -> dict[str, Any]:
        return {"stat": "Ok", "nOrdNo": kwargs.get("order_id", "KN-ORD-1")}

    def cancel_order(self, **kwargs: Any) -> dict[str, Any]:
        return {"stat": "Ok", "nOrdNo": kwargs.get("order_id", "KN-ORD-1")}

    def subscribe(self, **kwargs: Any) -> None:
        self.subscribed = True

    def subscribe_to_orderfeed(self) -> None:
        return None


def _mock_ip_client(monkeypatch: pytest.MonkeyPatch, ip_addr: str = "203.0.113.88") -> None:
    class FakeIpClient:
        def __init__(self, *args: Any, **kwargs: Any) -> None:
            return None

        async def __aenter__(self) -> FakeIpClient:
            return self

        async def __aexit__(self, *args: Any) -> None:
            return None

        async def get(self, url: str) -> httpx.Response:
            return httpx.Response(200, json={"ip": ip_addr})

    monkeypatch.setattr(httpx, "AsyncClient", FakeIpClient)


def test_kotak_daily_session_lifecycle_and_expiry(monkeypatch: pytest.MonkeyPatch) -> None:
    _mock_ip_client(monkeypatch, "203.0.113.88")
    sdk = MockKotakSDK(expire_on_limits=True)
    expired_reasons: list[str] = []

    async def _on_exp(reason: str) -> None:
        expired_reasons.append(reason)

    broker = KotakNeoBroker(
        consumer_key="ck",
        mobile_number="+919876543210",
        totp_secret=pyotp.random_base32(),
        mpin="123456",
        whitelisted_static_ip="203.0.113.88",
        sdk_client=sdk,
    )
    broker.register_session_expired_callback(_on_exp)
    assert broker.session_state == "UNAUTHENTICATED"

    async def _run() -> None:
        await broker.connect()
        assert broker.session_state == "ACTIVE"

        # Runtime 401 session expiry triggers EXPIRED_NEEDS_TOTP and callback
        with pytest.raises(BrokerAuthError, match="SESSION_EXPIRED"):
            await broker.get_balances()
        assert broker.session_state == "EXPIRED_NEEDS_TOTP"
        assert len(expired_reasons) == 1

        # Re-auth restores ACTIVE cleanly
        sdk.expire_on_limits = False
        await broker.reauth()
        assert broker.session_state == "ACTIVE"

        # Rollover yesterday IST date forces EXPIRED_NEEDS_TOTP
        broker.session_ist_date = "2020-01-01"
        with pytest.raises(BrokerAuthError, match="SESSION_EXPIRED"):
            await broker.place_order(
                BrokerOrderRequest(
                    symbol="RELIANCE-EQ",
                    side="BUY",
                    order_type="L",
                    qty=1,
                    price=1300.0,
                )
            )
        assert broker.session_state == "EXPIRED_NEEDS_TOTP"

    asyncio.run(_run())


def test_kotak_scrip_master_freeze_qty_slicer_mpp_and_ist_hours(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _mock_ip_client(monkeypatch, "203.0.113.88")
    sdk = MockKotakSDK()
    broker = KotakNeoBroker(
        consumer_key="ck",
        mobile_number="+919876543210",
        totp_secret=pyotp.random_base32(),
        mpin="123456",
        whitelisted_static_ip="203.0.113.88",
        algo_id="SEBI-ALGO-2026",
        mpp_pct=1.5,
        enforce_market_hours=True,
        mis_square_off_hhmm="15:10",
        sdk_client=sdk,
    )
    broker.register_scrip_master_entries(
        [
            ScripMasterEntry(
                segment="NSE_FO",
                p_symbol="12345",
                p_trd_symbol="NIFTY26APR24000CE",
                lot_size=Decimal("75"),
                tick_size=Decimal("0.05"),
                expiry="2026-04-30",
                freeze_qty=Decimal("1800"),
            )
        ]
    )

    open_ist = datetime(2026, 4, 7, 11, 30, tzinfo=IST)  # Tuesday within hours
    holiday_ist = datetime(2026, 1, 26, 11, 30, tzinfo=IST)  # Republic Day 2026
    mis_late_ist = datetime(2026, 4, 7, 15, 12, tzinfo=IST)  # After 15:10 MIS cutoff

    async def _run() -> None:
        await broker.connect()

        # Holiday check blocks order
        broker.session_ist_date = holiday_ist.date().isoformat()
        with pytest.raises(BrokerError, match="MARKET_HOLIDAY"):
            await broker.place_order(
                BrokerOrderRequest(
                    symbol="NIFTY26APR24000CE",
                    side="BUY",
                    order_type="L",
                    qty=75,
                    price=120.0,
                    exchange_segment="nse_fo",
                ),
                now_ist=holiday_ist,
            )

        # MIS after 15:10 IST blocked
        broker.session_ist_date = mis_late_ist.date().isoformat()
        with pytest.raises(BrokerError, match="MIS_CUTOFF"):
            await broker.place_order(
                BrokerOrderRequest(
                    symbol="NIFTY26APR24000CE",
                    side="BUY",
                    order_type="L",
                    qty=75,
                    price=120.0,
                    product="MIS",
                    exchange_segment="nse_fo",
                ),
                now_ist=mis_late_ist,
            )

        broker.session_ist_date = open_ist.date().isoformat()

        # Non-lot multiple rejected
        with pytest.raises(BrokerError, match="LOT_SIZE"):
            await broker.place_order(
                BrokerOrderRequest(
                    symbol="NIFTY26APR24000CE",
                    side="BUY",
                    order_type="L",
                    qty=100,  # not multiple of 75
                    price=120.0,
                    exchange_segment="nse_fo",
                ),
                now_ist=open_ist,
            )

        # Unprotected market order without reference_price or mpp_pct=0 rejected
        with pytest.raises(BrokerError, match="MPP_REQUIRED"):
            await broker.place_order(
                BrokerOrderRequest(
                    symbol="NIFTY26APR24000CE",
                    side="BUY",
                    order_type="MKT",
                    qty=75,
                    mpp_pct=0.0,
                    exchange_segment="nse_fo",
                ),
                now_ist=open_ist,
            )

        # Valid MKT order with reference_price converts -> collared Limit ('L') and slices > 1800 freeze_qty!
        # 4500 = 1800 + 1800 + 900 (all exact multiples of 75)
        res = await broker.place_order(
            BrokerOrderRequest(
                symbol="NIFTY26APR24000CE",
                side="BUY",
                order_type="MKT",
                qty=4500,
                reference_price=100.0,
                mpp_pct=1.5,
                product="NRML",
                exchange_segment="nse_fo",
                client_order_id="QL_RUN01_1_AAAA",
            ),
            now_ist=open_ist,
        )
        assert res.order_type == "L"
        assert res.raw["algo_id"] == "SEBI-ALGO-2026"
        assert res.raw["sliced"] is True
        assert [p["quantity"] for p in sdk.placed_payloads] == ["1800", "1800", "900"]
        assert all(p["order_type"] == "L" and p["price"] == "101.5" for p in sdk.placed_payloads)
        tags = [p["tag"] for p in sdk.placed_payloads]
        assert len(set(tags)) == 3  # unique child clientOrderIds

        # Static IP mismatch check
        broker.whitelisted_static_ip = "198.51.100.1"
        broker._verified_ip_mono = 0.0
        with pytest.raises(StaticIpMismatchError):
            await broker.verify_static_ip(force=True)

    asyncio.run(_run())


def test_kotak_reauth_endpoint_live_without_restart(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _mock_ip_client(monkeypatch, "203.0.113.88")
    db_engine = create_paper_engine(f"sqlite+aiosqlite:///{(tmp_path / 'p6_reauth.db').as_posix()}")
    session_factory = create_paper_session_factory(db_engine)
    vault = FernetCredentialVault(
        session_factory=session_factory,
        master_key=Fernet.generate_key().decode("utf-8"),
    )
    monkeypatch.setattr(main_mod, "paper_db_engine", db_engine)
    monkeypatch.setattr(main_mod, "paper_session_factory", session_factory)
    monkeypatch.setattr(main_mod, "credential_vault", vault)
    monkeypatch.setattr(main_mod, "risk_manager", RiskManager(session_factory=session_factory))
    monkeypatch.setattr(main_mod, "_paper_db_initialized", False)
    main_mod.connected_live_brokers.clear()

    sdk = MockKotakSDK()
    monkeypatch.setitem(
        main_mod.broker_plugin_registry._plugins,
        "kotak_neo",
        BrokerPluginSpec(
            broker_id="kotak_neo",
            display_name="Kotak Neo Mock",
            asset_classes=("IN_EQUITY", "IN_FNO"),
            supports_testnet=False,
            requires_static_ip=True,
            factory=lambda **kw: KotakNeoBroker(
                consumer_key=kw.get("consumer_key", "ck"),
                mobile_number=kw.get("mobile_number", "+919876543210"),
                totp_secret=kw.get("totp_secret", ""),
                mpin=kw.get("mpin", "123456"),
                whitelisted_static_ip=kw.get("whitelisted_static_ip", ""),
                sdk_client=sdk,
            ),
        ),
    )

    with TestClient(main_mod.app) as client:
        su1 = client.post("/api/auth/step-up", json={"action": "vault_update"}).json()["step_up_token"]
        client.post(
            "/api/v1/brokers/credentials",
            headers={"X-Step-Up-Token": su1},
            json={
                "broker_id": "kotak_neo",
                "environment": "prod",
                "consumer_key": "kn-key",
                "mobile_number": "+919876543210",
                "totp_secret": pyotp.random_base32(),
                "mpin": "123456",
                "whitelisted_static_ip": "203.0.113.88",
            },
        )
        su2 = client.post("/api/auth/step-up", json={"action": "kotak_reauth"}).json()["step_up_token"]
        reauth_resp = client.post(
            "/api/v1/brokers/kotak_neo/reauth",
            headers={"X-Step-Up-Token": su2},
            json={"totp_code": "123456", "mpin": "123456"},
        )
        assert reauth_resp.status_code == 200
        assert reauth_resp.json()["connected"] is True
        assert "ACTIVE" in reauth_resp.json()["message"]

    asyncio.run(db_engine.dispose())
