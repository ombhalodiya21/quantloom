from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from app.backtest import (
    StrategyValidationError,
    calculate_commission,
    run_sandboxed_backtest,
    validate_strategy_ast,
)
from app.main import app, market_registry
from app.market_data.base import OHLCVBar, ProviderStatus

client = TestClient(app)


def _sample_bars(count: int = 30, base_ts: int = 1_700_000_000) -> list[OHLCVBar]:
    bars: list[OHLCVBar] = []
    price = 100.0
    for idx in range(count):
        step = 1.5 if idx % 5 != 3 else -2.0
        open_px = round(price, 2)
        close_px = round(price + step, 2)
        high_px = round(max(open_px, close_px) + 0.8, 2)
        low_px = round(min(open_px, close_px) - 0.8, 2)
        bars.append(
            OHLCVBar(
                timestamp=base_ts + idx * 3600,
                open=open_px,
                high=high_px,
                low=low_px,
                close=close_px,
                volume=1000.0 + idx * 10.0,
            )
        )
        price = close_px
    return bars


def test_strict_t_plus_one_execution_no_lookahead() -> None:
    bars = [
        OHLCVBar(
            timestamp=1_700_000_000, open=100.0, high=102.0, low=99.0, close=101.0, volume=100.0
        ),
        OHLCVBar(
            timestamp=1_700_003_600, open=110.0, high=112.0, low=109.0, close=111.0, volume=100.0
        ),
        OHLCVBar(
            timestamp=1_700_007_200, open=120.0, high=122.0, low=119.0, close=121.0, volume=100.0
        ),
        OHLCVBar(
            timestamp=1_700_010_800, open=130.0, high=131.0, low=128.0, close=129.0, volume=100.0
        ),
    ]
    strategy_code = """
from app.backtest.strategy import Strategy

class LookaheadCheckStrategy(Strategy):
    def initialize(self, context):
        self.seen_lengths = []

    def on_bar(self, context, bar):
        self.seen_lengths.append(len(context.history))
        if bar.index == 0:
            self.buy(context.symbol, 2.0)
        elif bar.index == 1:
            self.sell(context.symbol, 2.0)
        if bar.index == len(self.seen_lengths) - 1:
            assert len(context.history) == bar.index + 1
"""
    result = run_sandboxed_backtest(
        code=strategy_code,
        bars=bars,
        symbol="BTCUSDT",
        timeframe="1h",
        initial_capital=10000.0,
        slippage_bps=10.0,
        commission_model="custom",
        commission_pct=0.0,
    )

    assert len(result.fills) == 2
    buy_fill, sell_fill = result.fills
    assert buy_fill.side == "BUY"
    assert buy_fill.timestamp == bars[1].timestamp
    assert buy_fill.price == pytest.approx(110.0 * 1.001, rel=1e-6)

    assert sell_fill.side == "SELL"
    assert sell_fill.timestamp == bars[2].timestamp
    assert sell_fill.price == pytest.approx(120.0 * 0.999, rel=1e-6)

    assert result.metrics.total_trades == 1
    assert result.metrics.final_equity > 10000.0


def test_commission_models() -> None:
    binance_fee = calculate_commission("binance_spot", "BUY", 10_000.0)
    assert binance_fee == pytest.approx(10.0, rel=1e-6)

    kotak_eq_buy = calculate_commission("kotak_neo_equity", "BUY", 100_000.0)
    kotak_eq_sell = calculate_commission("kotak_neo_equity", "SELL", 100_000.0)
    assert kotak_eq_buy > kotak_eq_sell > 0.0

    kotak_fno_buy = calculate_commission("kotak_neo_fno", "BUY", 100_000.0)
    kotak_fno_sell = calculate_commission("kotak_neo_fno", "SELL", 100_000.0)
    assert kotak_fno_sell > kotak_fno_buy > 0.0


def test_tearsheet_metrics_and_curves() -> None:
    bars = _sample_bars(40)
    strategy_code = """
from app.backtest.strategy import Strategy

class SimpleSwingStrategy(Strategy):
    def initialize(self, context):
        self.fast = 3
        self.slow = 7

    def on_bar(self, context, bar):
        if len(context.history) < self.slow:
            return
        closes = [item.close for item in context.history]
        fast_avg = sum(closes[-self.fast:]) / self.fast
        slow_avg = sum(closes[-self.slow:]) / self.slow
        pos = context.positions.get(context.symbol, 0.0)
        if fast_avg > slow_avg and pos == 0:
            self.buy(context.symbol, 10.0)
        elif fast_avg < slow_avg and pos > 0:
            self.sell(context.symbol, pos)
"""
    result = run_sandboxed_backtest(
        code=strategy_code,
        bars=bars,
        symbol="AAPL",
        timeframe="1d",
        initial_capital=50_000.0,
        slippage_bps=5.0,
        commission_model="binance_spot",
    )

    assert len(result.equity_curve) == len(bars)
    assert len(result.drawdown_series) == len(bars)
    assert result.metrics.initial_capital == pytest.approx(50_000.0)
    assert result.metrics.total_fills >= 1
    assert isinstance(result.metrics.sharpe_ratio, float)
    assert isinstance(result.metrics.sortino_ratio, float)
    assert result.metrics.max_drawdown_pct >= 0.0


@pytest.mark.parametrize(
    "unsafe_code",
    [
        "import os\nclass S(Strategy):\n    def on_bar(self, c, b): pass\n",
        "from subprocess import run\nclass S(Strategy):\n    def on_bar(self, c, b): pass\n",
        "import socket\nclass S(Strategy):\n    def on_bar(self, c, b): pass\n",
        "import sys\nclass S(Strategy):\n    def on_bar(self, c, b): pass\n",
        "class S(Strategy):\n    def on_bar(self, c, b):\n        open('secret.txt', 'w')\n",
        "class S(Strategy):\n    def on_bar(self, c, b):\n        __import__('os')\n",
        "class S(Strategy):\n    def on_bar(self, c, b):\n        getattr(c, '__class__')\n",
    ],
)
def test_ast_sandbox_blocks_unsafe_operations(unsafe_code: str) -> None:
    with pytest.raises(StrategyValidationError):
        validate_strategy_ast(unsafe_code)


def test_backtest_endpoint_returns_200_and_400(monkeypatch: pytest.MonkeyPatch) -> None:
    bars = _sample_bars(35)

    async def fake_get_candles(
        symbol: str,
        *,
        timeframe: str = "1h",
        provider_name: str = "auto",
        limit: int = 120,
    ) -> tuple[str, list[OHLCVBar], ProviderStatus, bool]:
        status = ProviderStatus(
            provider="binance",
            label="Binance Public",
            configured=True,
            badge="Test Mock",
        )
        return "binance", bars[:limit], status, False

    monkeypatch.setattr(market_registry, "get_candles", fake_get_candles)

    valid_code = """
from app.backtest.strategy import Strategy

class EndpointMomentum(Strategy):
    def on_bar(self, context, bar):
        pos = context.positions.get(context.symbol, 0.0)
        if bar.index == 2 and pos == 0:
            self.buy(context.symbol, 5.0)
        elif bar.index == 12 and pos > 0:
            self.sell(context.symbol, pos)
"""
    response = client.post(
        "/api/v1/backtest/run",
        json={
            "symbol": "BTCUSDT",
            "timeframe": "1h",
            "provider": "binance",
            "initial_capital": 100000.0,
            "slippage_bps": 5.0,
            "commission_model": "binance_spot",
            "commission_pct": 0.1,
            "code": valid_code,
        },
    )
    assert response.status_code == 200
    body = response.json()
    assert body["symbol"] == "BTCUSDT"
    assert body["provider"] == "binance"
    assert body["metrics"]["total_trades"] == 1
    assert len(body["equity_curve"]) == len(bars)
    assert len(body["drawdown_series"]) == len(bars)
    assert len(body["fills"]) == 2
    assert len(body["bars"]) == len(bars)

    bad_response = client.post(
        "/api/v1/backtest/run",
        json={
            "symbol": "BTCUSDT",
            "timeframe": "1h",
            "code": "import os\nclass Evil(Strategy):\n    def on_bar(self, c, b): pass\n",
        },
    )
    assert bad_response.status_code == 400


@pytest.mark.parametrize(
    "lookahead_ast_code",
    [
        "import inspect\nclass L(Strategy):\n    def on_bar(self, c, b): pass\n",
        "class L(Strategy):\n    def on_bar(self, c, b):\n        return c._pending_orders\n",
        "class L(Strategy):\n    def on_bar(self, c, b):\n        return c.__dict__\n",
    ],
)
def test_lookahead_strategy_fails_ast_checks(lookahead_ast_code: str) -> None:
    with pytest.raises(StrategyValidationError):
        validate_strategy_ast(lookahead_ast_code)


def test_lookahead_strategy_fails_execution_check() -> None:
    bars = _sample_bars(10)
    future_peek_code = """
from app.backtest.strategy import Strategy

class FuturePeekStrategy(Strategy):
    def on_bar(self, context, bar):
        future_bar = context.history[bar.index + 1]
        if future_bar.close > bar.close:
            self.buy(context.symbol, 1.0)
"""
    with pytest.raises(StrategyValidationError) as exc_info:
        run_sandboxed_backtest(
            code=future_peek_code,
            bars=bars,
            symbol="BTCUSDT",
            timeframe="1h",
        )

    err = str(exc_info.value)
    assert "IndexError" in err
    assert "line 6" in err
    assert "Traceback (most recent call last):" in err


def test_synthetic_rising_series_exact_pnl_after_commission_and_slippage() -> None:
    bars = [
        OHLCVBar(
            timestamp=1_700_000_000, open=95.0, high=102.0, low=94.0, close=100.0, volume=100.0
        ),
        OHLCVBar(
            timestamp=1_700_003_600, open=110.0, high=116.0, low=109.0, close=115.0, volume=100.0
        ),
        OHLCVBar(
            timestamp=1_700_007_200, open=130.0, high=136.0, low=129.0, close=135.0, volume=100.0
        ),
        OHLCVBar(
            timestamp=1_700_010_800, open=140.0, high=145.0, low=139.0, close=144.0, volume=100.0
        ),
    ]
    code = """
from app.backtest.strategy import Strategy

class ExactRisingStrategy(Strategy):
    def on_bar(self, context, bar):
        if bar.index == 0:
            self.buy(context.symbol, 10.0)
        elif bar.index == 1:
            self.sell(context.symbol, 10.0)
"""
    # Slippage 10 bps = 0.1%:
    #   BUY 10 @ bar[1].open (110) * 1.001 = 110.11 -> fee 1.1011, slip 1.10
    #   SELL 10 @ bar[2].open (130) * 0.999 = 129.87 -> fee 1.2987, slip 1.30
    #   Gross PnL = (129.87 - 110.11) * 10 = 197.60
    #   Total commission = 2.3998, Net PnL = 195.2002, Final Equity = 10195.2002
    result = run_sandboxed_backtest(
        code=code,
        bars=bars,
        symbol="BTCUSDT",
        timeframe="1h",
        initial_capital=10_000.0,
        slippage_bps=10.0,
        commission_model="binance_spot",
        max_volume_participation=1.0,
    )

    assert len(result.fills) == 2
    assert len(result.trades) == 1
    trade = result.trades[0]
    assert trade.entry_price == pytest.approx(110.11, abs=1e-4)
    assert trade.exit_price == pytest.approx(129.87, abs=1e-4)
    assert trade.gross_pnl == pytest.approx(197.6, abs=1e-4)
    assert trade.commission == pytest.approx(2.3998, abs=1e-4)
    assert trade.slippage_cost == pytest.approx(2.4, abs=1e-4)
    assert trade.net_pnl == pytest.approx(195.2002, abs=1e-4)

    assert result.equity_curve[-1].value == pytest.approx(10_195.2002, abs=1e-4)
    assert result.metrics.final_equity == pytest.approx(10_195.2, abs=1e-2)
    assert result.metrics.net_profit == pytest.approx(195.2, abs=1e-2)
    assert result.metrics.total_commission == pytest.approx(2.3998, abs=1e-4)
    assert result.metrics.total_return_pct == pytest.approx(1.952, abs=1e-4)


def test_broken_user_scripts_return_line_number_and_traceback_without_crashing(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    bars = _sample_bars(25)

    async def fake_get_candles(
        symbol: str,
        *,
        timeframe: str = "1h",
        provider_name: str = "auto",
        limit: int = 120,
    ) -> tuple[str, list[OHLCVBar], ProviderStatus, bool]:
        status = ProviderStatus(
            provider="binance",
            label="Binance Public",
            configured=True,
            badge="Test Mock",
        )
        return "binance", bars[:limit], status, False

    monkeypatch.setattr(market_registry, "get_candles", fake_get_candles)

    zero_div_code = """from app.backtest.strategy import Strategy

class BrokenDivisionStrategy(Strategy):
    def on_bar(self, context, bar):
        numerator = bar.close
        ratio = numerator / 0
        if ratio > 0:
            self.buy(context.symbol, 1.0)
"""
    div_res = client.post(
        "/api/v1/backtest/run",
        json={"symbol": "BTCUSDT", "timeframe": "1h", "code": zero_div_code},
    )
    assert div_res.status_code == 400
    div_detail = div_res.json()["detail"]
    assert "ZeroDivisionError" in div_detail
    assert "line 6" in div_detail
    assert "ratio = numerator / 0" in div_detail
    assert "Traceback (most recent call last):" in div_detail

    syntax_err_code = """from app.backtest.strategy import Strategy

class BrokenSyntaxStrategy(Strategy):
    def on_bar(self, context, bar)
        self.buy(context.symbol, 1.0)
"""
    syn_res = client.post(
        "/api/v1/backtest/run",
        json={"symbol": "BTCUSDT", "timeframe": "1h", "code": syntax_err_code},
    )
    assert syn_res.status_code == 400
    syn_detail = syn_res.json()["detail"]
    assert "SyntaxError" in syn_detail
    assert "line 4" in syn_detail
    assert "def on_bar(self, context, bar)" in syn_detail

    # FastAPI server must remain healthy and responsive after both broken scripts
    health_res = client.get("/health")
    assert health_res.status_code == 200
    assert health_res.json()["status"] == "ok"
