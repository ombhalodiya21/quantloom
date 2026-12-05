from __future__ import annotations

import asyncio
import sqlite3
import sys
import time
from pathlib import Path

import pytest
from alembic.config import Config
from cryptography.fernet import Fernet
from fastapi.testclient import TestClient

from alembic import command
from app import main as main_mod
from app import security as sec_mod
from app.brokers.base import BrokerOrderRequest, BrokerOrderResult, BrokerPosition
from app.config import normalize_async_database_url, to_libpq_database_url
from app.paper import create_paper_engine, create_paper_session_factory, init_paper_db
from app.risk import FernetCredentialVault, RiskManager
from tests.test_phase5_brokers_risk import DummyPluginBroker

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT / "scripts") not in sys.path:
    sys.path.insert(0, str(REPO_ROOT / "scripts"))


def test_postgresql_and_sqlite_url_normalization_and_alembic_upgrade(tmp_path: Path) -> None:
    assert (
        normalize_async_database_url("postgresql://user:pass@postgres:5432/quantloom")
        == "postgresql+asyncpg://user:pass@postgres:5432/quantloom"
    )
    assert (
        normalize_async_database_url("postgres://user:pass@localhost:5432/db")
        == "postgresql+asyncpg://user:pass@localhost:5432/db"
    )
    assert (
        normalize_async_database_url("postgresql+psycopg2://u:p@host:5432/db")
        == "postgresql+asyncpg://u:p@host:5432/db"
    )
    assert (
        normalize_async_database_url("postgresql+asyncpg://u:p@postgres:5432/quantloom")
        == "postgresql+asyncpg://u:p@postgres:5432/quantloom"
    )
    assert (
        normalize_async_database_url("sqlite:///./quantloom_paper.db")
        == "sqlite+aiosqlite:///./quantloom_paper.db"
    )
    assert (
        to_libpq_database_url("postgresql+asyncpg://u:p@postgres:5432/quantloom")
        == "postgresql://u:p@postgres:5432/quantloom"
    )
    with pytest.raises(ValueError):
        normalize_async_database_url("mysql://user:pass@localhost/db")

    # Asyncpg dialect URL compiles cleanly into SQLAlchemy AsyncEngine without connecting
    pg_engine = create_paper_engine("postgresql://quantloom:pw@postgres:5432/quantloom")
    assert pg_engine.dialect.name == "postgresql"
    assert pg_engine.dialect.driver == "asyncpg"

    # Alembic migration cleanly creates all 9 tables on a fresh SQLite DB
    migrated_db = tmp_path / "alembic_migrated.db"
    alembic_cfg = Config(str(REPO_ROOT / "backend" / "alembic.ini"))
    alembic_cfg.set_main_option("script_location", str(REPO_ROOT / "backend" / "alembic"))
    alembic_cfg.set_main_option("sqlalchemy.url", f"sqlite+aiosqlite:///{migrated_db.as_posix()}")
    command.upgrade(alembic_cfg, "head")

    with sqlite3.connect(migrated_db) as con:
        tables = {
            row[0]
            for row in con.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()
        }
    assert {
        "paper_portfolios",
        "paper_orders",
        "paper_positions",
        "paper_fills",
        "paper_strategy_runs",
        "encrypted_broker_credentials",
        "risk_configs",
        "risk_audit_logs",
        "auth_revoked_tokens",
    }.issubset(tables)


def test_multifernet_rotation_and_rotate_master_key_script(tmp_path: Path) -> None:
    from rotate_master_key import rotate_database_credentials

    old_key = Fernet.generate_key().decode("utf-8")
    new_key = Fernet.generate_key().decode("utf-8")
    db_path = tmp_path / "vault_rotation.db"
    db_url = f"sqlite+aiosqlite:///{db_path.as_posix()}"

    async def scenario() -> None:
        engine = create_paper_engine(db_url)
        await init_paper_db(engine)
        session_factory = create_paper_session_factory(engine)
        try:
            # 1. Store encrypted credentials with old primary key
            old_vault = FernetCredentialVault(session_factory=session_factory, master_key=old_key)
            await old_vault.save_credential(
                broker_id="binance",
                environment="live",
                secrets_payload={"api_key": "BIN-KEY-1234", "api_secret": "BIN-SECRET-ABCD"},
            )
            await old_vault.save_credential(
                broker_id="kotak_neo",
                environment="prod",
                secrets_payload={"consumer_key": "KN-KEY-5678", "mpin": "654321"},
                whitelisted_static_ip="203.0.113.99",
            )

            # 2. MultiFernet ring (NEW_KEY,OLD_KEY) decrypts legacy rows transparently
            ring_vault = FernetCredentialVault(
                session_factory=session_factory,
                master_key=f"{new_key},{old_key}",
            )
            assert ring_vault.key_count == 2
            dec_bin = await ring_vault.get_decrypted_secrets("binance")
            assert dec_bin is not None
            assert dec_bin[0]["api_secret"] == "BIN-SECRET-ABCD"
        finally:
            await engine.dispose()

        # 3. Single-transaction rotation via scripts/rotate_master_key.py helper
        rotated = await rotate_database_credentials(db_url, f"{new_key},{old_key}")
        assert rotated == 2

        # 4. Verify ONLY new_key now decrypts everything and old_key alone is rejected
        verify_engine = create_paper_engine(db_url)
        verify_sf = create_paper_session_factory(verify_engine)
        try:
            new_only = FernetCredentialVault(session_factory=verify_sf, master_key=new_key)
            bin_after = await new_only.get_decrypted_secrets("binance")
            kn_after = await new_only.get_decrypted_secrets("kotak_neo")
            assert bin_after is not None and bin_after[0]["api_secret"] == "BIN-SECRET-ABCD"
            assert kn_after is not None and kn_after[0]["mpin"] == "654321"

            retired_only = FernetCredentialVault(session_factory=verify_sf, master_key=old_key)
            with pytest.raises(ValueError, match="Unable to decrypt"):
                await retired_only.get_decrypted_secrets("binance")
        finally:
            await verify_engine.dispose()

    asyncio.run(scenario())


def test_jwt_session_expiry_revocation_and_step_up_enforcement(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    sec_mod.broker_api_rate_limiter.reset()
    sec_mod.kill_switch_rate_limiter.reset()
    sec_mod.auth_session_store.reset()

    db_engine = create_paper_engine(
        f"sqlite+aiosqlite:///{(tmp_path / 'phase2_auth.db').as_posix()}"
    )
    session_factory = create_paper_session_factory(db_engine)
    master_key = Fernet.generate_key().decode("utf-8")
    vault = FernetCredentialVault(session_factory=session_factory, master_key=master_key)
    risk = RiskManager(session_factory=session_factory)

    monkeypatch.setattr(main_mod, "paper_db_engine", db_engine)
    monkeypatch.setattr(main_mod, "paper_session_factory", session_factory)
    monkeypatch.setattr(main_mod.paper_engine, "session_factory", session_factory)
    monkeypatch.setattr(main_mod.paper_strategy_manager, "session_factory", session_factory)
    monkeypatch.setattr(main_mod, "credential_vault", vault)
    monkeypatch.setattr(main_mod, "risk_manager", risk)
    monkeypatch.setattr(main_mod, "_paper_db_initialized", False)
    monkeypatch.setattr(sec_mod.settings, "quantloom_api_token", "bootstrap-admin-secret")
    monkeypatch.setattr(sec_mod.settings, "jwt_secret_key", "unit-test-jwt-signing-secret")
    main_mod.live_strategy_runs.clear()
    main_mod.live_open_orders.clear()

    broker = DummyPluginBroker(api_key="live-key-01")
    broker_positions = [
        BrokerPosition(symbol="BTCUSDT", side="LONG", qty=0.1, avg_entry_price=90000.0)
    ]

    async def fake_place(order: BrokerOrderRequest) -> BrokerOrderResult:
        return BrokerOrderResult(
            broker="binance",
            order_id="live-ord-1",
            symbol=order.symbol,
            side=order.side,
            order_type=order.order_type,
            status="OPEN",
            qty=order.qty,
        )

    async def fake_positions() -> list[BrokerPosition]:
        return broker_positions

    broker.place_order = fake_place  # type: ignore[method-assign]
    broker.get_positions = fake_positions  # type: ignore[method-assign]
    monkeypatch.setitem(main_mod.connected_live_brokers, "binance", broker)

    with TestClient(main_mod.app) as client:
        # 1. Wrong bootstrap token rejected on /api/auth/session
        bad_sess = client.post("/api/auth/session", json={"api_token": "wrong-secret"})
        assert bad_sess.status_code == 401

        # 2. Short-lived (1s) JWT expires and is rejected cleanly
        short_sess = client.post(
            "/api/auth/session",
            json={"api_token": "bootstrap-admin-secret", "ttl_seconds": 1},
        )
        assert short_sess.status_code == 200
        short_jwt = short_sess.json()["access_token"]
        assert (
            client.get(
                "/api/v1/brokers/plugins",
                headers={"Authorization": f"Bearer {short_jwt}"},
            ).status_code
            == 200
        )
        time.sleep(1.5)
        expired_res = client.get(
            "/api/v1/brokers/plugins",
            headers={"Authorization": f"Bearer {short_jwt}"},
        )
        assert expired_res.status_code == 401

        # 3. Valid JWT works, then immediate revocation returns 401
        sess = client.post(
            "/api/auth/session",
            headers={"Authorization": "Bearer bootstrap-admin-secret"},
            json={"ttl_seconds": 300},
        )
        assert sess.status_code == 200
        jwt_token = sess.json()["access_token"]
        auth_headers = {"Authorization": f"Bearer {jwt_token}"}

        assert client.get("/api/v1/brokers/plugins", headers=auth_headers).status_code == 200

        rev_res = client.post("/api/auth/session/revoke", headers=auth_headers)
        assert rev_res.status_code == 200 and rev_res.json()["revoked"] is True

        # Clear in-memory cache too -> proves DB blocklist persists revocation
        sec_mod.auth_session_store._revoked_jtis.clear()
        assert client.get("/api/v1/brokers/plugins", headers=auth_headers).status_code == 401

        # Re-issue clean session for step-up endpoint verification
        sess2 = client.post(
            "/api/auth/session",
            json={"api_token": "bootstrap-admin-secret", "ttl_seconds": 300},
        )
        auth_headers = {"Authorization": f"Bearer {sess2.json()['access_token']}"}

        # 4. High-risk live endpoints reject missing step-up header (403)
        strat_payload = {
            "broker_id": "binance",
            "symbol": "BTCUSDT",
            "timeframe": "1h",
            "code": (
                "from app.backtest.strategy import BarEvent, Strategy, StrategyContext\n\n"
                "class S(Strategy):\n"
                "    def on_bar(self, context: StrategyContext, bar: BarEvent) -> None:\n"
                "        pass\n"
            ),
        }
        assert (
            client.post(
                "/api/v1/live/strategies/start", headers=auth_headers, json=strat_payload
            ).status_code
            == 403
        )
        assert (
            client.post(
                "/api/v1/brokers/binance/orders",
                headers=auth_headers,
                json={"symbol": "BTCUSDT", "side": "BUY", "order_type": "MARKET", "qty": 0.01},
            ).status_code
            == 403
        )
        assert (
            client.post(
                "/api/v1/risk/flatten-all",
                headers=auth_headers,
                json={"reason": "No step up", "flatten_positions": True, "confirm_flatten": True},
            ).status_code
            == 403
        )
        assert (
            client.post(
                "/api/v1/brokers/credentials",
                headers=auth_headers,
                json={"broker_id": "binance", "environment": "testnet", "api_key": "k"},
            ).status_code
            == 403
        )
        assert client.post("/api/v1/vault/export", headers=auth_headers).status_code == 403

        # 5. Wrong-action step-up token rejected (403)
        wrong_su = client.post(
            "/api/auth/step-up",
            headers=auth_headers,
            json={"action": "vault_export", "confirm_phrase": "CONFIRM"},
        ).json()["step_up_token"]
        assert (
            client.post(
                "/api/v1/brokers/binance/orders",
                headers={**auth_headers, "X-QuantLoom-Step-Up": wrong_su},
                json={"symbol": "BTCUSDT", "side": "BUY", "order_type": "MARKET", "qty": 0.01},
            ).status_code
            == 403
        )

        # 6. Single-use nonce works once, then replay fails (403)
        vault_su = client.post(
            "/api/auth/step-up",
            headers=auth_headers,
            json={"action": "vault_update", "confirm_phrase": "CONFIRM"},
        ).json()["step_up_token"]
        assert (
            client.post(
                "/api/v1/brokers/credentials",
                headers={**auth_headers, "X-QuantLoom-Step-Up": vault_su},
                json={
                    "broker_id": "binance",
                    "environment": "testnet",
                    "api_key": "STEP-UP-KEY-9999",
                    "api_secret": "STEP-UP-SECRET-9999",
                },
            ).status_code
            == 200
        )
        replay_vault = client.post(
            "/api/v1/brokers/credentials",
            headers={**auth_headers, "X-QuantLoom-Step-Up": vault_su},
            json={"broker_id": "binance", "environment": "testnet", "api_key": "REPLAY"},
        )
        assert replay_vault.status_code == 403

        # Vault export under step-up returns encrypted ciphertexts ONLY + audit log
        export_su = client.post(
            "/api/auth/step-up",
            headers=auth_headers,
            json={"action": "vault_export", "confirm_phrase": "CONFIRM"},
        ).json()["step_up_token"]
        exp_res = client.post(
            "/api/v1/vault/export",
            headers={**auth_headers, "X-QuantLoom-Step-Up": export_su},
        )
        assert exp_res.status_code == 200
        assert "STEP-UP-SECRET-9999" not in exp_res.text
        assert exp_res.json()["credentials"][0]["encrypted_payload"].startswith("gAAAA")

        # Live strategy start + manual live order + Flatten All with fresh single-use tokens
        strat_su = client.post(
            "/api/auth/step-up",
            headers=auth_headers,
            json={"action": "live_strategy_start", "confirm_phrase": "CONFIRM"},
        ).json()["step_up_token"]
        started = client.post(
            "/api/v1/live/strategies/start",
            headers={**auth_headers, "X-QuantLoom-Step-Up": strat_su},
            json=strat_payload,
        )
        assert started.status_code == 200 and started.json()["status"] == "RUNNING"

        ord_su = client.post(
            "/api/auth/step-up",
            headers=auth_headers,
            json={"action": "live_order", "confirm_phrase": "CONFIRM"},
        ).json()["step_up_token"]
        placed = client.post(
            "/api/v1/brokers/binance/orders",
            headers={**auth_headers, "X-QuantLoom-Step-Up": ord_su},
            json={
                "symbol": "ETHUSDT",
                "side": "BUY",
                "order_type": "LIMIT",
                "qty": 1.0,
                "price": 100.0,
            },
        )
        assert placed.status_code == 200

        flat_su = client.post(
            "/api/auth/step-up",
            headers=auth_headers,
            json={"action": "flatten_all", "confirm_phrase": "CONFIRM"},
        ).json()["step_up_token"]
        flattened = client.post(
            "/api/v1/risk/flatten-all",
            headers={**auth_headers, "X-QuantLoom-Step-Up": flat_su},
            json={
                "reason": "Phase 2 E2E flatten",
                "flatten_positions": True,
                "confirm_flatten": True,
            },
        )
        assert flattened.status_code == 200
        assert flattened.json()["halted"] is True
        assert flattened.json()["flattened_positions"] == 1

    sec_mod.broker_api_rate_limiter.reset()
    sec_mod.kill_switch_rate_limiter.reset()
    sec_mod.auth_session_store.reset()
