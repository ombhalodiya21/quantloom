from __future__ import annotations

from decimal import Decimal
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.backtest.engine import calculate_commission_dec, run_event_driven_backtest
from app.backtest.sandbox import (
    StrategyValidationError,
    _build_execution_command,
    run_sandboxed_backtest,
    validate_strategy_ast,
)
from app.backtest.strategy import BarEvent, Strategy, StrategyContext
from app.config import settings
from app.main import app
from app.market_data.base import OHLCVBar
from app.quant.india_charges import calculate_india_charges


@pytest.mark.parametrize(
    "payload",
    [
        "class S(Strategy):\n def on_bar(self, c, b): return ().__class__.__base__.__subclasses__()",
        "class S(Strategy):\n def on_bar(self, c, b): return c.__class__.__mro__",
        "class S(Strategy):\n def on_bar(self, c, b): return S.on_bar.__globals__",
        "class S(Strategy):\n def on_bar(self, c, b): return __builtins__",
        "class S(Strategy):\n def on_bar(self, c, b): return __import__('os')",
        "class S(Strategy):\n def on_bar(self, c, b): return getattr(c, 'cash')",
        "class S(Strategy):\n def on_bar(self, c, b): setattr(c, 'cash', 9e9)",
        "class S(Strategy):\n def on_bar(self, c, b): delattr(c, 'cash')",
        "class S(Strategy):\n def on_bar(self, c, b): return eval('1+1')",
        "class S(Strategy):\n def on_bar(self, c, b): exec('x=1')",
        "class S(Strategy):\n def on_bar(self, c, b): return compile('x=1','','exec')",
        "class S(Strategy):\n def on_bar(self, c, b): return open('/etc/passwd')",
    ],
)
def test_ast_blocks_reflection_and_escape_primitives(payload: str) -> None:
    with pytest.raises(StrategyValidationError):
        validate_strategy_ast(payload)


def test_sandbox_mode_health_and_container_flags(monkeypatch: pytest.MonkeyPatch) -> None:
    client = TestClient(app)
    res = client.get("/health")
    assert res.status_code == 200
    assert res.json()["sandbox_mode"] in {"CONTAINER", "DEV_SUBPROCESS_MODE"}

    monkeypatch.setattr(settings, "sandbox_mode", "CONTAINER")
    cmd = _build_execution_command(Path("."))
    joined = " ".join(cmd)
    assert "docker run" in joined
    assert "10001:10001" in joined
    assert "--network none" in joined
    assert "--read-only" in joined
    assert "no-new-privileges:true" in joined


def test_worst_case_vs_ohlc_heuristic_intrabar_sl_tp() -> None:
    class BracketEntry(Strategy):
        def on_bar(self, context: StrategyContext, bar: BarEvent) -> None:
            if bar.index == 0:
                self.buy(context.symbol, 1.0, stop_loss=95.0, take_profit=110.0)

    bars = [
        OHLCVBar(
            timestamp=1_700_000_000, open=100.0, high=101.0, low=99.0, close=100.0, volume=1000.0
        ),
        OHLCVBar(
            timestamp=1_700_003_600, open=100.0, high=102.0, low=99.0, close=101.0, volume=1000.0
        ),
        # Bar 2 spans BOTH SL (95) and TP (110) with bearish candle close < open
        OHLCVBar(
            timestamp=1_700_007_200, open=106.0, high=112.0, low=93.0, close=94.0, volume=1000.0
        ),
    ]

    worst = run_event_driven_backtest(
        BracketEntry(),
        bars,
        symbol="BTCUSDT",
        initial_capital=Decimal("10000"),
        slippage_bps=Decimal("0"),
        commission_model="custom",
        commission_pct=Decimal("0"),
        tie_breaker="worst_case",
        max_volume_participation=Decimal("1.0"),
    )
    assert worst.trades[0].exit_price == pytest.approx(95.0, abs=1e-4)

    heur = run_event_driven_backtest(
        BracketEntry(),
        bars,
        symbol="BTCUSDT",
        initial_capital=Decimal("10000"),
        slippage_bps=Decimal("0"),
        commission_model="custom",
        commission_pct=Decimal("0"),
        tie_breaker="ohlc_heuristic",
        max_volume_participation=Decimal("1.0"),
    )
    assert heur.trades[0].exit_price == pytest.approx(110.0, abs=1e-4)


def test_volume_participation_cap_and_binance_perp_funding() -> None:
    bars = [
        OHLCVBar(
            timestamp=1_700_000_000, open=100.0, high=101.0, low=99.0, close=100.0, volume=100.0
        ),
        OHLCVBar(
            timestamp=1_700_028_800, open=100.0, high=101.0, low=99.0, close=100.0, volume=100.0
        ),
        OHLCVBar(
            timestamp=1_700_057_600, open=100.0, high=101.0, low=99.0, close=100.0, volume=100.0
        ),
    ]
    code = """from app.backtest.strategy import Strategy

class CapTestStrategy(Strategy):
    def on_bar(self, context, bar):
        if bar.index == 0:
            self.buy(context.symbol, 20.0)
"""
    # Default 5% cap on volume=100 caps fills to 5.0 units per bar across bar 1 and bar 2
    res = run_sandboxed_backtest(
        code=code,
        bars=bars,
        symbol="BTCUSDT",
        timeframe="1h",
        initial_capital=100000.0,
        slippage_bps=0.0,
        commission_model="binance_perp",
        maker_fee_bps=2.0,
        taker_fee_bps=5.0,
        funding_rate_bps=1.0,
    )
    assert len(res.fills) == 2
    assert res.fills[0].qty == pytest.approx(5.0)
    assert res.fills[1].qty == pytest.approx(5.0)
    # Taker 5 bps on 500 = 0.25 per fill + 8h funding accrual
    assert res.metrics.total_commission > 0.50


def test_april_2026_india_statutory_charges_decimal_exact() -> None:
    # 1) NSE_EQ_CNC: 0.1% STT on BOTH buy and sell, rounded to nearest Rupee
    cnc_buy = calculate_india_charges(segment="NSE_EQ_CNC", side="BUY", notional="100000")
    cnc_sell = calculate_india_charges(segment="NSE_EQ_CNC", side="SELL", notional="100000")
    assert cnc_buy.stt == Decimal("100")
    assert cnc_sell.stt == Decimal("100")
    assert cnc_buy.stamp_duty == Decimal("15")
    assert cnc_sell.stamp_duty == Decimal("0")
    assert cnc_buy.total_charges > cnc_sell.total_charges

    # 2) NSE_EQ_MIS: 0.025% STT on SELL only
    mis_buy = calculate_india_charges(segment="NSE_EQ_MIS", side="BUY", notional="100000")
    mis_sell = calculate_india_charges(segment="NSE_EQ_MIS", side="SELL", notional="100000")
    assert mis_buy.stt == Decimal("0")
    assert mis_sell.stt == Decimal("25")

    # 3) NFO_FUT: Apr 2026 0.05% STT on SELL only
    fut_sell = calculate_india_charges(segment="NFO_FUT", side="SELL", notional="100000")
    assert fut_sell.stt == Decimal("50")

    # 4) NFO_OPT: Apr 2026 0.15% STT on SELL premium AND 0.15% exercised ITM buyer
    opt_sell = calculate_india_charges(segment="NFO_OPT", side="SELL", notional="100000")
    opt_itm_buy = calculate_india_charges(
        segment="NFO_OPT", side="BUY", notional="100000", exercised_itm=True
    )
    assert opt_sell.stt == Decimal("150")
    assert opt_itm_buy.stt == Decimal("150")

    # Zero float drift check on Decimal commission engine
    fee = calculate_commission_dec("binance_spot", "BUY", Decimal("12345.6789"), Decimal("0.1"))
    assert fee == Decimal("12.3456789")
