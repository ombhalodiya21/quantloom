from __future__ import annotations

import asyncio
from decimal import Decimal
from pathlib import Path
from types import SimpleNamespace
from uuid import uuid4

import pyotp
import pytest
import webauthn
from fastapi.testclient import TestClient
from sqlalchemy import select, text, update
from sqlalchemy.exc import IntegrityError

from app import main as main_mod
from app import security as sec_mod
from app.accounts import models as acc_models
from app.accounts import router as accounts_router
from app.accounts.audit import append_audit_event, verify_security_audit_chain
from app.backtest.engine import run_event_driven_backtest
from app.backtest.strategy import BarEvent, Strategy, StrategyContext
from app.config import settings
from app.market_data.base import LiveTick, OHLCVBar
from app.market_data.hub import MarketDataRegistry
from app.paper import (
    AlpacaPaperBroker,
    BinanceTestnetBroker,
    PaperTradingEngine,
    create_paper_engine,
    create_paper_session_factory,
    init_paper_db,
)
from app.risk.manager import append_risk_audit, verify_risk_audit_chain


def test_decimal_precision_crypto_8dp_and_inr_paise(tmp_path: Path) -> None:
    class FractionalStrategy(Strategy):
        def on_bar(self, context: StrategyContext, bar: BarEvent) -> None:
            if bar.index == 0:
                self.buy(context.symbol, Decimal("0.12345678"))
            elif bar.index == 2:
                self.sell(context.symbol, Decimal("0.12345678"))

    bars = [
        OHLCVBar(
            timestamp=1_700_000_000, open=100.01, high=100.05, low=100.00, close=100.01, volume=1000
        ),
        OHLCVBar(
            timestamp=1_700_003_600, open=100.02, high=100.08, low=100.01, close=100.05, volume=1000
        ),
        OHLCVBar(
            timestamp=1_700_007_200, open=101.23, high=101.30, low=101.20, close=101.25, volume=1000
        ),
        OHLCVBar(
            timestamp=1_700_010_800, open=101.25, high=101.35, low=101.20, close=101.30, volume=1000
        ),
    ]
    bt = run_event_driven_backtest(
        FractionalStrategy(),
        bars,
        symbol="BTCUSDT",
        initial_capital=Decimal("10000.00"),
        slippage_bps=Decimal("0"),
        commission_model="custom",
        commission_pct=Decimal("0"),
        max_volume_participation=Decimal("1"),
    )
    assert len(bt.trades) == 1
    expected_eq = 10000.0 + (101.25 - 100.01) * 0.12345678
    assert bt.metrics.final_equity == pytest.approx(expected_eq, abs=1e-2)

    async def paper_scenario() -> None:
        db_engine = create_paper_engine(
            f"sqlite+aiosqlite:///{(tmp_path / 'phase1_dec.db').as_posix()}"
        )
        await init_paper_db(db_engine)
        sf = create_paper_session_factory(db_engine)
        reg = MarketDataRegistry()
        engine = PaperTradingEngine(
            session_factory=sf,
            market_registry=reg,
            binance_testnet=BinanceTestnetBroker(),
            alpaca_paper=AlpacaPaperBroker(),
        )
        try:
            await engine.reset_portfolio(
                initial_cash=Decimal("100000.00"), currency="INR", slippage_bps=0
            )
            await reg._broadcast_tick(
                LiveTick(
                    symbol="RELIANCE.NS",
                    price=1312.55,
                    bid=1312.50,
                    ask=1312.55,
                    change_pct=0.0,
                    timestamp=1_700_000_000,
                    source="test",
                )
            )
            await engine.submit_order(
                symbol="RELIANCE.NS", side="BUY", order_type="MARKET", qty=0.1
            )
            await engine.submit_order(
                symbol="RELIANCE.NS", side="BUY", order_type="MARKET", qty=0.2
            )
            snap = await engine.get_snapshot()
            assert snap["positions"][0]["qty"] == pytest.approx(0.3, abs=1e-8)  # type: ignore[index]
        finally:
            await db_engine.dispose()

    asyncio.run(paper_scenario())


def test_hash_chained_audit_logs_and_tamper_detection(tmp_path: Path) -> None:
    async def scenario() -> None:
        db_engine = create_paper_engine(
            f"sqlite+aiosqlite:///{(tmp_path / 'audit_chain.db').as_posix()}"
        )
        await init_paper_db(db_engine)
        sf = create_paper_session_factory(db_engine)
        try:
            async with sf() as session:
                r1 = await append_audit_event(
                    session,
                    "PHASE1_CHAIN_1",
                    target_type="system",
                    target_id="check",
                    details={"step": 1},
                )
                r2 = await append_audit_event(
                    session,
                    "PHASE1_CHAIN_2",
                    target_type="system",
                    target_id="check",
                    details={"step": 2},
                )
                await append_risk_audit(
                    session,
                    event_type="TEST_RISK",
                    actor="pytest",
                    details="risk chain check",
                )
                await session.commit()
                assert r2.prev_hash == r1.entry_hash
                sec_res = await verify_security_audit_chain(session)
                risk_res = await verify_risk_audit_chain(session)
                assert sec_res["valid"] is True
                assert sec_res["checked"] == 2
                assert risk_res["valid"] is True
                assert risk_res["checked"] == 1

                # Mutate row in isolated test DB (without trigger) to prove chain detects tampering
                await session.execute(
                    update(acc_models.SecurityAuditLog)
                    .where(acc_models.SecurityAuditLog.id == r1.id)
                    .values(event_type="TAMPERED_EVENT")
                )
                await session.commit()
                bad_sec = await verify_security_audit_chain(session)
                assert bad_sec["valid"] is False
                assert bad_sec["broken_id"] == r1.id
        finally:
            await db_engine.dispose()

    asyncio.run(scenario())

    with TestClient(main_mod.app):
        async def _check_live_trigger() -> None:
            sf = main_mod.app.state.paper_session_factory
            async with sf() as session:
                row = await append_audit_event(
                    session,
                    "PHASE1_IMMUTABLE_CHECK",
                    target_type="system",
                    target_id="trigger",
                )
                await session.commit()
                # When Alembic trigger exists on security_audit_logs, UPDATE raises IntegrityError
                triggers = (
                    await session.execute(
                        text(
                            "SELECT name FROM sqlite_master "
                            "WHERE type='trigger' AND tbl_name='security_audit_logs'"
                        )
                    )
                ).fetchall()
                if triggers:
                    with pytest.raises(IntegrityError):
                        await session.execute(
                            update(acc_models.SecurityAuditLog)
                            .where(acc_models.SecurityAuditLog.id == row.id)
                            .values(event_type="TAMPERED")
                        )
                        await session.commit()
                    await session.rollback()

        asyncio.run(_check_live_trigger())


def test_totp_2fa_passkeys_rate_limiting_and_gdpr(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "quantloom_api_token", "")
    sec_mod.broker_api_rate_limiter.reset()
    accounts_router.auth_rate_limiter.reset()

    async def noop_dispatch(_kind: str, _email: str, _link: str) -> None:
        return None

    monkeypatch.setattr(accounts_router, "_dispatch_link", noop_dispatch)

    email = f"phase1-{uuid4().hex[:10]}@example.com"
    password = "StrongPhase1Password!2026"

    try:
        with TestClient(main_mod.app) as client:
            assert (
                client.post(
                    "/api/auth/signup",
                    json={"email": email, "password": password, "full_name": "Om Bhalodiya"},
                ).status_code
                == 202
            )
            login_res = client.post("/api/auth/login", json={"email": email, "password": password})
            assert login_res.status_code == 200
            token = login_res.json()["access_token"]
            headers = {"Authorization": f"Bearer {token}"}

            # 1. TOTP 2FA setup, verify, enforce on login, and disable
            setup = client.post("/api/account/2fa/totp/setup", headers=headers)
            assert setup.status_code == 200
            secret = setup.json()["secret"]
            assert setup.json()["totp_enabled"] is False

            valid_code = pyotp.TOTP(secret).now()
            assert (
                client.post(
                    "/api/account/2fa/totp/verify",
                    headers=headers,
                    json={"code": valid_code},
                ).status_code
                == 200
            )

            # Login without code -> 401 TOTP_REQUIRED
            missing_2fa = client.post(
                "/api/auth/login", json={"email": email, "password": password}
            )
            assert missing_2fa.status_code == 401
            assert missing_2fa.json()["detail"]["code"] == "TOTP_REQUIRED"

            # Login with wrong code -> 401
            bad_2fa = client.post(
                "/api/auth/login",
                json={"email": email, "password": password, "totp_code": "000000"},
            )
            assert bad_2fa.status_code == 401

            # Login with valid code -> 200
            ok_2fa = client.post(
                "/api/auth/login",
                json={"email": email, "password": password, "totp_code": pyotp.TOTP(secret).now()},
            )
            assert ok_2fa.status_code == 200
            assert ok_2fa.json()["user"]["totp_enabled"] is True

            # Disable 2FA cleanly
            assert (
                client.post(
                    "/api/account/2fa/totp/disable",
                    headers=headers,
                    json={"code": pyotp.TOTP(secret).now(), "password": password},
                ).status_code
                == 200
            )

            # 2. WebAuthn Passkey registration & passwordless login flow
            reg_opts = client.post(
                "/api/account/passkeys/register/options",
                headers=headers,
                json={"label": "YubiKey 5C"},
            )
            assert reg_opts.status_code == 200
            reg_cid = reg_opts.json()["challenge_id"]

            monkeypatch.setattr(
                webauthn,
                "verify_registration_response",
                lambda **_kwargs: SimpleNamespace(
                    credential_id=b"test-cred-id-123",
                    credential_public_key=b"test-pub-key-bytes",
                    sign_count=1,
                ),
            )
            reg_verify = client.post(
                "/api/account/passkeys/register/verify",
                headers=headers,
                json={
                    "challenge_id": reg_cid,
                    "label": "YubiKey 5C",
                    "credential": {"id": "dGVzdC1jcmVkLWlkLTEyMw", "response": {}},
                },
            )
            assert reg_verify.status_code == 201
            pk_id = reg_verify.json()["id"]
            assert len(client.get("/api/account/passkeys", headers=headers).json()) == 1

            login_opts = client.post("/api/auth/passkeys/login/options", json={"email": email})
            assert login_opts.status_code == 200
            login_cid = login_opts.json()["challenge_id"]

            monkeypatch.setattr(
                webauthn,
                "verify_authentication_response",
                lambda **_kwargs: SimpleNamespace(new_sign_count=2),
            )
            pk_login = client.post(
                "/api/auth/passkeys/login/verify",
                json={
                    "challenge_id": login_cid,
                    "credential": {"id": "dGVzdC1jcmVkLWlkLTEyMw", "response": {}},
                },
            )
            assert pk_login.status_code == 200
            assert pk_login.json()["user"]["email"] == email

            del_pk = client.delete(f"/api/account/passkeys/{pk_id}", headers=headers)
            assert del_pk.status_code == 200

            # 3. Per-user API metering & per-user rate-limiter key isolation
            sub = client.get("/api/billing/subscription", headers=headers)
            assert sub.status_code == 200
            assert sub.json()["usage"]["api_requests_today"] >= 1

            req_a = SimpleNamespace(
                state=SimpleNamespace(user_id="user-a"),
                client=SimpleNamespace(host="127.0.0.1"),
            )
            req_b = SimpleNamespace(
                state=SimpleNamespace(user_id="user-b"),
                client=SimpleNamespace(host="127.0.0.1"),
            )
            assert sec_mod._client_key(req_a, "brokers") != sec_mod._client_key(req_b, "brokers")  # type: ignore[arg-type]

            # 4. Admin audit chain verification endpoint (403 for user, 200 for Global Admin)
            assert (
                client.get("/api/admin/audit-logs/verify", headers=headers).status_code == 403
            )

            async def _promote_temp_admin() -> str:
                sf = main_mod.app.state.paper_session_factory
                async with sf() as session:
                    u = await session.scalar(
                        select(acc_models.User).where(acc_models.User.email == email)
                    )
                    assert u is not None
                    u.is_global_admin = True
                    u.role = "GLOBAL_ADMIN"
                    u.email_verified = True
                    await session.commit()
                    return u.id

            uid = asyncio.run(_promote_temp_admin())
            admin_res = client.get("/api/admin/audit-logs/verify", headers=headers)
            assert admin_res.status_code == 200
            assert admin_res.json()["security_chain"]["valid"] is True
            assert admin_res.json()["risk_chain"]["valid"] is True

            async def _demote_temp_admin() -> None:
                sf = main_mod.app.state.paper_session_factory
                async with sf() as session:
                    u = await session.get(acc_models.User, uid)
                    if u is not None:
                        u.is_global_admin = False
                        u.role = "USER"
                        await session.commit()

            asyncio.run(_demote_temp_admin())

            # 5. GDPR Export & Erasure (password required for local password accounts)
            gdpr_export = client.get("/api/account/gdpr/export", headers=headers)
            assert gdpr_export.status_code == 200
            export_body = gdpr_export.json()
            assert export_body["user"]["email"] == email
            assert "password_hash" not in export_body["user"]
            assert "totp_secret_encrypted" not in export_body["user"]

            gdpr_no_pwd = client.request(
                "DELETE",
                "/api/account/gdpr/delete",
                headers=headers,
                json={"confirm": "DELETE MY ACCOUNT"},
            )
            assert gdpr_no_pwd.status_code == 400

            gdpr_del = client.request(
                "DELETE",
                "/api/account/gdpr/delete",
                headers=headers,
                json={"confirm": "DELETE MY ACCOUNT", "password": password},
            )
            assert gdpr_del.status_code == 200
            assert gdpr_del.json()["deleted"] is True

            # Session & login must no longer work after erasure
            assert client.get("/api/auth/me", headers=headers).status_code == 401
            bad_login = client.post("/api/auth/login", json={"email": email, "password": password})
            assert bad_login.status_code == 401
    finally:
        accounts_router.auth_rate_limiter.reset()
        sec_mod.broker_api_rate_limiter.reset()
