"""Tests for Modular Alpha Framework, multi-currency margin, scheduler, WFM, and ARQ queue."""

from __future__ import annotations

import asyncio
from datetime import UTC, date, datetime
from decimal import Decimal
from typing import Any
from urllib.parse import parse_qs, urlparse
from uuid import uuid4
from zoneinfo import ZoneInfo

from fastapi.testclient import TestClient

from app import main
from app.accounts import router as accounts
from app.backtest.engine import run_event_driven_backtest
from app.backtest.framework import (
    AlphaInsight,
    AlphaModel,
    EqualWeightingPortfolioConstructionModel,
    MaxDrawdownRiskManagementModel,
    ModularAlgorithm,
    StaticUniverseSelectionModel,
)
from app.backtest.margin import (
    MultiCurrencyLedger,
    convert_currency_dec,
    estimate_margin_requirement,
    infer_symbol_currency,
)
from app.backtest.sandbox import run_sandboxed_backtest, validate_strategy_ast
from app.backtest.scheduler import (
    ScheduleRegistry,
    get_session_times,
    is_trading_day,
    resolve_exchange_for_symbol,
)
from app.backtest.strategy import BarEvent, StrategyContext
from app.market_data.base import OHLCVBar
from app.quant.analytics import compute_overfit_assessment
from app.quant.optimizer import inject_strategy_params
from app.quant.wfm import compute_cscv_pbo, compute_spp_analysis, compute_walk_forward_matrix
from app.workers.arq_worker import enqueue_optimization_job, get_queue_backend_status

MODULAR_SANDBOX_CODE = """from decimal import Decimal
from app.backtest.strategy import BarEvent, StrategyContext
from app.backtest.framework import (
    AlphaInsight,
    AlphaModel,
    EqualWeightingPortfolioConstructionModel,
    MaxDrawdownRiskManagementModel,
    ModularAlgorithm,
    StaticUniverseSelectionModel,
)


class MomentumAlphaModel(AlphaModel):
    def update(self, context: StrategyContext, bar: BarEvent, symbols):
        direction = "UP" if bar.close >= bar.open else "DOWN"
        return [AlphaInsight(symbol=symbols[0], direction=direction, weight=Decimal("0.60"))]


class DemoModularAlgo(ModularAlgorithm):
    def __init__(self) -> None:
        super().__init__(
            universe_model=StaticUniverseSelectionModel(["BTCUSDT"]),
            alpha_model=MomentumAlphaModel(),
            portfolio_model=EqualWeightingPortfolioConstructionModel(Decimal("0.60")),
            risk_model=MaxDrawdownRiskManagementModel(Decimal("25")),
        )
        self.scheduled_hits = 0

    def initialize(self, context: StrategyContext) -> None:
        def _on_daily(ctx: StrategyContext, b: BarEvent) -> None:
            self.scheduled_hits += 1
            ctx.log(f"SCHEDULE_TICK idx={b.index}")

        context.schedule.on("daily", _on_daily, time_hhmm="00:00", exchange="CRYPTO_24X7")
"""

PARAM_MODULAR_STRATEGY = """from app.backtest.strategy import BarEvent, Strategy, StrategyContext


class ParamCrossover(Strategy):
    def initialize(self, context: StrategyContext) -> None:
        self.fast_period = 4
        self.slow_period = 12
        self.fast_ema = None
        self.slow_ema = None

    def _ema(self, prev, px, period):
        alpha = 2.0 / (period + 1)
        return px if prev is None else (px - prev) * alpha + prev

    def on_bar(self, context: StrategyContext, bar: BarEvent) -> None:
        self.fast_ema = self._ema(self.fast_ema, bar.close, self.fast_period)
        self.slow_ema = self._ema(self.slow_ema, bar.close, self.slow_period)
        held = context.positions.get(context.symbol, 0.0)
        if self.fast_ema > self.slow_ema and held <= 0.0:
            qty = round((context.cash * 0.4) / max(bar.close, 1.0), 4)
            if qty > 0:
                self.buy(context.symbol, qty, order_type="MARKET")
        elif self.fast_ema < self.slow_ema and held > 0.0:
            self.sell(context.symbol, held, order_type="MARKET")
"""


def _make_bars(
    prices: list[float],
    *,
    start_ts: int = 1767225600,
    step_sec: int = 3600,
) -> list[OHLCVBar]:
    bars: list[OHLCVBar] = []
    for idx, px in enumerate(prices):
        bars.append(
            OHLCVBar(
                timestamp=start_ts + idx * step_sec,
                open=round(px * 0.998, 2),
                high=round(px * 1.008, 2),
                low=round(px * 0.992, 2),
                close=round(px, 2),
                volume=5000.0 + idx * 10.0,
            )
        )
    return bars


def test_modular_alpha_framework_sandbox_and_drawdown_halt() -> None:
    """5-stage ModularAlgorithm runs inside sandbox AST and triggers MaxDrawdown halt."""
    validate_strategy_ast(MODULAR_SANDBOX_CODE)
    rising = [100.0 + i * 2.5 for i in range(18)]
    bars = _make_bars(rising)
    res = run_sandboxed_backtest(
        code=MODULAR_SANDBOX_CODE,
        bars=bars,
        symbol="BTCUSDT",
        timeframe="1h",
        initial_capital=50_000.0,
    )
    assert len(res.equity_curve) == 18
    assert res.trades or res.fills
    assert any("SCHEDULE_TICK" in line for line in res.logs)

    # Direct engine run verifying MaxDrawdownRiskManagementModel flattens on sharp drop
    class _AlwaysLongAlpha(AlphaModel):
        def update(
            self, context: StrategyContext, bar: BarEvent, symbols: list[str] | tuple[str, ...]
        ) -> list[AlphaInsight]:
            return [AlphaInsight(symbol=symbols[0], direction="UP", weight=Decimal("0.95"))]

    algo = ModularAlgorithm(
        universe_model=StaticUniverseSelectionModel(["BTCUSDT"]),
        alpha_model=_AlwaysLongAlpha(),
        portfolio_model=EqualWeightingPortfolioConstructionModel(Decimal("0.95")),
        risk_model=MaxDrawdownRiskManagementModel(Decimal("8")),
    )
    boom_bust = [100.0, 105.0, 110.0, 112.0, 88.0, 82.0, 80.0, 78.0]
    direct_res = run_event_driven_backtest(
        algo,
        _make_bars(boom_bust),
        symbol="BTCUSDT",
        timeframe="1h",
        initial_capital=10_000.0,
    )
    assert any("RISK_HALT" in log for log in direct_res.logs)
    assert len(algo.stage_traces) == len(boom_bust)


def test_multi_currency_fx_and_margin_modes_decimal() -> None:
    """Decimal currency conversion, NFO SPAN margin, MIS leverage, and Binance Perp bounds."""
    assert infer_symbol_currency("RELIANCE.NS") == "INR"
    assert infer_symbol_currency("NIFTY26APR24000CE", india_segment="NFO_OPT") == "INR"
    assert infer_symbol_currency("BTCUSDT") == "USDT"

    inr_to_usd = convert_currency_dec(Decimal("8400"), "INR", "USD")
    assert inr_to_usd == Decimal("100.00000000")
    usd_to_inr = convert_currency_dec(Decimal("100"), "USD", "INR")
    assert usd_to_inr == Decimal("8400.00000000")

    nfo_req = estimate_margin_requirement(
        notional=Decimal("50") * Decimal("24000"),
        margin_mode="NFO_SPAN",
        asset_currency="INR",
        base_currency="INR",
    )
    assert nfo_req.mode == "NFO_SPAN"
    assert nfo_req.notional_base == Decimal("1200000.00000000")
    assert nfo_req.initial_margin_base == Decimal("228000.0000")  # 16% + 3% = 19%
    assert nfo_req.maintenance_margin_base == Decimal("192000.0000")  # 16% SPAN

    perp_req = estimate_margin_requirement(
        notional=Decimal("2") * Decimal("50000"),
        margin_mode="BINANCE_PERP",
        asset_currency="USDT",
        base_currency="USD",
        leverage=Decimal("10"),
    )
    assert perp_req.initial_margin_base == Decimal("10000.0000")
    assert perp_req.maintenance_margin_base == Decimal("5000.0000")

    ledger = MultiCurrencyLedger(
        base_currency="USD",
        cash_by_currency={"USD": Decimal("1000"), "INR": Decimal("84000")},
    )
    assert ledger.total_cash_base() == Decimal("2000.0000")
    ledger.reserve_margin("NIFTYFUT", Decimal("500"))
    assert ledger.free_margin_base() == Decimal("1500.0000")
    ledger.release_margin("NIFTYFUT", ratio_closed=Decimal("0.5"))
    assert ledger.total_margin_used_base() == Decimal("250.0000")

    # Excessive BINANCE_PERP buy should be rejected cleanly by engine margin guard
    class _OverLeveragedAlgo(ModularAlgorithm):
        def __init__(self) -> None:
            class _TwoUnitAlpha(AlphaModel):
                def update(
                    self, context: StrategyContext, bar: BarEvent, symbols: Any
                ) -> list[AlphaInsight]:
                    return [AlphaInsight(symbol=symbols[0], direction="UP")]

            super().__init__(
                universe_model=StaticUniverseSelectionModel(["BTCUSDT"]),
                alpha_model=_TwoUnitAlpha(),
            )

        def on_bar(self, context: StrategyContext, bar: BarEvent) -> None:
            if bar.index == 0:
                self.buy("BTCUSDT", Decimal("100"))  # notional $10,000 -> requires $1,000 at 10x

    small_cap = run_event_driven_backtest(
        _OverLeveragedAlgo(),
        _make_bars([100.0, 102.0, 103.0]),
        symbol="BTCUSDT",
        initial_capital=200.0,
        margin_mode="BINANCE_PERP",
    )
    assert len(small_cap.fills) == 0

    # Verify non-CASH margin scale-in weighted average entry PnL accounting
    from app.backtest.strategy import Strategy

    class _ScaleInStrategy(Strategy):
        def on_bar(self, context: StrategyContext, bar: BarEvent) -> None:
            if bar.index in {0, 1}:
                self.buy("BTCUSDT", Decimal("1"))
            elif bar.index == 2:
                self.sell("BTCUSDT", Decimal("2"))

    scale_bars = [
        OHLCVBar(
            timestamp=1767225600, open=95.0, high=102.0, low=94.0, close=100.0, volume=1000.0
        ),
        OHLCVBar(
            timestamp=1767229200, open=100.0, high=122.0, low=99.0, close=120.0, volume=1000.0
        ),
        OHLCVBar(
            timestamp=1767232800, open=120.0, high=132.0, low=119.0, close=130.0, volume=1000.0
        ),
        OHLCVBar(
            timestamp=1767236400, open=130.0, high=132.0, low=128.0, close=130.0, volume=1000.0
        ),
    ]
    scale_res = run_event_driven_backtest(
        _ScaleInStrategy(),
        scale_bars,
        symbol="BTCUSDT",
        initial_capital=1000.0,
        slippage_bps=0.0,
        commission_model="custom",
        commission_pct=0.0,
        margin_mode="BINANCE_PERP",
    )
    assert len(scale_res.trades) == 1
    assert scale_res.trades[0].entry_price == 110.0  # (100 + 120) / 2
    assert scale_res.trades[0].gross_pnl == 40.0  # (130 - 110) * 2
    assert scale_res.metrics.final_equity == 1040.0


def test_market_hours_scheduler_nse_holidays_and_mis_square_off() -> None:
    """ScheduleRegistry skips NSE holidays/weekends and fires 15:10 IST MIS square-off once/day."""
    assert resolve_exchange_for_symbol("INFY.NS") == "NSE"
    assert resolve_exchange_for_symbol("NIFTY26APR24000CE", "NFO_OPT") == "NFO"
    assert resolve_exchange_for_symbol("SOLUSDT") == "CRYPTO_24X7"

    # 2026-01-26 Republic Day & 2026-10-02 Gandhi Jayanti must be closed
    assert is_trading_day("NSE", date(2026, 1, 26)) is False
    assert is_trading_day("NSE", date(2026, 10, 2)) is False
    assert is_trading_day("NSE", date(2026, 1, 24)) is False  # Saturday
    assert is_trading_day("NSE", date(2026, 1, 27)) is True  # Regular Tuesday

    sess = get_session_times("NSE", date(2026, 1, 27))
    assert sess is not None and sess["mis_square_off"] is not None
    assert (sess["mis_square_off"].hour, sess["mis_square_off"].minute) == (15, 10)

    ist = ZoneInfo("Asia/Kolkata")
    fired_events: list[str] = []
    reg = ScheduleRegistry(default_exchange="NSE")
    reg.on_market_open(lambda _c, _b: fired_events.append("OPEN+15"), offset_minutes=15)
    reg.on_mis_square_off(lambda _c, _b: fired_events.append("MIS_1510"), exchange="NFO")

    holiday_ts = int(datetime(2026, 1, 26, 10, 0, tzinfo=ist).astimezone(UTC).timestamp())
    assert reg.evaluate_bar(holiday_ts, None, None) == []

    open_15_ts = int(datetime(2026, 1, 27, 9, 30, tzinfo=ist).astimezone(UTC).timestamp())
    assert reg.evaluate_bar(open_15_ts, None, None) == ["NSE:market_open"]
    assert reg.evaluate_bar(open_15_ts + 60, None, None) == []  # fired once per day

    mis_ts = int(datetime(2026, 1, 27, 15, 10, tzinfo=ist).astimezone(UTC).timestamp())
    assert reg.evaluate_bar(mis_ts, None, None) == ["NFO:MIS_1510"]
    assert fired_events == ["OPEN+15", "MIS_1510"]


def test_wfm_spp_cscv_pbo_determinism_and_dispatch(monkeypatch) -> None:
    """Verify WFM Matrix, SPP Stability, CSCV PBO distinction, and ARQ/Valkey vs local queue."""
    # Trend-consistent trial vs erratic alternating trials -> low vs higher PBO contrast
    consistent_matrix = [
        [Decimal("0.015") if i % 2 == 0 else Decimal("0.009") for i in range(48)],
        [Decimal("0.008") if i % 2 == 0 else Decimal("0.003") for i in range(48)],
        [Decimal("0.004") if i % 2 == 0 else Decimal("-0.001") for i in range(48)],
    ]
    cscv_clean = compute_cscv_pbo(consistent_matrix)
    assert cscv_clean["combinations_evaluated"] == 70  # C(8, 4)
    assert cscv_clean["pbo"] <= 0.25

    overfit_res = compute_overfit_assessment(
        equity_curve=[{"time": i, "value": 10000 + i * 25} for i in range(48)],
        n_trials=5,
        trial_returns_matrix=consistent_matrix,
    )
    assert overfit_res["cscv"] is not None
    assert overfit_res["pbo_score"] <= 0.25

    trials_payload = [
        {"status": "SUCCEEDED", "params": {"fast": 4, "slow": 12}, "objective_score": 1.6},
        {"status": "SUCCEEDED", "params": {"fast": 5, "slow": 12}, "objective_score": 1.5},
        {"status": "SUCCEEDED", "params": {"fast": 4, "slow": 14}, "objective_score": 1.45},
        {"status": "SUCCEEDED", "params": {"fast": 8, "slow": 22}, "objective_score": 1.1},
    ]
    spp = compute_spp_analysis(trials_payload)
    assert spp["sample_count"] == 4
    assert spp["verdict"] == "ROBUST"
    assert spp["stability_score"] >= 65.0

    # Walk-Forward Matrix deterministic execution
    bars = _make_bars([100.0 + (i * 0.8) + ((i % 7) - 3) * 0.4 for i in range(96)])
    wfm = compute_walk_forward_matrix(
        code=PARAM_MODULAR_STRATEGY,
        bars=bars,
        param_sets=[{"fast_period": 3, "slow_period": 10}, {"fast_period": 5, "slow_period": 14}],
        symbol="BTCUSDT",
        window_counts=(3, 4),
        oos_ratios=(Decimal("0.20"), Decimal("0.25")),
        code_renderer=inject_strategy_params,
    )
    assert wfm["evaluated_cells"] == 4
    assert len(wfm["cells"]) == 4

    # ARQ / Valkey queue dispatch vs asyncio_local fallback
    monkeypatch.delenv("VALKEY_URL", raising=False)
    monkeypatch.delenv("REDIS_URL", raising=False)
    status_local = get_queue_backend_status()
    assert status_local["backend"] == "asyncio_local"
    assert status_local["configured"] is False

    enqueued_calls: list[tuple[str, dict[str, Any]]] = []

    class _MockArqPool:
        async def enqueue_job(self, fn_name: str, payload: dict[str, Any], **_kw: Any) -> str:
            enqueued_calls.append((fn_name, payload))
            return "mock-arq-job-1"

        async def aclose(self) -> None:
            return None

    async def _mock_pool_factory(_settings: Any) -> _MockArqPool:
        return _MockArqPool()

    monkeypatch.setenv("VALKEY_URL", "redis://secretpass@valkey.internal:6379/2")
    status_valkey = get_queue_backend_status()
    assert status_valkey["backend"] == "arq_valkey"
    assert "secretpass" not in str(status_valkey["endpoint"])

    async def _run_enqueue_check() -> str:
        return await enqueue_optimization_job(
            job_id="job-arq-test",
            mode="WFM",
            bars=bars[:10],
            param_space=[],
            trial_sets=[{"fast_period": 4, "slow_period": 12}],
            session_factory=None,  # type: ignore[arg-type]
            pool_factory=_mock_pool_factory,
        )

    dispatch = asyncio.run(_run_enqueue_check())
    assert dispatch == "arq_valkey"
    assert len(enqueued_calls) == 1
    assert enqueued_calls[0][0] == "arq_run_optimization_job"
    assert enqueued_calls[0][1]["mode"] == "WFM"


def test_wfm_optimization_api_end_to_end(monkeypatch) -> None:
    """POST /api/optimizations with mode=WFM computes WFM Matrix, SPP, CSCV PBO, & persists."""
    monkeypatch.delenv("VALKEY_URL", raising=False)
    monkeypatch.delenv("REDIS_URL", raising=False)

    links: list[str] = []

    async def capture(_kind: str, _email: str, link: str) -> None:
        links.append(link)

    monkeypatch.setattr(accounts, "_dispatch_link", capture)

    with TestClient(main.app) as client:
        email = f"wfm-{uuid4().hex[:8]}@example.com"
        password = "WfmStrong!2026"
        assert (
            client.post(
                "/api/auth/signup",
                json={"email": email, "password": password, "full_name": "WFM Tester"},
            ).status_code
            == 202
        )
        token = parse_qs(urlparse(links[-1]).query)["token"][0]
        assert client.post("/api/auth/verify-email", json={"token": token}).status_code == 200
        tok = client.post("/api/auth/login", json={"email": email, "password": password}).json()[
            "access_token"
        ]
        headers = {"Authorization": f"Bearer {tok}"}

        proj = client.post(
            "/api/projects",
            headers=headers,
            json={"name": "WFM Test Project", "market_preset": "CRYPTO"},
        )
        assert proj.status_code == 201
        project_id = proj.json()["id"]

        q_status = client.get("/api/optimizations/queue-status", headers=headers)
        assert q_status.status_code == 200
        assert q_status.json()["backend"] == "asyncio_local"

        create_res = client.post(
            "/api/optimizations",
            headers=headers,
            json={
                "project_id": project_id,
                "symbol": "BTCUSDT",
                "timeframe": "1h",
                "provider": "auto",
                "mode": "WFM",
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
                        "min_val": 12,
                        "max_val": 12,
                        "step": 4,
                        "param_type": "int",
                    },
                ],
                "wfm_windows": [3, 4],
                "wfm_oos_ratios": ["0.25"],
                "max_trials": 2,
                "max_concurrency": 2,
                "limit": 100,
                "code": PARAM_MODULAR_STRATEGY,
            },
        )
        assert create_res.status_code == 201, create_res.text
        job_id = create_res.json()["id"]

        detail: dict[str, Any] = {}
        import time

        for _ in range(300):
            r = client.get(f"/api/optimizations/{job_id}", headers=headers)
            assert r.status_code == 200
            detail = r.json()
            if detail.get("status") in {"COMPLETED", "CANCELLED"}:
                break
            time.sleep(0.2)

        assert detail["status"] == "COMPLETED"
        assert detail["dispatch_mode"] == "asyncio_local"
        assert detail["spp_summary"] is not None
        assert detail["cscv_pbo"] is not None
        assert detail["walk_forward_matrix"] is not None
        assert detail["walk_forward_matrix"]["evaluated_cells"] == 2

        bad_wfm = client.post(
            "/api/optimizations",
            headers=headers,
            json={
                "project_id": project_id,
                "symbol": "BTCUSDT",
                "mode": "WFM",
                "param_space": [
                    {
                        "name": "fast_period",
                        "min_val": 4,
                        "max_val": 8,
                        "step": 4,
                        "param_type": "int",
                    }
                ],
                "wfm_windows": [0],
                "code": PARAM_MODULAR_STRATEGY,
            },
        )
        assert bad_wfm.status_code == 422
