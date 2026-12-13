from __future__ import annotations

import math

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from app import main as main_mod
from app.backtest.sandbox import run_sandboxed_backtest, validate_strategy_ast
from app.backtest.visual_compiler import VisualStrategySpec, compile_visual_strategy
from app.config import settings
from app.market_data.base import OHLCVBar


def _sample_bars(count: int = 80) -> list[OHLCVBar]:
    bars: list[OHLCVBar] = []
    base = 100.0
    for i in range(count):
        # Smooth down-then-up cycle so EMA crossover + RSI conditions trigger deterministically
        wave = math.sin(i / 6.0) * 8.0 + (i * 0.25 if i > 35 else -i * 0.1)
        close = max(20.0, base + wave)
        open_p = close - 0.35
        high = max(open_p, close) + 0.6
        low = min(open_p, close) - 0.6
        bars.append(
            OHLCVBar(
                timestamp=1_700_000_000 + i * 3600,
                open=round(open_p, 4),
                high=round(high, 4),
                low=round(low, 4),
                close=round(close, 4),
                volume=1500.0 + (i % 10) * 120.0,
            )
        )
    return bars


def test_visual_compiler_deterministic_and_sandbox_executable() -> None:
    spec = VisualStrategySpec.model_validate(
        {
            "name": "Dual EMA Trend",
            "universe": ["BTCUSDT"],
            "timeframe": "1h",
            "indicators": [
                {"id": "fast_ema", "kind": "EMA", "period": 5, "source": "close"},
                {"id": "slow_ema", "kind": "EMA", "period": 12, "source": "close"},
                {"id": "rsi_14", "kind": "RSI", "period": 14, "source": "close"},
                {"id": "vwap_main", "kind": "VWAP", "period": 14, "source": "close"},
                {"id": "bb_top", "kind": "BB_UPPER", "period": 10, "std_dev": "2.0"},
            ],
            "entry_rules": {
                "combinator": "AND",
                "conditions": [
                    {"left": "fast_ema", "operator": "cross_above", "right": "slow_ema"},
                    {"left": "rsi_14", "operator": "lt", "right": "85"},
                ],
            },
            "exit_rules": {
                "stop_loss_pct": "3.0",
                "take_profit_pct": "8.0",
                "trailing_stop_pct": "4.0",
                "exit_on_opposite_signal": True,
            },
            "position_sizing": {
                "mode": "risk_atr",
                "allocation_pct": "40",
                "risk_pct_per_trade": "1.5",
                "atr_period": 10,
                "atr_multiplier": "2.0",
            },
        }
    )

    compiled_a = compile_visual_strategy(spec)
    compiled_b = compile_visual_strategy(spec)
    assert compiled_a.code == compiled_b.code
    assert compiled_a.class_name == "DualEMATrendStrategy"
    assert compiled_a.ast_valid is True
    assert not [m for m in compiled_a.markers if m["severity"] == "error"]
    assert "getattr" not in compiled_a.code
    assert 'equity <= Decimal("0")' in compiled_a.code
    assert "else:\n            self.high_water_mark = None" in compiled_a.code
    validate_strategy_ast(compiled_a.code)

    result = run_sandboxed_backtest(
        code=compiled_a.code,
        bars=_sample_bars(90),
        symbol="BTCUSDT",
        timeframe="1h",
        initial_capital=100_000.0,
        slippage_bps=2.0,
        commission_model="binance_spot",
        commission_pct=0.05,
        timeout_seconds=10.0,
    )
    assert len(result.equity_curve) == 90
    assert result.metrics.total_trades >= 1
    assert all(math.isfinite(pt.value) for pt in result.equity_curve)


def test_visual_compiler_rejects_unsafe_or_unknown_operands() -> None:
    with pytest.raises(ValidationError):
        VisualStrategySpec.model_validate(
            {
                "name": "Unsafe",
                "universe": ["BTCUSDT"],
                "indicators": [{"id": "fast_ema", "kind": "EMA", "period": 5}],
                "entry_rules": {
                    "combinator": "AND",
                    "conditions": [
                        {"left": "fast_ema", "operator": "gt", "right": "__import__('os')"}
                    ],
                },
            }
        )

    with pytest.raises(ValidationError):
        VisualStrategySpec.model_validate(
            {
                "name": "DuplicateIds",
                "universe": ["BTCUSDT"],
                "indicators": [
                    {"id": "dup_1", "kind": "SMA", "period": 10},
                    {"id": "dup_1", "kind": "EMA", "period": 20},
                ],
                "entry_rules": {
                    "combinator": "AND",
                    "conditions": [{"left": "dup_1", "operator": "gt", "right": "100"}],
                },
            }
        )

    with pytest.raises(ValidationError):
        VisualStrategySpec.model_validate(
            {
                "name": "ReservedId",
                "universe": ["BTCUSDT"],
                "indicators": [{"id": "close", "kind": "SMA", "period": 10}],
                "entry_rules": {
                    "combinator": "AND",
                    "conditions": [{"left": "close", "operator": "gt", "right": "100"}],
                },
            }
        )


def test_visual_compiler_http_endpoint_auth_and_payload(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "quantloom_api_token", "test-quantloom-key")
    payload = {
        "name": "Rsi Mean Reversion",
        "universe": ["ETHUSDT"],
        "timeframe": "15m",
        "indicators": [
            {"id": "rsi_fast", "kind": "RSI", "period": 7, "source": "close"},
            {"id": "sma_base", "kind": "SMA", "period": 20, "source": "close"},
        ],
        "entry_rules": {
            "combinator": "AND",
            "conditions": [
                {"left": "rsi_fast", "operator": "lt", "right": "35"},
                {"left": "close", "operator": "gt", "right": "sma_base"},
            ],
        },
        "exit_rules": {
            "stop_loss_pct": "2.5",
            "take_profit_pct": "5.0",
            "exit_on_opposite_signal": False,
            "indicator_exit": {
                "combinator": "OR",
                "conditions": [{"left": "rsi_fast", "operator": "gt", "right": "70"}],
            },
        },
        "position_sizing": {"mode": "fixed_pct", "allocation_pct": "30"},
    }

    with TestClient(main_mod.app) as client:
        unauth = client.post("/api/v1/strategies/compile-blocks", json=payload)
        assert unauth.status_code == 401

        ok = client.post(
            "/api/v1/strategies/compile-blocks",
            headers={"X-API-Key": "test-quantloom-key"},
            json=payload,
        )
        assert ok.status_code == 200
        body = ok.json()
        assert body["class_name"] == "RsiMeanReversionStrategy"
        assert body["ast_valid"] is True
        assert "class RsiMeanReversionStrategy(Strategy):" in body["code"]
        assert body["warmup_bars"] == 21
