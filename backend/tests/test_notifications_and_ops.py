from __future__ import annotations

import asyncio
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import httpx
import pytest
from cryptography.fernet import Fernet
from fastapi.testclient import TestClient

from app import main as main_mod
from app.notifications import NotificationDispatcher, check_ist_morning_reauth_due
from app.paper import create_paper_engine, create_paper_session_factory, init_paper_db
from app.risk import FernetCredentialVault, NotificationConfig, RiskManager


def test_ist_morning_reauth_check() -> None:
    ist = ZoneInfo("Asia/Kolkata")
    morning_due = datetime(2026, 4, 7, 8, 50, tzinfo=ist)
    assert (
        check_ist_morning_reauth_due(
            session_state="UNAUTHENTICATED",
            session_ist_date=None,
            now_ist=morning_due,
        )
        is True
    )
    assert (
        check_ist_morning_reauth_due(
            session_state="ACTIVE",
            session_ist_date="2026-04-07",
            now_ist=morning_due,
        )
        is False
    )


def test_notification_dispatcher_encryption_dedup_rate_limit_and_api(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    db_file = tmp_path / "p7_notif.db"
    engine = create_paper_engine(f"sqlite+aiosqlite:///{db_file.as_posix()}")
    session_factory = create_paper_session_factory(engine)
    asyncio.run(init_paper_db(engine))

    vault = FernetCredentialVault(
        session_factory=session_factory,
        master_key=Fernet.generate_key().decode("utf-8"),
    )
    monkeypatch.setattr(main_mod, "paper_db_engine", engine)
    monkeypatch.setattr(main_mod, "paper_session_factory", session_factory)
    monkeypatch.setattr(main_mod, "credential_vault", vault)
    monkeypatch.setattr(main_mod, "risk_manager", RiskManager(session_factory=session_factory))
    monkeypatch.setattr(main_mod, "_paper_db_initialized", False)

    posted_requests: list[tuple[str, dict[str, object]]] = []

    class MockHttpClient:
        def __init__(self, *args: object, **kwargs: object) -> None:
            return None

        async def __aenter__(self) -> MockHttpClient:
            return self

        async def __aexit__(self, *args: object) -> None:
            return None

        async def post(self, url: str, json: dict[str, object] | None = None) -> httpx.Response:
            posted_requests.append((url, dict(json or {})))
            return httpx.Response(200, json={"ok": True})

    monkeypatch.setattr(httpx, "AsyncClient", MockHttpClient)

    dispatcher = NotificationDispatcher(
        session_factory=session_factory,
        vault=vault,
        dedup_window_seconds=60.0,
        max_per_minute=2,
    )

    async def _direct() -> None:
        await dispatcher.save_config(
            telegram_enabled=True,
            webhook_enabled=True,
            telegram_bot_token="12345:SECRET_BOT_TOK",
            telegram_chat_id="99887766",
            webhook_url="https://hooks.example.com/secret-hook",
        )
        async with session_factory() as session:
            row = await session.get(NotificationConfig, "default")
            assert row is not None
            assert row.encrypted_secrets is not None
            assert "SECRET_BOT_TOK" not in row.encrypted_secrets
            assert "secret-hook" not in row.encrypted_secrets

        first = await dispatcher.dispatch_alert(event_type="PAUSED_DRIFT", message="Drift #1")
        dup = await dispatcher.dispatch_alert(event_type="PAUSED_DRIFT", message="Drift #1")
        second = await dispatcher.dispatch_alert(event_type="FEED_STALE", message="Stale #2")
        third = await dispatcher.dispatch_alert(event_type="KILL_SWITCH", message="Kill #3")

        assert first["sent"] is True
        assert dup["skipped_reason"] == "deduplicated"
        assert second["sent"] is True
        assert third["skipped_reason"] == "rate_limited"

    asyncio.run(_direct())

    with TestClient(main_mod.app) as client:
        su = client.post("/api/auth/step-up", json={"action": "vault_update"}).json()[
            "step_up_token"
        ]
        put_res = client.put(
            "/api/notifications/config",
            headers={"X-Step-Up-Token": su},
            json={
                "telegram_enabled": True,
                "webhook_enabled": False,
                "telegram_bot_token": "99999:NEW_BOT_TOK",
                "telegram_chat_id": "11223344",
            },
        )
        assert put_res.status_code == 200
        assert put_res.json()["telegram_configured"] is True
        assert "NEW_BOT_TOK" not in put_res.text

        test_res = client.post("/api/notifications/test")
        assert test_res.status_code == 200
        assert test_res.json()["sent"] is True

        health_res = client.get("/api/execution/health")
        assert health_res.status_code == 200
        assert "reconciler_state" in health_res.json()

    asyncio.run(engine.dispose())
