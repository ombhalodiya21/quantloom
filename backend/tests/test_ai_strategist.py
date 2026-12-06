"""Tests for Phase 8 Stage 3 AI Quantitative Strategy Synthesizer & 4-Gate Validator."""

from __future__ import annotations

import asyncio
import math
from unittest.mock import AsyncMock, patch

import httpx
import pytest
from fastapi.testclient import TestClient

from app.ai_strategist import (
    LLMGenerationError,
    generate_strategy_via_llm,
    run_validation_pipeline,
    synthesize_candidates,
)
from app.backtest.sandbox import validate_strategy_ast
from app.main import app
from app.market_data.base import OHLCVBar


def _make_cyclic_edge_bars(count: int = 1600, timeframe_sec: int = 3600) -> list[OHLCVBar]:
    """Generate deterministic pullbacks & bounces that trigger frequent mean-reversion edges."""
    bars: list[OHLCVBar] = []
    start_ts = 1_700_000_000
    base = 100.0
    for idx in range(count):
        dip = -6.5 if (idx % 10) in (4, 5) else 0.0
        wave = math.sin(idx * 0.45) * 2.2
        close = max(10.0, base + idx * 0.04 + wave + dip)
        open_px = close - wave * 0.15
        high = max(open_px, close) + 0.75
        low = min(open_px, close) - 0.75
        bars.append(
            OHLCVBar(
                timestamp=start_ts + idx * timeframe_sec,
                open=round(open_px, 4),
                high=round(high, 4),
                low=round(low, 4),
                close=round(close, 4),
                volume=1400.0 + (idx % 4) * 180.0,
            )
        )
    return bars


def _make_choppy_loss_bars(count: int = 720, timeframe_sec: int = 3600) -> list[OHLCVBar]:
    """Generate downward-drifting choppy series expected to fail OOS statistical gates."""
    bars: list[OHLCVBar] = []
    start_ts = 1_700_000_000
    price = 200.0
    for idx in range(count):
        jitter = -0.08 + ((idx % 3) - 1) * 0.45
        open_px = price
        close_px = max(15.0, open_px * (1.0 + jitter / 100.0))
        high = max(open_px, close_px) * 1.008
        low = min(open_px, close_px) * 0.992
        bars.append(
            OHLCVBar(
                timestamp=start_ts + idx * timeframe_sec,
                open=round(open_px, 4),
                high=round(high, 4),
                low=round(low, 4),
                close=round(close_px, 4),
                volume=900.0,
            )
        )
        price = close_px
    return bars


def test_mode_b_synthesizes_all_four_ast_safe_families() -> None:
    families = (
        "regime_trend",
        "volatility_mean_reversion",
        "compression_breakout",
        "multifactor_vol_target",
    )
    for family in families:
        candidates = synthesize_candidates(
            symbol="BTCUSDT",
            prompt=f"Generate {family} strategy",
            family=family,
            risk_per_trade_pct=1.0,
        )
        assert len(candidates) == 4
        for cand in candidates:
            assert cand.family == family
            validate_strategy_ast(cand.code)
            assert "risk_frac" in cand.code


def test_validator_passes_legitimate_edge_series() -> None:
    bars = _make_cyclic_edge_bars(count=1600, timeframe_sec=3600)
    candidates = synthesize_candidates(
        symbol="ETHUSDT",
        prompt="Oversold mean reversion strategy",
        family="volatility_mean_reversion",
        risk_per_trade_pct=1.0,
        relaxed=True,
    )
    report = asyncio.run(
        run_validation_pipeline(
            candidates=candidates,
            bars=bars,
            symbol="ETHUSDT",
            timeframe="1h",
            generation_mode="Mode B Test",
            base_slippage_bps=2.0,
            commission_model="binance_spot",
            commission_pct=0.05,
            max_drawdown_cap_pct=15.0,
        )
    )
    assert len(report.windows) == 4
    assert report.oos_trade_count >= 50
    assert report.verdict == "PAPER-READY"
    assert all(g.status == "PASS" for g in report.gates)
    assert report.mc_drawdown_95_pct >= 0.0


def test_validator_transparently_rejects_weak_or_small_sample_strategy() -> None:
    bars = _make_choppy_loss_bars(count=480, timeframe_sec=3600)
    candidates = synthesize_candidates(
        symbol="NVDA",
        prompt="Trend following breakout",
        family="compression_breakout",
        risk_per_trade_pct=1.0,
    )
    report = asyncio.run(
        run_validation_pipeline(
            candidates=candidates,
            bars=bars,
            symbol="NVDA",
            timeframe="1h",
            generation_mode="Mode B Test",
            base_slippage_bps=10.0,
            commission_model="kotak_neo_equity",
            commission_pct=0.1,
            max_drawdown_cap_pct=10.0,
        )
    )
    assert report.verdict == "REJECTED: OVERFIT / WEAK EDGE"
    failed_ids = {g.gate_id for g in report.gates if g.status == "FAIL"}
    assert len(failed_ids) >= 1
    assert len(report.suggestions) >= 1


def test_mode_a_llm_validates_ast_and_rejects_forbidden_code() -> None:
    good_code = synthesize_candidates(symbol="BTCUSDT", prompt="trend")[0].code
    mock_ok = httpx.Response(
        200,
        json={"response": f"Here is your strategy:\n```python\n{good_code}\n```"},
    )
    with patch("app.ai_strategist.llm.httpx.AsyncClient.post", new=AsyncMock(return_value=mock_ok)):
        code, summary = asyncio.run(
            generate_strategy_via_llm(
                provider="ollama",
                symbol="BTCUSDT",
                timeframe="1h",
                prompt="Trend strategy",
            )
        )
        assert "class RegimeTrendStrategy" in code
        assert "ollama" in summary.lower()

    bad_code = (
        "import os\nfrom app.backtest.strategy import Strategy\n"
        "class Evil(Strategy):\n def on_bar(self, ctx, bar): os.system('echo 1')\n"
    )
    mock_bad = httpx.Response(200, json={"response": f"```python\n{bad_code}\n```"})
    with (
        patch("app.ai_strategist.llm.httpx.AsyncClient.post", new=AsyncMock(return_value=mock_bad)),
        pytest.raises(LLMGenerationError),
    ):
        asyncio.run(
            generate_strategy_via_llm(
                provider="ollama",
                symbol="BTCUSDT",
                timeframe="1h",
                prompt="Evil strategy",
            )
        )


def test_ai_strategist_endpoint_returns_scorecard_and_disclaimer() -> None:
    with TestClient(app) as client:
        resp = client.post(
            "/api/v1/ai-strategist/generate-and-validate",
            json={
                "symbol": "BTCUSDT",
                "timeframe": "1h",
                "family": "regime_trend",
                "prompt": "Generate institutional trend-following strategy",
                "llm_provider": "offline",
                "limit": 600,
            },
        )
        assert resp.status_code == 200
        body = resp.json()
        assert body["verdict"] in {"PAPER-READY", "REJECTED: OVERFIT / WEAK EDGE"}
        assert len(body["windows"]) == 4
        assert len(body["gates"]) == 5
        expected_disclaimer = (
            "Historical and out-of-sample backtest metrics "
            "do not guarantee future live trading results."
        )
        assert body["disclaimer"] == expected_disclaimer
