from __future__ import annotations

import ast
import time
from decimal import Decimal
from pathlib import Path
from urllib.parse import parse_qs, urlparse
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from app import main
from app.accounts import router as accounts
from app.quant.optimizer import (
    ParamRangeSpec,
    build_trial_param_sets,
    inject_strategy_params,
)
from app.quant.reports import compute_statutory_tax_breakdown

EMA_TEST_STRATEGY = """from app.backtest.strategy import BarEvent, Strategy, StrategyContext


class ParamEmaStrategy(Strategy):
    def initialize(self, context: StrategyContext) -> None:
        self.fast_period = 5
        self.slow_period = 15
        self.fast_ema = None
        self.slow_ema = None
        context.log(f"INIT fast={self.fast_period} slow={self.slow_period}")

    def _ema(self, prev, price, period):
        alpha = 2.0 / (period + 1)
        return price if prev is None else (price - prev) * alpha + prev

    def on_bar(self, context: StrategyContext, bar: BarEvent) -> None:
        self.fast_ema = self._ema(self.fast_ema, bar.close, self.fast_period)
        self.slow_ema = self._ema(self.slow_ema, bar.close, self.slow_period)
        qty_held = context.positions.get(context.symbol, 0.0)
        if self.fast_ema > self.slow_ema and qty_held <= 0.0:
            qty = round((context.cash * 0.5) / max(bar.close, 1e-6), 4)
            if qty > 0:
                self.buy(context.symbol, qty, order_type="MARKET")
        elif self.fast_ema < self.slow_ema and qty_held > 0.0:
            self.sell(context.symbol, qty_held, order_type="MARKET")
"""


def test_quant_reports_and_optimizer_have_no_float_calls() -> None:
    quant_dir = Path(__file__).resolve().parents[1] / "app" / "quant"
    for filename in ("reports.py", "optimizer.py"):
        source = (quant_dir / filename).read_text(encoding="utf-8")
        tree = ast.parse(source)
        float_calls = [
            node
            for node in ast.walk(tree)
            if isinstance(node, ast.Call)
            and isinstance(node.func, ast.Name)
            and node.func.id == "float"
        ]
        assert float_calls == [], f"Unexpected float() calls in {filename}"


def test_statutory_tax_breakdown_decimal_india_and_binance() -> None:
    india_tax = compute_statutory_tax_breakdown(
        fills=[
            {
                "side": "BUY",
                "qty": "10",
                "price": "1000",
                "commission": "12.50",
                "slippage_cost": "1.25",
            },
            {
                "side": "SELL",
                "qty": "10",
                "price": "1100",
                "commission": "13.50",
                "slippage_cost": "1.35",
            },
        ],
        commission_model="kotak_neo_equity",
        india_segment="NSE_EQ_CNC",
        slippage_bps=5,
    )
    assert india_tax["india_segment"] == "NSE_EQ_CNC"
    assert Decimal(india_tax["gross_turnover"]) == Decimal("21000.00")
    assert Decimal(india_tax["stt"]) == Decimal("21.00")
    assert Decimal(india_tax["stamp_duty"]) == Decimal("2.00")
    assert Decimal(india_tax["total_taxes_and_fees"]) > Decimal("0")

    binance_tax = compute_statutory_tax_breakdown(
        fills=[
            {"side": "BUY", "qty": "1", "price": "50000", "commission": "50", "slippage_cost": "5"}
        ],
        commission_model="binance_spot",
        slippage_bps=5,
    )
    assert Decimal(binance_tax["engine_commission"]) == Decimal("50.00")
    assert Decimal(binance_tax["stt"]) == Decimal("0.00")


def test_optimizer_grid_cap_random_seed_and_ast_injection() -> None:
    with pytest.raises(ValueError, match="limit 200"):
        build_trial_param_sets(
            param_space=[
                ParamRangeSpec(
                    name="a", min_val=Decimal("1"), max_val=Decimal("20"), step=Decimal("1")
                ),
                ParamRangeSpec(
                    name="b", min_val=Decimal("1"), max_val=Decimal("20"), step=Decimal("1")
                ),
            ],
            mode="GRID",
            max_trials=200,
        )

    space = [
        ParamRangeSpec(
            name="fast_period", min_val=Decimal("4"), max_val=Decimal("16"), step=Decimal("2")
        ),
        ParamRangeSpec(
            name="slow_period", min_val=Decimal("20"), max_val=Decimal("40"), step=Decimal("5")
        ),
    ]
    sample_a, total_a = build_trial_param_sets(
        param_space=space, mode="RANDOM", max_trials=8, seed=42
    )
    sample_b, total_b = build_trial_param_sets(
        param_space=space, mode="RANDOM", max_trials=8, seed=42
    )
    assert total_a == total_b == 35
    assert len(sample_a) == 8
    assert sample_a == sample_b

    mutated = inject_strategy_params(EMA_TEST_STRATEGY, {"fast_period": 8, "slow_period": 26})
    assert "PARAMS = {'fast_period': 8, 'slow_period': 26}" in mutated
    assert "self.fast_period = 8" in mutated
    assert "self.slow_period = 26" in mutated


def test_backtest_history_report_compare_and_optimizer_endpoints(monkeypatch) -> None:
    links: list[str] = []

    async def capture(_kind: str, _email: str, link: str) -> None:
        links.append(link)

    monkeypatch.setattr(accounts, "_dispatch_link", capture)

    def create_account(client: TestClient, label: str) -> str:
        email = f"{label}-{uuid4().hex[:8]}@example.com"
        password = "Phase5Strong!2026"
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
        return str(login.json()["access_token"])

    with TestClient(main.app) as client:
        owner_token = create_account(client, "p5owner")
        outsider_token = create_account(client, "p5outsider")
        owner_headers = {"Authorization": f"Bearer {owner_token}"}
        outsider_headers = {"Authorization": f"Bearer {outsider_token}"}

        proj_res = client.post(
            "/api/projects",
            headers=owner_headers,
            json={
                "name": "Phase 5 Quant Project",
                "description": "Reports & optimizer verification",
                "market_preset": "CRYPTO",
            },
        )
        assert proj_res.status_code == 201
        project_id = proj_res.json()["id"]

        run_a = client.post(
            "/api/v1/backtest/run",
            headers=owner_headers,
            json={
                "project_id": project_id,
                "symbol": "BTCUSDT",
                "timeframe": "1h",
                "provider": "auto",
                "initial_capital": 100000,
                "slippage_bps": 5,
                "commission_model": "binance_spot",
                "commission_pct": 0.1,
                "limit": 120,
                "code": EMA_TEST_STRATEGY,
            },
        )
        assert run_a.status_code == 200, run_a.text
        run_a_id = run_a.json()["run_id"]
        assert run_a_id

        run_b = client.post(
            "/api/v1/backtest/run",
            headers=owner_headers,
            json={
                "project_id": project_id,
                "symbol": "BTCUSDT",
                "timeframe": "1h",
                "provider": "auto",
                "initial_capital": 100000,
                "slippage_bps": 10,
                "commission_model": "kotak_neo_equity",
                "india_segment": "NSE_EQ_CNC",
                "commission_pct": 0.1,
                "limit": 120,
                "code": inject_strategy_params(
                    EMA_TEST_STRATEGY, {"fast_period": 8, "slow_period": 24}
                ),
            },
        )
        assert run_b.status_code == 200, run_b.text
        run_b_id = run_b.json()["run_id"]
        assert run_b_id and run_b_id != run_a_id

        hist_res = client.get(
            f"/api/backtests?project_id={project_id}&sort_by=sharpe&order=desc",
            headers=owner_headers,
        )
        assert hist_res.status_code == 200
        assert {item["id"] for item in hist_res.json()} >= {run_a_id, run_b_id}

        # Outsider cannot read owner's project backtest
        assert client.get(f"/api/backtests/{run_a_id}", headers=outsider_headers).status_code == 404

        detail_b = client.get(f"/api/backtests/{run_b_id}", headers=owner_headers)
        assert detail_b.status_code == 200
        assert detail_b.json()["tax_breakdown"]["india_segment"] == "NSE_EQ_CNC"

        for fmt, theme_q in (("html", "light"), ("html", "dark"), ("pdf", "print")):
            rep = client.get(
                f"/api/backtests/{run_b_id}/report?format={fmt}&theme={theme_q}",
                headers=owner_headers,
            )
            assert rep.status_code == 200
            assert "text/html" in rep.headers["content-type"]
            body = rep.text
            assert "<svg" in body
            assert "@media print" in body
            assert "Statutory Fee" in body
            if fmt == "pdf":
                assert "window.print()" in body

        cmp_res = client.post(
            "/api/backtests/compare",
            headers=owner_headers,
            json={"run_ids": [run_a_id, run_b_id]},
        )
        assert cmp_res.status_code == 200
        cmp_data = cmp_res.json()
        assert len(cmp_data["series"]) == 2
        assert len(cmp_data["timestamps"]) > 10
        assert abs(cmp_data["series"][0]["points"][0]["value"] - 100.0) < 5.0
        assert "sharpe_ratio" in cmp_data["winners"]

        # Start optimization sweep (4 trials: 2x2 grid)
        opt_create = client.post(
            "/api/optimizations",
            headers=owner_headers,
            json={
                "project_id": project_id,
                "symbol": "BTCUSDT",
                "timeframe": "1h",
                "provider": "auto",
                "mode": "GRID",
                "objective": "sharpe",
                "param_space": [
                    {
                        "name": "fast_period",
                        "min_val": 4,
                        "max_val": 8,
                        "step": 4,
                        "param_type": "int",
                    },
                    {
                        "name": "slow_period",
                        "min_val": 14,
                        "max_val": 22,
                        "step": 8,
                        "param_type": "int",
                    },
                ],
                "max_trials": 10,
                "max_concurrency": 2,
                "initial_capital": 100000,
                "slippage_bps": 5,
                "commission_model": "binance_spot",
                "commission_pct": 0.1,
                "limit": 90,
                "code": EMA_TEST_STRATEGY,
            },
        )
        assert opt_create.status_code == 201, opt_create.text
        job_id = opt_create.json()["id"]

        job_detail = {}
        for _ in range(40):
            res = client.get(f"/api/optimizations/{job_id}", headers=owner_headers)
            assert res.status_code == 200
            job_detail = res.json()
            if job_detail["status"] in {"COMPLETED", "CANCELLED"}:
                break
            time.sleep(0.1)

        assert job_detail["status"] == "COMPLETED"
        assert job_detail["completed_runs"] == 4
        assert len(job_detail["trials"]) == 4
        assert job_detail["best_run_id"] is not None
        assert job_detail["heatmap"]["x_param"] == "fast_period"
        assert job_detail["heatmap"]["y_param"] == "slow_period"
        assert len(job_detail["heatmap"]["cells"]) == 4
        assert any("INIT fast=" in line for t in job_detail["trials"] for line in t["logs"])

        # Cancel workflow test
        opt_cancel_create = client.post(
            "/api/optimizations",
            headers=owner_headers,
            json={
                "project_id": project_id,
                "symbol": "BTCUSDT",
                "timeframe": "1h",
                "provider": "auto",
                "mode": "RANDOM",
                "objective": "calmar",
                "param_space": [
                    {
                        "name": "fast_period",
                        "min_val": 3,
                        "max_val": 15,
                        "step": 1,
                        "param_type": "int",
                    },
                    {
                        "name": "slow_period",
                        "min_val": 16,
                        "max_val": 40,
                        "step": 1,
                        "param_type": "int",
                    },
                ],
                "max_trials": 20,
                "max_concurrency": 2,
                "seed": 7,
                "limit": 90,
                "code": EMA_TEST_STRATEGY,
            },
        )
        assert opt_cancel_create.status_code == 201
        cancel_job_id = opt_cancel_create.json()["id"]
        cancel_res = client.post(
            f"/api/optimizations/{cancel_job_id}/cancel",
            headers=owner_headers,
        )
        assert cancel_res.status_code == 200
        assert cancel_res.json()["status"] == "CANCELLED"
