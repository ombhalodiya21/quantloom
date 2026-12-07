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
    RateLimitExceededError,
    ScripMasterEntry,
    StaticIpMismatchError,
    TokenBucketRateLimiter,
)
from app.brokers.kotak_neo_adapter import resolve_ipv4_addresses
from app.paper import create_paper_engine, create_paper_session_factory
from app.risk import FernetCredentialVault, RiskManager

IST = ZoneInfo("Asia/Kolkata")


class MockKotakSDK:
    def __init__(self, *, expire_on_limits: bool = False) -> None:
        self.expire_on_limits = expire_on_limits
        self.placed_payloads: list[dict[str, Any]] = []
        self.subscribed = False

    def totp_login(self, **kwargs: Any) -> dict[str, Any]:
        return {"data": {"sid": "sid-view-1", "token": "tok-view-1"}}

    def totp_validate(self, **kwargs: Any) -> dict[str, Any]:
        return {
            "data": {
                "ok": True,
                "sid": "sid-trade-2",
                "token": "tok-trade-2",
                "baseUrl": "https://mis.kotaksecurities.com",
            }
        }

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

        # MKT with ref converts -> collared 'L' & slices > 1800 freeze_qty (4500 = 1800+1800+900)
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
        su1 = client.post("/api/auth/step-up", json={"action": "vault_update"}).json()[
            "step_up_token"
        ]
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
        su2 = client.post("/api/auth/step-up", json={"action": "kotak_reauth"}).json()[
            "step_up_token"
        ]
        reauth_resp = client.post(
            "/api/v1/brokers/kotak_neo/reauth",
            headers={"X-Step-Up-Token": su2},
            json={"totp_code": "123456", "mpin": "123456"},
        )
        assert reauth_resp.status_code == 200
        assert reauth_resp.json()["connected"] is True
        assert "ACTIVE" in reauth_resp.json()["message"]

    asyncio.run(db_engine.dispose())


def test_kotak_2026_ipv4_egress_stcode_errors_rate_caps_and_session_persistence(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import socket

    # 1. Force IPv4 socket.AF_INET resolution & AsyncHTTPTransport(local_address="0.0.0.0")
    seen_families: list[Any] = []

    def fake_getaddrinfo(
        host: str, port: Any, family: int = 0, type: int = 0, proto: int = 0, flags: int = 0
    ) -> list[Any]:
        seen_families.append(family)
        return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("104.26.10.1", int(port or 443)))]

    monkeypatch.setattr(socket, "getaddrinfo", fake_getaddrinfo)
    resolved = resolve_ipv4_addresses("gw-napi.kotaksecurities.com", 443)
    assert resolved == ["104.26.10.1"]
    assert seen_families == [socket.AF_INET]

    seen_transports: list[Any] = []

    class CaptureTransportClient:
        def __init__(self, *args: Any, **kwargs: Any) -> None:
            seen_transports.append(kwargs.get("transport"))

        async def __aenter__(self) -> CaptureTransportClient:
            return self

        async def __aexit__(self, *args: Any) -> None:
            return None

        async def get(self, url: str) -> httpx.Response:
            return httpx.Response(200, json={"ip": "198.51.100.44"})

    monkeypatch.setattr(httpx, "AsyncClient", CaptureTransportClient)
    broker_no_ip = KotakNeoBroker(
        access_token="trade-api-v2-token",
        mobile_number="9876543210",
        ucc="UCC9988",
        totp_secret=pyotp.random_base32(),
        mpin="654321",
        sdk_client=MockKotakSDK(),
    )

    async def _run_2026() -> None:
        # 2. Login, Portfolio & Health succeed WITHOUT whitelisted_static_ip set,
        # while LIVE order placement blocks with "Static IP Required for Live Orders"
        health = await broker_no_ip.connect()
        assert health.connected is True
        assert health.static_ip_verified is False
        assert "Static IP Required for Live Orders" in health.message
        assert seen_transports and isinstance(seen_transports[0], httpx.AsyncHTTPTransport)
        assert broker_no_ip.mobile_number == "+919876543210"
        assert broker_no_ip.session_base_url == "https://mis.kotaksecurities.com"
        assert broker_no_ip.session_sid == "sid-trade-2"
        assert broker_no_ip.session_token == "tok-trade-2"
        assert broker_no_ip.session_ip == "198.51.100.44"
        assert len(await broker_no_ip.get_balances()) == 1

        with pytest.raises(StaticIpMismatchError, match="Static IP Required for Live Orders"):
            await broker_no_ip.place_order(
                BrokerOrderRequest(
                    symbol="RELIANCE-EQ",
                    side="BUY",
                    order_type="LIMIT",
                    qty=1,
                    price=1300.0,
                )
            )

        # 3. Secondary static IP matches current egress IPv4 and optional algo_id is not required
        sdk2 = MockKotakSDK()
        broker_sec = KotakNeoBroker(
            access_token="trade-api-v2-token",
            ucc="UCC9988",
            totp_secret=pyotp.random_base32(),
            mpin="654321",
            whitelisted_static_ip="203.0.113.10",
            secondary_static_ip="198.51.100.44",
            algo_id="",
            sdk_client=sdk2,
        )
        h2 = await broker_sec.connect()
        assert h2.static_ip_verified is True
        ok_res = await broker_sec.place_order(
            BrokerOrderRequest(
                symbol="INFY-EQ",
                side="BUY",
                order_type="LIMIT",
                qty=2,
                price=1500.0,
                client_order_id="QL_CID_1",
            )
        )
        assert ok_res.status == "OPEN"
        assert "algo_id" not in ok_res.raw
        assert sdk2.placed_payloads[-1]["tag"] == "QL_CID_1"

        # 4. Daily cap <= 10,000 orders/day & rate limit strictly < 10/s
        broker_sec._daily_orders_count = 10_000
        with pytest.raises(RateLimitExceededError, match="10000 orders/day"):
            await broker_sec.place_order(
                BrokerOrderRequest(
                    symbol="INFY-EQ",
                    side="BUY",
                    order_type="LIMIT",
                    qty=1,
                    price=1500.0,
                )
            )
        broker_sec._daily_orders_count = 1

        # 5. Map stCode 100008 (unauthorized egress IPv4) and stCode 1037 (session IP mismatch)
        def _err_100008(**_kwargs: Any) -> dict[str, Any]:
            return {"stat": "Not_Ok", "stCode": 100008, "errMsg": "unauthorized"}

        sdk2.place_order = _err_100008  # type: ignore[method-assign]
        with pytest.raises(
            StaticIpMismatchError,
            match="Current egress IPv4 is not whitelisted in Kotak Neo Trade API",
        ):
            await broker_sec.place_order(
                BrokerOrderRequest(
                    symbol="INFY-EQ",
                    side="BUY",
                    order_type="LIMIT",
                    qty=1,
                    price=1500.0,
                )
            )

        expired_events: list[str] = []
        broker_sec.register_session_expired_callback(
            lambda reason: asyncio.sleep(0, result=expired_events.append(reason))
        )

        def _err_1037(**_kwargs: Any) -> dict[str, Any]:
            return {"stat": "Not_Ok", "stCode": 1037, "errMsg": "session ip doesnt match"}

        sdk2.place_order = _err_1037  # type: ignore[method-assign]
        with pytest.raises(StaticIpMismatchError, match="Session IP mismatch"):
            await broker_sec.place_order(
                BrokerOrderRequest(
                    symbol="INFY-EQ",
                    side="BUY",
                    order_type="LIMIT",
                    qty=1,
                    price=1500.0,
                )
            )
        assert broker_sec.session_state == "EXPIRED_NEEDS_TOTP"
        assert len(expired_events) == 1

    asyncio.run(_run_2026())

    # Reject invalid >=10/s rate or >10,000/day cap
    with pytest.raises(ValueError, match="10 orders/second"):
        TokenBucketRateLimiter(rate_per_sec=10.0)
    with pytest.raises(ValueError, match="10000/day"):
        KotakNeoBroker(access_token="at", max_orders_per_day=10_001)

    # 6. Persist secondary_static_ip + Trade API v2 session (baseUrl/sid/token) across restart
    _mock_ip_client(monkeypatch, "198.51.100.44")
    db_engine = create_paper_engine(f"sqlite+aiosqlite:///{(tmp_path / 'p2026.db').as_posix()}")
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

    sdk_persist = MockKotakSDK()
    monkeypatch.setitem(
        main_mod.broker_plugin_registry._plugins,
        "kotak_neo",
        BrokerPluginSpec(
            broker_id="kotak_neo",
            display_name="Kotak Neo Mock 2026",
            asset_classes=("IN_EQUITY", "IN_FNO"),
            supports_testnet=False,
            requires_static_ip=True,
            factory=lambda **kw: KotakNeoBroker(
                consumer_key=kw.get("consumer_key", ""),
                access_token=kw.get("access_token", ""),
                mobile_number=kw.get("mobile_number", ""),
                ucc=kw.get("ucc", ""),
                totp_secret=kw.get("totp_secret", ""),
                mpin=kw.get("mpin", ""),
                whitelisted_static_ip=kw.get("whitelisted_static_ip", ""),
                secondary_static_ip=kw.get("secondary_static_ip", ""),
                sdk_client=sdk_persist,
            ),
        ),
    )

    with TestClient(main_mod.app) as client:
        su1 = client.post("/api/auth/step-up", json={"action": "vault_update"}).json()[
            "step_up_token"
        ]
        save_resp = client.post(
            "/api/v1/brokers/credentials",
            headers={"X-Step-Up-Token": su1},
            json={
                "broker_id": "kotak_neo",
                "environment": "prod",
                "access_token": "kn-trade-api-v2",
                "mobile_number": "9876543210",
                "ucc": "UCC2026",
                "totp_secret": pyotp.random_base32(),
                "mpin": "123456",
                "whitelisted_static_ip": "203.0.113.10",
                "secondary_static_ip": "198.51.100.44",
            },
        )
        assert save_resp.status_code == 200
        assert save_resp.json()["secondary_static_ip"] == "198.51.100.44"

        connect_resp = client.post("/api/v1/brokers/kotak_neo/connect", json={"mpin": "123456"})
        assert connect_resp.status_code == 200
        assert connect_resp.json()["static_ip_verified"] is True

        exec_health = client.get("/api/execution/health").json()
        assert exec_health["kotak_session_base_url"] == "https://mis.kotaksecurities.com"
        assert exec_health["kotak_secondary_ip"] == "198.51.100.44"
        assert exec_health["kotak_static_ip_required_for_live"] is False

        # Simulate server restart by clearing in-memory broker cache and rebuilding from DB
        main_mod.connected_live_brokers.clear()
        restored = asyncio.run(main_mod._get_or_build_live_broker("kotak_neo"))
        assert isinstance(restored, KotakNeoBroker)
        assert restored.session_base_url == "https://mis.kotaksecurities.com"
        assert restored.session_sid == "sid-trade-2"
        assert restored.session_token == "tok-trade-2"
        assert restored.session_ip == "198.51.100.44"

    asyncio.run(db_engine.dispose())
