from __future__ import annotations

import ast
import time
from decimal import Decimal
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlparse
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from app import main
from app.accounts import router as accounts
from app.market_data.base import OHLCVBar
from app.market_data.hub import ProviderStatus
from app.quant.analytics import (
    build_run_analytics,
    compute_benchmark_overlay,
    compute_overfit_assessment,
    compute_rolling_sharpe,
)
from app.security import SlidingWindowRateLimiter

STRATEGY_SRC = """from decimal import Decimal
from app.backtest.strategy import BarEvent, Strategy, StrategyContext


class P3Momentum(Strategy):
    def initialize(self, context: StrategyContext) -> None:
        self.fast_period = 4
        self.slow_period = 12
        self.fast_ema = None
        self.slow_ema = None
        context.log(f"P3 INIT {self.fast_period}/{self.slow_period}")

    def _ema(self, prev, price, period):
        alpha = 2.0 / (period + 1)
        return price if prev is None else (price - prev) * alpha + prev

    def on_bar(self, context: StrategyContext, bar: BarEvent) -> None:
        self.fast_ema = self._ema(self.fast_ema, bar.close, self.fast_period)
        self.slow_ema = self._ema(self.slow_ema, bar.close, self.slow_period)
        qty_held = context.positions.get(context.symbol, 0.0)
        if self.fast_ema > self.slow_ema and qty_held <= 0.0:
            qty = round((context.cash * 0.4) / max(bar.close, 1e-6), 4)
            if qty > 0:
                self.buy(context.symbol, qty, order_type="MARKET")
        elif self.fast_ema < self.slow_ema and qty_held > 0.0:
            self.sell(context.symbol, qty_held, order_type="MARKET")
"""


def _make_account_factory(monkeypatch: pytest.MonkeyPatch):
    links: list[str] = []

    async def capture(_kind: str, _email: str, link: str) -> None:
        links.append(link)

    monkeypatch.setattr(accounts, "_dispatch_link", capture)
    monkeypatch.setattr(
        accounts,
        "auth_rate_limiter",
        SlidingWindowRateLimiter(max_requests=100, window_seconds=900),
    )

    def create_account(client: TestClient, label: str) -> dict[str, str]:
        email = f"{label}-{uuid4().hex[:10]}@example.com"
        password = "Phase3Strong!2026"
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

    return create_account


def test_p3_quant_modules_avoid_float_and_compute_analytics() -> None:
    quant_dir = Path(__file__).resolve().parents[1] / "app" / "quant"
    for filename in ("analytics.py", "reports.py", "optimizer.py"):
        tree = ast.parse((quant_dir / filename).read_text(encoding="utf-8"))
        float_calls = [
            n
            for n in ast.walk(tree)
            if isinstance(n, ast.Call) and isinstance(n.func, ast.Name) and n.func.id == "float"
        ]
        assert float_calls == [], f"Unexpected float() calls in {filename}"

    base_ts = 1_700_000_000
    curve = [
        {"timestamp": base_ts + i * 86_400, "value": round(10000.0 * (1.004**i), 2)}
        for i in range(65)
    ]
    rolling = compute_rolling_sharpe(curve, periods_per_year=Decimal("252"))
    assert len(rolling) == 64
    assert rolling[-1]["sharpe_30d"] is not None
    assert rolling[-1]["sharpe_60d"] is not None

    overlay = compute_benchmark_overlay(
        equity_curve=curve,
        benchmark_label="NIFTY50",
        timeframe="1d",
        periods_per_year=Decimal("252"),
    )
    assert overlay["benchmark_symbol"] == "NIFTY50"
    assert len(overlay["series"]) == len(curve)
    assert "alpha_pct" in overlay and "beta" in overlay and "information_ratio" in overlay

    overfit_1 = compute_overfit_assessment(equity_curve=curve, n_trials=1)
    overfit_50 = compute_overfit_assessment(equity_curve=curve, n_trials=50)
    assert overfit_1["dsr_score"] >= overfit_50["dsr_score"]
    assert overfit_50["expected_max_sharpe_sr0"] > overfit_1["expected_max_sharpe_sr0"]
    assert overfit_1["risk_label"] in {"LOW OVERFIT RISK", "MODERATE", "HIGH OVERFIT RISK"}

    full = build_run_analytics(
        equity_curve=curve,
        benchmark_symbol="SPY",
        timeframe="1d",
        n_trials=3,
    )
    assert full["benchmark_symbol"] == "SPY"
    assert len(full["monthly_matrix"]["rows"]) >= 1


def test_p3_backtest_crud_csv_reports_sharing_and_compare(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    async def mock_candles(*_args: Any, **kwargs: Any):
        limit = int(kwargs.get("limit", 120))
        bars = [
            OHLCVBar(
                timestamp=1_700_000_000 + i * 3600,
                open=100.0 + i * 0.35 + ((i % 7) - 3) * 0.4,
                high=101.2 + i * 0.35 + ((i % 7) - 3) * 0.4,
                low=99.0 + i * 0.35 + ((i % 7) - 3) * 0.4,
                close=100.4 + i * 0.35 + ((i % 7) - 3) * 0.4,
                volume=1500.0,
            )
            for i in range(limit)
        ]
        return (
            "binance",
            bars,
            ProviderStatus(provider="binance", label="Mock Binance", configured=True),
            False,
        )

    monkeypatch.setattr(main.market_registry, "get_candles", mock_candles)
    create_account = _make_account_factory(monkeypatch)

    with TestClient(main.app) as client:
        owner_headers = create_account(client, "p3owner")
        outsider_headers = create_account(client, "p3outsider")

        proj = client.post(
            "/api/projects",
            headers=owner_headers,
            json={"name": "P3 Alpha Lab", "market_preset": "INDIA_NSE_NFO"},
        )
        assert proj.status_code == 201
        project_id = proj.json()["id"]

        run1 = client.post(
            "/api/v1/backtest/run",
            headers=owner_headers,
            json={
                "project_id": project_id,
                "name": "Baseline NSE EMA",
                "benchmark_symbol": "NIFTY50",
                "symbol": "RELIANCE.NS",
                "timeframe": "1h",
                "commission_model": "kotak_neo_equity",
                "india_segment": "NSE_EQ_CNC",
                "limit": 90,
                "trials": 2,
                "code": STRATEGY_SRC,
            },
        )
        assert run1.status_code == 200, run1.text
        run1_id = run1.json()["run_id"]
        assert run1.json()["analytics"]["benchmark_symbol"] == "NIFTY50"

        run2 = client.post(
            "/api/v1/backtest/run",
            headers=owner_headers,
            json={
                "project_id": project_id,
                "name": "Faster Crypto EMA",
                "benchmark_symbol": "BTCUSDT",
                "symbol": "BTCUSDT",
                "timeframe": "1h",
                "commission_model": "binance_spot",
                "limit": 90,
                "code": STRATEGY_SRC,
            },
        )
        assert run2.status_code == 200, run2.text
        run2_id = run2.json()["run_id"]

        # GET /api/projects/{id}/backtests
        proj_hist = client.get(f"/api/projects/{project_id}/backtests", headers=owner_headers)
        assert proj_hist.status_code == 200
        assert {item["id"] for item in proj_hist.json()} >= {run1_id, run2_id}

        # PATCH rename + notes + benchmark
        patched = client.patch(
            f"/api/backtests/{run1_id}",
            headers=owner_headers,
            json={
                "name": "Renamed NSE Breakout",
                "notes": "# Walk-forward verified\nLower slippage in morning session.",
                "benchmark_symbol": "BANKNIFTY",
            },
        )
        assert patched.status_code == 200
        assert patched.json()["name"] == "Renamed NSE Breakout"
        assert patched.json()["benchmark_overlay"]["benchmark_symbol"] == "BANKNIFTY"

        # Filtered Trades CSV download
        csv_res = client.get(
            f"/api/backtests/{run1_id}/trades/export?format=csv&outcome=all",
            headers=owner_headers,
        )
        assert csv_res.status_code == 200
        assert "text/csv" in csv_res.headers["content-type"]
        assert "trade_id,symbol,side,qty" in csv_res.text

        # HTML & PDF Print Report
        rep = client.get(
            f"/api/backtests/{run1_id}/report?format=pdf&theme=print",
            headers=owner_headers,
        )
        assert rep.status_code == 200
        assert "Base-100 Equity vs Benchmark (BANKNIFTY)" in rep.text
        assert "Overfitting Diagnostics (DSR" in rep.text
        assert "Renamed NSE Breakout" in rep.text or "Walk-forward verified" in rep.text

        # Compare with Drawdown Overlay
        cmp_res = client.post(
            "/api/backtests/compare",
            headers=owner_headers,
            json={"run_ids": [run1_id, run2_id]},
        )
        assert cmp_res.status_code == 200
        cmp_data = cmp_res.json()
        assert len(cmp_data["series"]) == 2
        assert len(cmp_data["drawdowns"]) == 2

        # Share Token Public Endpoint & Secret Check + Revocation
        share_res = client.post(
            f"/api/backtests/{run1_id}/share",
            headers=owner_headers,
            json={"enabled": True},
        )
        assert share_res.status_code == 200
        share_token = share_res.json()["share_token"]
        assert share_token

        pub_res = client.get(f"/api/share/backtest/{share_token}")
        assert pub_res.status_code == 200
        pub_json = pub_res.json()
        assert pub_json["name"] == "Renamed NSE Breakout"
        assert "user_id" not in pub_json
        assert "project_id" not in pub_json

        assert (
            client.post(
                f"/api/backtests/{run1_id}/share",
                headers=owner_headers,
                json={"enabled": False},
            ).status_code
            == 200
        )
        assert client.get(f"/api/share/backtest/{share_token}").status_code == 404

        # Outsider cannot delete; Owner can delete
        del_out = client.delete(f"/api/backtests/{run1_id}", headers=outsider_headers)
        assert del_out.status_code == 404
        assert client.delete(f"/api/backtests/{run1_id}", headers=owner_headers).status_code == 200
        assert client.get(f"/api/backtests/{run1_id}", headers=owner_headers).status_code == 404


def test_p3_grid_and_genetic_deap_optimizer_and_research_publish(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    async def mock_candles(*_args: Any, **kwargs: Any):
        limit = int(kwargs.get("limit", 120))
        bars = [
            OHLCVBar(
                timestamp=1_700_000_000 + i * 3600,
                open=100.0 + i * 0.3,
                high=101.0 + i * 0.3,
                low=99.2 + i * 0.3,
                close=100.3 + i * 0.3,
                volume=1000.0,
            )
            for i in range(limit)
        ]
        return (
            "binance",
            bars,
            ProviderStatus(provider="binance", label="Mock Binance", configured=True),
            False,
        )

    monkeypatch.setattr(main.market_registry, "get_candles", mock_candles)
    create_account = _make_account_factory(monkeypatch)

    with TestClient(main.app) as client:
        owner_headers = create_account(client, "p3ga")
        proj = client.post(
            "/api/projects",
            headers=owner_headers,
            json={"name": "P3 GA & Research", "market_preset": "CRYPTO"},
        )
        assert proj.status_code == 201
        project_id = proj.json()["id"]

        # 1. Run DEAP Genetic Optimizer optimizing DSR
        ga_res = client.post(
            "/api/optimizations",
            headers=owner_headers,
            json={
                "project_id": project_id,
                "symbol": "BTCUSDT",
                "timeframe": "1h",
                "mode": "GENETIC",
                "objective": "deflated_sharpe",
                "population_size": 4,
                "generations": 2,
                "crossover_rate": 0.7,
                "mutation_rate": 0.3,
                "elitism": 1,
                "max_trials": 8,
                "limit": 80,
                "param_space": [
                    {
                        "name": "fast_period",
                        "min_val": 3,
                        "max_val": 7,
                        "step": 2,
                        "param_type": "int",
                    },
                    {
                        "name": "slow_period",
                        "min_val": 10,
                        "max_val": 18,
                        "step": 4,
                        "param_type": "int",
                    },
                ],
                "code": STRATEGY_SRC,
            },
        )
        assert ga_res.status_code == 201, ga_res.text
        job_id = ga_res.json()["id"]

        detail = None
        for _ in range(40):
            poll = client.get(f"/api/optimizations/{job_id}", headers=owner_headers)
            assert poll.status_code == 200
            detail = poll.json()
            if detail["status"] in {"COMPLETED", "CANCELLED"}:
                break
            time.sleep(0.2)

        assert detail is not None
        assert detail["status"] == "COMPLETED"
        assert detail["mode"] == "GENETIC"
        assert len(detail["convergence"]) == 2
        assert detail["completed_runs"] >= 2
        assert detail["best_run_id"] is not None

        # 2. Sandboxed Research Notebook ql_data + AST Escape Block + .ipynb + Publish
        nb_res = client.post(
            "/api/notebooks",
            headers=owner_headers,
            json={"project_id": project_id, "title": "P3 Factor Study"},
        )
        assert nb_res.status_code == 201
        nb_id = nb_res.json()["id"]

        # Security rejection check
        evil_res = client.post(
            f"/api/notebooks/{nb_id}/execute-cell",
            headers=owner_headers,
            json={"cell_id": "c-evil", "code": "import os\nos.listdir('.')"},
        )
        assert evil_res.status_code == 400

        # Safe ql_data.history + symbols + fundamentals execution
        safe_res = client.post(
            f"/api/notebooks/{nb_id}/execute-cell",
            headers=owner_headers,
            json={
                "cell_id": "c-ql",
                "code": (
                    'syms = ql_data.symbols()\n'
                    'meta = ql_data.fundamentals("RELIANCE.NS")\n'
                    'df = ql_data.history("BTCUSDT", timeframe="1h", bars=30, source="synthetic")\n'
                    'print("SYMS:", len(syms), "EXCHANGE:", meta["exchange"])\n'
                    'ql_chart.line(df, title="BTC Close", y_cols=["close"])\n'
                    'df.tail(5)'
                ),
            },
        )
        assert safe_res.status_code == 200, safe_res.text
        safe_body = safe_res.json()
        assert "EXCHANGE: NSE" in safe_body["stdout"]
        assert any(o["output_type"] in {"chart", "chart_json"} for o in safe_body["outputs"])
        assert any(o["output_type"] == "dataframe" for o in safe_body["outputs"])

        # .ipynb v4 export
        ipynb_res = client.get(f"/api/notebooks/{nb_id}/export-ipynb", headers=owner_headers)
        assert ipynb_res.status_code == 200
        assert ipynb_res.json()["nbformat"] == 4

        # 1-click Publish as Research Post (verifies XSS sanitization)
        pub_post = client.post(
            f"/api/notebooks/{nb_id}/publish",
            headers=owner_headers,
            json={
                "title": "Momentum Factor Notes <script>alert(1)</script>",
                "summary": "Statistical verification across 30 bars.",
                "tags": ["Momentum", "Factor"],
            },
        )
        assert pub_post.status_code == 201, pub_post.text
        post_json = pub_post.json()
        assert "<script>" not in post_json["title"]
        assert post_json["linked_notebook_id"] == nb_id
        assert post_json["charts_included"] == ["BTC Close"]

        feed = client.get("/api/community/research")
        assert feed.status_code == 200
        assert any(p["id"] == post_json["id"] for p in feed.json())
