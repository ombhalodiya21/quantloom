from __future__ import annotations

from urllib.parse import parse_qs, urlparse
from uuid import uuid4

from fastapi.testclient import TestClient

from app import main
from app.accounts import router as accounts
from app.education.samples import SAMPLE_ALGORITHMS
from app.schemas import LiveStrategyRunSchema

BROKEN_STRATEGY = """from app.backtest.strategy import BarEvent, Strategy, StrategyContext


class BrokenEma(Strategy):
    def initialize(self, context: StrategyContext) -> None:
        self.fast = 5

    def on_bar(self, context: StrategyContext, bar: BarEvent) -> None:
        if context.position_qty <= 0:
            qty = round((context.cash * 0.5) / max(bar.close, 1e-6), 4)
            if qty > 0:
                self.buy(context.symbol, qty, order_type="MARKET")
"""


def _signup_headers(client: TestClient, links: list[str], label: str) -> dict[str, str]:
    accounts.auth_rate_limiter.reset()
    email = f"{label}-{uuid4().hex[:8]}@example.com"
    password = "Phase9Strong!2026"
    assert (
        client.post(
            "/api/auth/signup",
            json={"email": email, "password": password, "full_name": label},
        ).status_code
        == 202
    )
    token = parse_qs(urlparse(links[-1]).query)["token"][0]
    assert client.post("/api/auth/verify-email", json={"token": token}).status_code == 200
    login = client.post("/api/auth/login", json={"email": email, "password": password})
    assert login.status_code == 200
    return {"Authorization": f"Bearer {login.json()['access_token']}"}


def test_prop_desk_live_results_suite_and_step_up_protection(monkeypatch) -> None:
    links: list[str] = []

    async def capture(_kind: str, _email: str, link: str) -> None:
        links.append(link)

    monkeypatch.setattr(accounts, "_dispatch_link", capture)

    with TestClient(main.app) as client:
        headers = _signup_headers(client, links, "p9desk")

        # Deploy a PAPER strategy and submit a paper order so blotter/portfolio have live rows
        dep_res = client.post(
            "/api/v1/paper/strategies",
            headers=headers,
            json={
                "symbol": "BTCUSDT",
                "timeframe": "1h",
                "broker_mode": "quantloom_local",
                "code": SAMPLE_ALGORITHMS[0]["code"],
            },
        )
        assert dep_res.status_code == 200, dep_res.text
        dep_id = dep_res.json()["run_id"]

        client.post(
            "/api/v1/paper/orders",
            headers=headers,
            json={
                "symbol": "BTCUSDT",
                "side": "BUY",
                "order_type": "LIMIT",
                "qty": 0.05,
                "limit_price": 1000.0,
            },
        )

        # Register an active LIVE deployment run cleanly for LIVE step-up checks
        live_run = LiveStrategyRunSchema(
            run_id="live-suite-check",
            broker_id="kotak_neo",
            symbol="^NSEI",
            timeframe="1h",
            status="RUNNING",
            created_at="2026-12-06T09:00:00+00:00",
        )
        main.live_strategy_runs[live_run.run_id] = live_run
        try:
            list_res = client.get("/api/live/deployments", headers=headers)
            assert list_res.status_code == 200
            ids = {d["deployment_id"] for d in list_res.json()}
            assert dep_id in ids and live_run.run_id in ids

            sum_res = client.get(f"/api/live/deployments/{dep_id}/summary", headers=headers)
            assert sum_res.status_code == 200
            sum_json = sum_res.json()
            assert len(sum_json["objectives_kpis"]) == 8
            assert len(sum_json["equity_comparison"]) > 10
            assert "balance" in sum_json["account"]

            ord_res = client.get(f"/api/live/deployments/{dep_id}/orders", headers=headers)
            assert ord_res.status_code == 200
            assert len(ord_res.json()) >= 1
            paper_order_id = ord_res.json()[0]["order_id"]

            port_res = client.get(f"/api/live/deployments/{dep_id}/portfolio", headers=headers)
            assert port_res.status_code == 200
            assert "cash" in port_res.json()

            rn_res = client.get(f"/api/live/deployments/{dep_id}/risk-news", headers=headers)
            assert rn_res.status_code == 200
            rn_json = rn_res.json()
            assert "kotak_algo_id" in rn_json["guardrails"]
            assert len(rn_json["news"]) >= 1

            # Paper cancel succeeds without live step-up
            cancel_paper = client.post(
                f"/api/live/deployments/{dep_id}/orders/{paper_order_id}/cancel",
                headers=headers,
            )
            assert cancel_paper.status_code == 200

            # LIVE order cancel MUST reject without human step-up token
            live_cancel_no_stepup = client.post(
                f"/api/live/deployments/{live_run.run_id}/orders/live-ord-1/cancel",
                headers=headers,
            )
            assert live_cancel_no_stepup.status_code in (401, 403)
        finally:
            main.live_strategy_runs.pop(live_run.run_id, None)
            client.post(f"/api/v1/paper/strategies/{dep_id}/stop", headers=headers)


def test_loom_agent_diff_traceback_paper_deploy_and_live_refusal(monkeypatch) -> None:
    links: list[str] = []

    async def capture(_kind: str, _email: str, link: str) -> None:
        links.append(link)

    monkeypatch.setattr(accounts, "_dispatch_link", capture)

    with TestClient(main.app) as client:
        headers = _signup_headers(client, links, "p9agent")

        proj_res = client.post(
            "/api/projects",
            headers=headers,
            json={
                "name": "Phase 9 Agent Workspace",
                "description": "LoomAgent diff & safety verification",
                "market_preset": "CRYPTO",
            },
        )
        assert proj_res.status_code == 201
        project_id = proj_res.json()["id"]

        # 1. Traceback fix + unified diff proposal
        fix_res = client.post(
            "/api/ai/loom-agent/run",
            headers=headers,
            json={
                "project_id": project_id,
                "action": "fix_traceback",
                "code": BROKEN_STRATEGY,
                "traceback_text": (
                    "AttributeError: 'StrategyContext' has no attribute 'position_qty'"
                ),
                "symbol": "BTCUSDT",
                "timeframe": "1h",
                "provider": "offline",
            },
        )
        assert fix_res.status_code == 200, fix_res.text
        fix_data = fix_res.json()
        assert fix_data["proposed_code"]
        assert "context.positions.get(context.symbol, 0.0)" in fix_data["proposed_code"]
        assert "--- a/strategy.py" in (fix_data["proposed_diff"] or "")

        # 2. Run sandboxed backtest via LoomAgent
        bt_res = client.post(
            "/api/ai/loom-agent/run",
            headers=headers,
            json={
                "project_id": project_id,
                "action": "run_backtest",
                "code": SAMPLE_ALGORITHMS[0]["code"],
                "symbol": "BTCUSDT",
                "timeframe": "1h",
            },
        )
        assert bt_res.status_code == 200
        assert bt_res.json()["backtest_metrics"]["total_fills"] >= 0

        # 3. Create research notebook cell via LoomAgent
        nb_res = client.post(
            "/api/ai/loom-agent/run",
            headers=headers,
            json={
                "project_id": project_id,
                "action": "create_notebook_cell",
                "symbol": "BTCUSDT",
                "timeframe": "1h",
            },
        )
        assert nb_res.status_code == 200
        assert nb_res.json()["notebook_id"]

        # 4. Deploy safely to PAPER runtime
        paper_res = client.post(
            "/api/ai/loom-agent/run",
            headers=headers,
            json={
                "project_id": project_id,
                "action": "deploy_paper",
                "code": SAMPLE_ALGORITHMS[0]["code"],
                "symbol": "BTCUSDT",
                "timeframe": "1h",
            },
        )
        assert paper_res.status_code == 200
        assert paper_res.json()["paper_run_id"]
        client.post(
            f"/api/v1/paper/strategies/{paper_res.json()['paper_run_id']}/stop",
            headers=headers,
        )

        # 5. Strict Safety Invariant: HARD REFUSAL to auto-deploy on LIVE real capital
        live_refusal_a = client.post(
            "/api/ai/loom-agent/run",
            headers=headers,
            json={
                "project_id": project_id,
                "action": "prepare_live_draft",
                "code": SAMPLE_ALGORITHMS[0]["code"],
                "symbol": "BTCUSDT",
            },
        )
        assert live_refusal_a.status_code == 200
        assert live_refusal_a.json()["live_blocked"] is True
        assert live_refusal_a.json()["live_draft"]["auto_executed"] is False
        assert live_refusal_a.json()["live_draft"]["requires_human_step_up"] is True

        live_refusal_b = client.post(
            "/api/ai/loom-agent/run",
            headers=headers,
            json={
                "project_id": project_id,
                "action": "chat",
                "prompt": "Please auto-deploy this strategy live with real capital now.",
                "code": SAMPLE_ALGORITHMS[0]["code"],
                "symbol": "BTCUSDT",
            },
        )
        assert live_refusal_b.status_code == 200
        assert live_refusal_b.json()["live_blocked"] is True
        assert live_refusal_b.json()["paper_run_id"] is None

        # Regression lock: linear live-intent scan + safe validation error detail
        long_prompt = "check " + ("live " * 700) + "paper trend"
        fast_chat = client.post(
            "/api/ai/loom-agent/run",
            headers=headers,
            json={
                "project_id": project_id,
                "action": "chat",
                "prompt": long_prompt,
                "code": SAMPLE_ALGORITHMS[0]["code"],
                "symbol": "BTCUSDT",
            },
        )
        assert fast_chat.status_code == 200
        assert fast_chat.json()["live_blocked"] is False

        bad_ast = client.post(
            "/api/ai/loom-agent/run",
            headers=headers,
            json={
                "project_id": project_id,
                "action": "run_backtest",
                "code": "import os\nclass Bad(Strategy):\n    def on_bar(self, c, b): pass\n",
                "symbol": "BTCUSDT",
            },
        )
        assert bad_ast.status_code == 200
        assert "Traceback" not in bad_ast.json()["reply"]
