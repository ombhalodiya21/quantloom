from __future__ import annotations

import ast
import asyncio
import json
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from pathlib import Path
from urllib.parse import parse_qs, urlparse
from uuid import uuid4

import httpx
from fastapi.testclient import TestClient
from sqlalchemy import select

from app import main
from app.accounts import router as accounts
from app.execution.supervisor import DeploymentSupervisor
from app.notifications import dispatcher as disp_mod
from app.notifications.dispatcher import NotificationDispatcher, _in_quiet_hours
from app.paper.models import PaperStrategyRun
from app.projects.models import BacktestRun
from app.risk.models import DeploymentRun, Notification, NotificationPreference
from app.security import SlidingWindowRateLimiter


def test_supervisor_has_no_float_calls() -> None:
    src = (
        Path(__file__).resolve().parents[1] / "app" / "execution" / "supervisor.py"
    ).read_text(encoding="utf-8")
    tree = ast.parse(src)
    float_calls = [
        node
        for node in ast.walk(tree)
        if isinstance(node, ast.Call)
        and isinstance(node.func, ast.Name)
        and node.func.id == "float"
    ]
    assert float_calls == []


def test_crash_auto_restart_watchdog_and_crash_loop_halt() -> None:
    """Verify 3 crashes restart cleanly via backoff, and the 4th halts in CRASH_LOOP_HALTED."""

    async def _run() -> None:
        await main.init_paper_db(main.paper_db_engine)
        session_factory = main.paper_session_factory

        vault = main.credential_vault
        dispatcher = NotificationDispatcher(session_factory=session_factory, vault=vault)
        supervisor = DeploymentSupervisor(
            session_factory=session_factory,
            notification_dispatcher=dispatcher,
            backoff_schedule=(Decimal("0.01"), Decimal("0.02"), Decimal("0.03")),
            max_restarts=3,
            restart_window_seconds=900,
            max_concurrent_per_user=5,
        )

        attempts = 0
        uid = f"watchdog-{uuid4().hex[:8]}"

        async def crashing_worker(dep_id: str, stop_event: asyncio.Event) -> None:
            nonlocal attempts
            _ = stop_event
            attempts += 1
            await supervisor.append_log(
                deployment_id=dep_id,
                level="INFO",
                message=f"Boot attempt #{attempts}",
            )
            raise RuntimeError(f"Simulated crash #{attempts}")

        dep = await supervisor.start_deployment(
            user_id=uid,
            broker="quantloom_local",
            mode="PAPER",
            symbol="BTCUSDT",
            timeframe="1h",
            worker_fn=crashing_worker,
        )
        dep_id = str(dep["deployment_id"])
        task = supervisor._tasks[dep_id]
        # Each simulated restart persists logs, deployment state, and notifications
        # through separate async SQLite transactions. Allow slower Windows CI/dev
        # runners enough time to finish the full restart sequence.
        await asyncio.wait_for(task, timeout=30.0)

        final_dep = await supervisor.get_deployment_dict(dep_id)
        assert attempts == 4
        assert final_dep["restart_count"] == 3
        assert final_dep["status"] == "CRASH_LOOP_HALTED"

        logs = await supervisor.query_logs(deployment_id=dep_id, level="CRITICAL")
        assert any("CRASH_LOOP_HALTED" in item["message"] for item in logs)

        async with session_factory() as session:
            alerts = list(
                (
                    await session.scalars(
                        select(Notification).where(
                            Notification.user_id == uid,
                            Notification.severity == "CRITICAL",
                        )
                    )
                ).all()
            )
        assert alerts, "Expected a CRITICAL notification when CRASH_LOOP_HALTED triggers."
        assert any("Halted" in n.title or "CRASH_LOOP_HALTED" in n.body for n in alerts)

    asyncio.run(_run())


def test_quiet_hours_and_multi_channel_dispatcher(monkeypatch) -> None:
    """Verify quiet hours suppress non-CRITICAL alerts while CRITICAL bypasses."""
    posted: list[tuple[str, dict]] = []

    class _FakeResp:
        def __init__(self, status_code: int = 200) -> None:
            self.status_code = status_code

    class _FakeClient:
        def __init__(self, *args, **kwargs) -> None:
            _ = (args, kwargs)

        async def __aenter__(self) -> _FakeClient:
            return self

        async def __aexit__(self, *args) -> None:
            _ = args

        async def post(self, url: str, **kwargs) -> _FakeResp:
            posted.append((url, kwargs))
            return _FakeResp(200)

    monkeypatch.setattr(httpx, "AsyncClient", _FakeClient)
    sent_emails: list[dict] = []

    async def _fake_email(**kwargs) -> dict:
        sent_emails.append(kwargs)
        return {"channel": "email", "ok": True}

    monkeypatch.setattr(disp_mod, "send_notification_email", _fake_email)

    now_utc = datetime.now(UTC)
    q_start = (now_utc - timedelta(minutes=30)).strftime("%H:%M")
    q_end = (now_utc + timedelta(minutes=30)).strftime("%H:%M")
    assert _in_quiet_hours(start_hhmm=q_start, end_hhmm=q_end, timezone_name="UTC")

    async def _run() -> None:
        await main.init_paper_db(main.paper_db_engine)
        session_factory = main.paper_session_factory
        vault = main.credential_vault
        dispatcher = NotificationDispatcher(session_factory=session_factory, vault=vault)

        await dispatcher.save_config(
            telegram_enabled=True,
            webhook_enabled=True,
            email_enabled=True,
            sms_enabled=True,
            telegram_bot_token="12345:FAKE_BOT_TOKEN",
            telegram_chat_id="99887766",
            webhook_url="https://ntfy.sh/quantloom_test_topic",
            webhook_kind="ntfy",
            email_to="quant@example.com",
            sms_to="+919900112233",
            sms_webhook_url="https://sms-gateway.example.local/send",
            sms_api_key="sms-secret",
        )

        uid = f"prefs-{uuid4().hex[:8]}"
        async with session_factory() as session:
            session.add(
                NotificationPreference(
                    user_id=uid,
                    channels_json={
                        "ORDER_FILL": {
                            "in_app": True,
                            "email": True,
                            "telegram": True,
                            "webhook": True,
                            "sms": False,
                        },
                        "CRASH_LOOP_HALTED": {
                            "in_app": True,
                            "email": True,
                            "telegram": True,
                            "webhook": True,
                            "sms": True,
                        },
                    },
                    quiet_hours_start=q_start,
                    quiet_hours_end=q_end,
                    timezone="UTC",
                )
            )
            await session.commit()

        quiet_res = await dispatcher.dispatch_alert(
            event_type="ORDER_FILL",
            message="Filled 1.0 BTCUSDT",
            severity="INFO",
            user_id=uid,
            category="FILL",
            bypass_limits=True,
        )
        assert quiet_res["sent"] is False
        assert quiet_res["skipped_reason"] == "quiet_hours"
        assert quiet_res["in_app_saved"] is True
        assert len(posted) == 0

        crit_res = await dispatcher.dispatch_alert(
            event_type="CRASH_LOOP_HALTED",
            message="Strategy crashed 4 times",
            severity="CRITICAL",
            user_id=uid,
            category="ERROR",
            bypass_limits=True,
        )
        assert crit_res["sent"] is True
        channels_sent = {d["channel"] for d in crit_res["deliveries"] if d.get("ok")}
        assert {"telegram", "webhook", "email", "sms"}.issubset(channels_sent)
        assert len(sent_emails) == 1
        urls = [u for u, _ in posted]
        assert any("api.telegram.org" in u for u in urls)
        assert any("ntfy.sh" in u for u in urls)
        assert any("sms-gateway.example.local" in u for u in urls)

    asyncio.run(_run())


def test_live_deployments_isolation_drift_logs_and_notification_api(monkeypatch) -> None:
    links: list[str] = []

    async def capture(_kind: str, _email: str, link: str) -> None:
        links.append(link)

    monkeypatch.setattr(accounts, "_dispatch_link", capture)
    monkeypatch.setattr(
        accounts,
        "auth_rate_limiter",
        SlidingWindowRateLimiter(max_requests=100, window_seconds=900),
    )

    with TestClient(main.app) as client:
        email = f"m4ops-{uuid4().hex[:8]}@example.com"
        password = "PackALiveOps!2026"
        assert (
            client.post(
                "/api/auth/signup",
                json={"email": email, "password": password, "full_name": "M4 Ops"},
            ).status_code
            == 202
        )
        token = parse_qs(urlparse(links[-1]).query)["token"][0]
        assert client.post("/api/auth/verify-email", json={"token": token}).status_code == 200
        login = client.post("/api/auth/login", json={"email": email, "password": password})
        assert login.status_code == 200
        headers = {"Authorization": f"Bearer {login.json()['access_token']}"}

        # Seed a baseline BacktestRun and ensure clean deployment quota for this user
        async def _seed_baseline() -> str:
            sf = main.app.state.paper_session_factory
            bt_id = f"bt-m4-{uuid4().hex[:8]}"
            async with sf() as session:
                run = BacktestRun(
                    id=bt_id,
                    user_id="seed",
                    symbol="BTCUSDT",
                    timeframe="1h",
                    name="Baseline Momentum",
                    equity_curve_json=[
                        {"timestamp": 1700000000 + i * 3600, "value": 100000 + i * 350}
                        for i in range(15)
                    ],
                    metrics_json={"sharpe": 1.65, "cagr_pct": 18.2},
                )
                session.add(run)
                await session.commit()
            return bt_id

        baseline_id = asyncio.run(_seed_baseline())

        # Ensure emergency kill switch is disengaged before launching deployments
        reset_res = client.post("/api/v1/risk/kill-switch/reset", headers=headers)
        assert reset_res.status_code == 200, reset_res.text

        # Start 2 concurrent PAPER deployments
        d1_res = client.post(
            "/api/live/deployments",
            headers=headers,
            json={
                "broker": "quantloom_local",
                "mode": "PAPER",
                "symbol": "BTCUSDT",
                "timeframe": "1h",
                "baseline_backtest_id": baseline_id,
            },
        )
        assert d1_res.status_code == 201, d1_res.text
        d1_id = d1_res.json()["deployment_id"]

        d2_res = client.post(
            "/api/live/deployments",
            headers=headers,
            json={
                "broker": "quantloom_local",
                "mode": "PAPER",
                "symbol": "ETHUSDT",
                "timeframe": "15m",
            },
        )
        assert d2_res.status_code == 201, d2_res.text
        d2_id = d2_res.json()["deployment_id"]

        listed = client.get("/api/live/deployments", headers=headers)
        assert listed.status_code == 200
        ids = {row["deployment_id"] for row in listed.json()}
        assert d1_id in ids and d2_id in ids

        # Enforce concurrent quota when saturated
        sup: DeploymentSupervisor = main.app.state.deployment_supervisor
        orig_limit = sup.max_concurrent_per_user
        sup.max_concurrent_per_user = 2
        try:
            quota_res = client.post(
                "/api/live/deployments",
                headers=headers,
                json={"broker": "quantloom_local", "mode": "PAPER", "symbol": "SOLUSDT"},
            )
            assert quota_res.status_code == 429
        finally:
            sup.max_concurrent_per_user = orig_limit

        # Drift cone expectation check
        async def _inject_curve_and_logs() -> None:
            sf = main.app.state.paper_session_factory
            async with sf() as session:
                row = await session.get(DeploymentRun, d1_id)
                assert row is not None
                row.equity_curve_json = [
                    {"timestamp": 1700000000 + i * 3600, "value": 100000 + i * 1200}
                    for i in range(12)
                ]
                await session.commit()
            await sup.append_log(
                deployment_id=d1_id,
                level="WARN",
                message="Slippage spike observed on order #102",
            )

        asyncio.run(_inject_curve_and_logs())

        cone = client.get(f"/api/live/deployments/{d1_id}/vs-expectation", headers=headers)
        assert cone.status_code == 200, cone.text
        cone_body = cone.json()
        assert cone_body["status"] in {"OUTPERFORMING", "WITHIN_BAND", "UNDERPERFORMING_DRIFT"}
        assert len(cone_body["series"]) >= 12
        first_pt = cone_body["series"][1]
        assert first_pt["upper_2sigma"] >= first_pt["upper_1sigma"] >= first_pt["expected_equity"]
        assert first_pt["lower_2sigma"] <= first_pt["lower_1sigma"] <= first_pt["expected_equity"]

        # Searchable logs filter
        logs_res = client.get(
            f"/api/live/deployments/{d1_id}/logs",
            headers=headers,
            params={"q": "Slippage", "level": "WARN"},
        )
        assert logs_res.status_code == 200
        log_rows = logs_res.json()
        assert len(log_rows) >= 1
        assert "Slippage" in log_rows[0]["message"]

        # Stop d1 cleanly and verify d2 remains RUNNING
        stop_d1 = client.post(
            f"/api/live/deployments/{d1_id}/stop",
            headers=headers,
            json={"reason": "Test graceful stop"},
        )
        assert stop_d1.status_code == 200
        assert stop_d1.json()["status"] == "STOPPED"

        after_stop = {
            row["deployment_id"]: row["status"]
            for row in client.get("/api/live/deployments", headers=headers).json()
        }
        assert after_stop[d2_id] == "RUNNING"

        # Liquidate d2 cleanly (requires no step-up for PAPER, clean liquidation)
        liq_d2 = client.post(
            f"/api/live/deployments/{d2_id}/liquidate",
            headers=headers,
            json={"reason": "Test scoped liquidate"},
        )
        assert liq_d2.status_code == 200
        assert liq_d2.json()["status"] == "LIQUIDATED"

        # Notification Center endpoints (preferences, test-alert, list, read, read-all)
        prefs_put = client.put(
            "/api/notifications/preferences",
            headers=headers,
            json={
                "channels": {
                    "ORDER_FILL": {
                        "in_app": True,
                        "email": False,
                        "telegram": True,
                        "webhook": False,
                        "sms": False,
                    }
                },
                "quiet_hours_start": None,
                "quiet_hours_end": None,
                "timezone": "Asia/Kolkata",
            },
        )
        assert prefs_put.status_code == 200
        assert prefs_put.json()["timezone"] == "Asia/Kolkata"

        prefs_get = client.get("/api/notifications/preferences", headers=headers)
        assert prefs_get.status_code == 200
        assert prefs_get.json()["timezone"] == "Asia/Kolkata"

        test_alert = client.post(
            "/api/notifications/test-alert",
            headers=headers,
            json={"message": "M4 test alert check"},
        )
        assert test_alert.status_code == 200

        notif_list = client.get("/api/notifications", headers=headers)
        assert notif_list.status_code == 200
        notif_items = notif_list.json()["items"]
        assert len(notif_items) >= 1
        first_id = notif_items[0]["id"]

        mark_one = client.post(f"/api/notifications/{first_id}/read", headers=headers)
        assert mark_one.status_code == 200
        assert mark_one.json()["read_at"] is not None

        mark_all = client.post("/api/notifications/read-all", headers=headers)
        assert mark_all.status_code == 200

        # Ensure any unused PaperStrategyRun isn't blocking anything
        _ = PaperStrategyRun
        _ = json
