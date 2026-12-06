"""Deterministic Mode B Local Quantitative Strategy Synthesizer ($0 offline)."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

from ..backtest.sandbox import validate_strategy_ast

StrategyFamily = Literal[
    "regime_trend",
    "volatility_mean_reversion",
    "compression_breakout",
    "multifactor_vol_target",
]


@dataclass(frozen=True)
class StrategyCandidate:
    """Parameterized QuantLoom Strategy generated deterministically."""

    family: StrategyFamily
    name: str
    params: dict[str, float | int]
    code: str
    rationale: str


def infer_strategy_family(prompt: str, requested_family: str | None = None) -> StrategyFamily:
    """Resolve explicit family or infer the best quantitative family from plain-English goals."""
    valid_families: tuple[StrategyFamily, ...] = (
        "regime_trend",
        "volatility_mean_reversion",
        "compression_breakout",
        "multifactor_vol_target",
    )
    if requested_family in valid_families:
        return requested_family  # type: ignore[return-value]

    lower = prompt.lower()
    if any(
        k in lower
        for k in ("mean", "reversion", "bollinger", "z-score", "zscore", "rsi", "oversold")
    ):
        return "volatility_mean_reversion"
    if any(k in lower for k in ("breakout", "squeeze", "opening range", "vwap", "compression")):
        return "compression_breakout"
    if any(k in lower for k in ("multi", "factor", "vol target", "volatility target", "momentum")):
        return "multifactor_vol_target"
    return "regime_trend"


def _clamp_risk_pct(risk_per_trade_pct: float) -> float:
    """Clamp per-trade risk fraction to institutional safe bounds [0.25%, 2.0%]."""
    return round(min(max(float(risk_per_trade_pct), 0.25), 2.0) / 100.0, 5)


def _render_regime_trend(symbol: str, risk_frac: float, params: dict[str, float | int]) -> str:
    fast = int(params["fast_ema"])
    slow = int(params["slow_ema"])
    adx_min = float(params["adx_min"])
    atr_stop = float(params["atr_stop_mult"])
    atr_tp = float(params["atr_tp_mult"])
    return f'''"""
QuantLoom AI Strategist (Mode B): Regime-Filtered Trend Following
Target Symbol: {symbol}
Mathematical Assumptions:
1. Trend edge focuses when ADX-proxy >= {adx_min:.1f}, filtering sideways chop.
2. Fast EMA ({fast}) > Slow EMA ({slow}) tracks sustained structural drift cleanly.
3. ATR({atr_stop:.1f}x) sizing caps single-trade risk at <= {risk_frac * 100:.2f}% equity.
"""
import math
from app.backtest.strategy import BarEvent, Strategy, StrategyContext


class RegimeTrendStrategy(Strategy):
    def initialize(self, context: StrategyContext) -> None:
        self.fast_n = {fast}
        self.slow_n = {slow}
        self.adx_min = {adx_min}
        self.atr_n = 14
        self.atr_stop_mult = {atr_stop}
        self.atr_tp_mult = {atr_tp}
        self.risk_frac = {risk_frac}
        self.stop_price = 0.0
        self.tp_price = 0.0
        self.entry_price = 0.0

    def _ema(self, values: list[float], period: int) -> float:
        alpha = 2.0 / (period + 1.0)
        val = values[0]
        for px in values[1:]:
            val = px * alpha + val * (1.0 - alpha)
        return val

    def _atr_and_adx(self, bars: list[BarEvent]) -> tuple[float, float]:
        n = min(self.atr_n, len(bars) - 1)
        if n <= 1:
            return 0.0, 0.0
        trs: list[float] = []
        up_moves = 0.0
        down_moves = 0.0
        for idx in range(len(bars) - n, len(bars)):
            cur = bars[idx]
            prev = bars[idx - 1]
            tr = max(cur.high - cur.low, abs(cur.high - prev.close), abs(cur.low - prev.close))
            trs.append(tr)
            up = max(0.0, cur.high - prev.high)
            dn = max(0.0, prev.low - cur.low)
            if up > dn:
                up_moves += up
            elif dn > up:
                down_moves += dn
        atr = sum(trs) / float(n)
        tr_sum = sum(trs)
        if tr_sum <= 1e-12:
            return atr, 0.0
        di_plus = 100.0 * (up_moves / tr_sum)
        di_minus = 100.0 * (down_moves / tr_sum)
        denom = di_plus + di_minus
        adx_proxy = 100.0 * abs(di_plus - di_minus) / denom if denom > 1e-12 else 0.0
        return atr, adx_proxy

    def on_bar(self, context: StrategyContext, bar: BarEvent) -> None:
        bars = context.history
        if len(bars) < max(self.slow_n + 2, 24):
            return

        closes = [b.close for b in bars[-(self.slow_n * 2):]]
        fast_ema = self._ema(closes[-self.fast_n:], self.fast_n)
        slow_ema = self._ema(closes, self.slow_n)
        atr, adx_proxy = self._atr_and_adx(bars)
        if atr <= 1e-9 or not math.isfinite(atr):
            return

        pos = context.position(context.symbol)
        if pos > 0:
            trailing = bar.close - self.atr_stop_mult * atr
            if trailing > self.stop_price:
                self.stop_price = trailing
            if bar.close <= self.stop_price or bar.close >= self.tp_price or fast_ema < slow_ema:
                self.sell(context.symbol, pos, order_type="MARKET")
                self.stop_price = 0.0
                self.tp_price = 0.0
                self.entry_price = 0.0
            return

        if fast_ema > slow_ema and adx_proxy >= self.adx_min and bar.close > fast_ema:
            stop_dist = max(self.atr_stop_mult * atr, bar.close * 0.002)
            equity = context.equity(bar.close)
            risk_budget = equity * self.risk_frac
            max_affordable = (context.cash * 0.92) / bar.close
            qty = min(risk_budget / stop_dist, max_affordable)
            if qty > 0:
                self.entry_price = bar.close
                self.stop_price = bar.close - stop_dist
                self.tp_price = bar.close + self.atr_tp_mult * atr
                self.buy(context.symbol, round(qty, 6), order_type="MARKET")
'''


def _render_mean_reversion(symbol: str, risk_frac: float, params: dict[str, float | int]) -> str:
    lookback = int(params["lookback"])
    z_entry = float(params["z_entry"])
    rsi_max = float(params["rsi_max"])
    atr_stop = float(params["atr_stop_mult"])
    tp_z = float(params["tp_z"])
    return f'''"""
QuantLoom AI Strategist (Mode B): Volatility-Adjusted Mean Reversion
Target Symbol: {symbol}
Mathematical Assumptions:
1. Z-score dips below -{z_entry:.2f} with RSI <= {rsi_max:.1f} revert toward rolling mean.
2. Volume filter avoids thin pullbacks while ATR({atr_stop:.1f}x) stops cap left-tail loss.
3. Fractional sizing limits single-trade stop-out to <= {risk_frac * 100:.2f}% equity.
"""
import math
from app.backtest.strategy import BarEvent, Strategy, StrategyContext


class VolatilityMeanReversionStrategy(Strategy):
    def initialize(self, context: StrategyContext) -> None:
        self.lookback = {lookback}
        self.z_entry = {z_entry}
        self.rsi_max = {rsi_max}
        self.atr_stop_mult = {atr_stop}
        self.tp_z = {tp_z}
        self.risk_frac = {risk_frac}
        self.stop_price = 0.0
        self.tp_price = 0.0

    def _rsi(self, closes: list[float], period: int = 14) -> float:
        if len(closes) <= period:
            return 50.0
        gains = 0.0
        losses = 0.0
        for idx in range(len(closes) - period, len(closes)):
            diff = closes[idx] - closes[idx - 1]
            if diff >= 0:
                gains += diff
            else:
                losses += abs(diff)
        if losses <= 1e-12:
            return 100.0
        rs = (gains / period) / (losses / period)
        return 100.0 - (100.0 / (1.0 + rs))

    def _atr(self, bars: list[BarEvent], period: int = 14) -> float:
        n = min(period, len(bars) - 1)
        if n <= 0:
            return 0.0
        total = 0.0
        for idx in range(len(bars) - n, len(bars)):
            cur = bars[idx]
            prev = bars[idx - 1]
            total += max(cur.high - cur.low, abs(cur.high - prev.close), abs(cur.low - prev.close))
        return total / float(n)

    def on_bar(self, context: StrategyContext, bar: BarEvent) -> None:
        bars = context.history
        if len(bars) < max(self.lookback + 2, 20):
            return

        window = [b.close for b in bars[-self.lookback:]]
        mean = sum(window) / float(self.lookback)
        variance = sum((px - mean) ** 2 for px in window) / float(self.lookback)
        stdev = math.sqrt(max(variance, 1e-12))
        z_score = (bar.close - mean) / stdev
        rsi = self._rsi([b.close for b in bars[-18:]], 14)
        atr = self._atr(bars, 14)
        vols = [max(b.volume, 0.0) for b in bars[-self.lookback:]]
        avg_vol = sum(vols) / float(self.lookback)
        vol_ok = avg_vol <= 0 or bar.volume >= avg_vol * 0.65

        pos = context.position(context.symbol)
        if pos > 0:
            if bar.close <= self.stop_price or bar.close >= self.tp_price or z_score >= self.tp_z:
                self.sell(context.symbol, pos, order_type="MARKET")
                self.stop_price = 0.0
                self.tp_price = 0.0
            return

        if atr > 0 and vol_ok and z_score <= -self.z_entry and rsi <= self.rsi_max:
            stop_dist = max(self.atr_stop_mult * atr, bar.close * 0.0025)
            equity = context.equity(bar.close)
            qty = min((equity * self.risk_frac) / stop_dist, (context.cash * 0.92) / bar.close)
            if qty > 0:
                self.stop_price = bar.close - stop_dist
                self.tp_price = max(mean + self.tp_z * stdev, bar.close + stop_dist * 1.6)
                self.buy(context.symbol, round(qty, 6), order_type="MARKET")
'''


def _render_compression_breakout(
    symbol: str, risk_frac: float, params: dict[str, float | int]
) -> str:
    range_n = int(params["range_lookback"])
    squeeze_ratio = float(params["squeeze_ratio"])
    atr_stop = float(params["atr_stop_mult"])
    atr_tp = float(params["atr_tp_mult"])
    return f'''"""
QuantLoom AI Strategist (Mode B): Volatility-Compression Breakout
Target Symbol: {symbol}
Mathematical Assumptions:
1. ATR compression regimes (ATR_5 / ATR_20 <= {squeeze_ratio:.2f}) precede range expansion.
2. Breaking above the {range_n}-bar high with VWAP bias captures directional flow.
3. ATR stop ({atr_stop:.1f}x) & target ({atr_tp:.1f}x) cap risk <= {risk_frac * 100:.2f}% equity.
"""
from app.backtest.strategy import BarEvent, Strategy, StrategyContext


class CompressionBreakoutStrategy(Strategy):
    def initialize(self, context: StrategyContext) -> None:
        self.range_n = {range_n}
        self.squeeze_ratio = {squeeze_ratio}
        self.atr_stop_mult = {atr_stop}
        self.atr_tp_mult = {atr_tp}
        self.risk_frac = {risk_frac}
        self.stop_price = 0.0
        self.tp_price = 0.0

    def _atr(self, bars: list[BarEvent], period: int) -> float:
        n = min(period, len(bars) - 1)
        if n <= 0:
            return 0.0
        total = 0.0
        for idx in range(len(bars) - n, len(bars)):
            cur = bars[idx]
            prev = bars[idx - 1]
            total += max(cur.high - cur.low, abs(cur.high - prev.close), abs(cur.low - prev.close))
        return total / float(n)

    def _vwap(self, bars: list[BarEvent], period: int) -> float:
        sl = bars[-period:]
        pv = sum(((b.high + b.low + b.close) / 3.0) * max(b.volume, 1.0) for b in sl)
        vv = sum(max(b.volume, 1.0) for b in sl)
        return pv / vv if vv > 0 else sl[-1].close

    def on_bar(self, context: StrategyContext, bar: BarEvent) -> None:
        bars = context.history
        if len(bars) < max(self.range_n + 2, 24):
            return

        atr_fast = self._atr(bars, 5)
        atr_slow = self._atr(bars, 20)
        if atr_slow <= 1e-9:
            return

        prior_high = max(b.high for b in bars[-(self.range_n + 1):-1])
        prior_low = min(b.low for b in bars[-(self.range_n + 1):-1])
        vwap = self._vwap(bars, min(self.range_n, 20))

        pos = context.position(context.symbol)
        if pos > 0:
            if bar.close <= self.stop_price or bar.close >= self.tp_price or bar.close < prior_low:
                self.sell(context.symbol, pos, order_type="MARKET")
                self.stop_price = 0.0
                self.tp_price = 0.0
            return

        compressed = (atr_fast / atr_slow) <= self.squeeze_ratio
        if compressed and bar.close > prior_high and bar.close >= vwap:
            stop_dist = max(self.atr_stop_mult * atr_slow, bar.close * 0.0025)
            equity = context.equity(bar.close)
            qty = min((equity * self.risk_frac) / stop_dist, (context.cash * 0.92) / bar.close)
            if qty > 0:
                self.stop_price = bar.close - stop_dist
                self.tp_price = bar.close + self.atr_tp_mult * atr_slow
                self.buy(context.symbol, round(qty, 6), order_type="MARKET")
'''


def _render_multifactor_vol_target(
    symbol: str, risk_frac: float, params: dict[str, float | int]
) -> str:
    mom_short = int(params["mom_short"])
    mom_long = int(params["mom_long"])
    score_entry = float(params["score_entry"])
    atr_stop = float(params["atr_stop_mult"])
    atr_tp = float(params["atr_tp_mult"])
    return f'''"""
QuantLoom AI Strategist (Mode B): Multi-Factor Momentum + Volatility Targeting
Target Symbol: {symbol}
Mathematical Assumptions:
1. Dual-horizon momentum ({mom_short}/{mom_long}-bar ROC) with slope confirmation reduces whipsaws.
2. Inverse volatility sizing bounds risk per trade at <= {risk_frac * 100:.2f}% equity.
3. ATR stop ({atr_stop:.1f}x) and take-profit ({atr_tp:.1f}x) strictly contain tail losses.
"""
import math
from app.backtest.strategy import BarEvent, Strategy, StrategyContext


class MultiFactorVolTargetStrategy(Strategy):
    def initialize(self, context: StrategyContext) -> None:
        self.mom_short = {mom_short}
        self.mom_long = {mom_long}
        self.score_entry = {score_entry}
        self.atr_stop_mult = {atr_stop}
        self.atr_tp_mult = {atr_tp}
        self.risk_frac = {risk_frac}
        self.stop_price = 0.0
        self.tp_price = 0.0

    def _atr(self, bars: list[BarEvent], period: int = 14) -> float:
        n = min(period, len(bars) - 1)
        if n <= 0:
            return 0.0
        total = 0.0
        for idx in range(len(bars) - n, len(bars)):
            cur = bars[idx]
            prev = bars[idx - 1]
            total += max(cur.high - cur.low, abs(cur.high - prev.close), abs(cur.low - prev.close))
        return total / float(n)

    def on_bar(self, context: StrategyContext, bar: BarEvent) -> None:
        bars = context.history
        if len(bars) < self.mom_long + 5:
            return

        closes = [b.close for b in bars[-(self.mom_long + 2):]]
        roc_s = (closes[-1] - closes[-1 - self.mom_short]) / max(closes[-1 - self.mom_short], 1e-9)
        roc_l = (closes[-1] - closes[-1 - self.mom_long]) / max(closes[-1 - self.mom_long], 1e-9)

        rets = [
            (closes[idx] - closes[idx - 1]) / max(closes[idx - 1], 1e-9)
            for idx in range(1, len(closes))
        ]
        mean_r = sum(rets) / float(len(rets))
        vol = math.sqrt(sum((r - mean_r) ** 2 for r in rets) / float(len(rets)))
        vol = max(vol, 1e-4)

        composite_score = (0.55 * roc_s + 0.45 * roc_l) / vol
        atr = self._atr(bars, 14)

        pos = context.position(context.symbol)
        if pos > 0:
            if (
                bar.close <= self.stop_price
                or bar.close >= self.tp_price
                or composite_score < -0.15
            ):
                self.sell(context.symbol, pos, order_type="MARKET")
                self.stop_price = 0.0
                self.tp_price = 0.0
            return

        if atr > 0 and composite_score >= self.score_entry and roc_s > 0:
            stop_dist = max(self.atr_stop_mult * atr, bar.close * 0.002)
            equity = context.equity(bar.close)
            vol_scale = min(1.0, 0.015 / vol)
            qty = min(
                ((equity * self.risk_frac) / stop_dist) * vol_scale,
                (context.cash * 0.90) / bar.close,
            )
            if qty > 0:
                self.stop_price = bar.close - stop_dist
                self.tp_price = bar.close + self.atr_tp_mult * atr
                self.buy(context.symbol, round(qty, 6), order_type="MARKET")
'''


_PARAM_GRID: dict[StrategyFamily, list[dict[str, float | int]]] = {
    "regime_trend": [
        {"fast_ema": 8, "slow_ema": 21, "adx_min": 14.0, "atr_stop_mult": 1.6, "atr_tp_mult": 3.0},
        {"fast_ema": 10, "slow_ema": 28, "adx_min": 18.0, "atr_stop_mult": 1.8, "atr_tp_mult": 3.4},
        {"fast_ema": 5, "slow_ema": 15, "adx_min": 10.0, "atr_stop_mult": 1.4, "atr_tp_mult": 2.6},
        {"fast_ema": 12, "slow_ema": 34, "adx_min": 22.0, "atr_stop_mult": 2.0, "atr_tp_mult": 3.8},
    ],
    "volatility_mean_reversion": [
        {"lookback": 18, "z_entry": 1.4, "rsi_max": 42.0, "atr_stop_mult": 1.6, "tp_z": 0.4},
        {"lookback": 20, "z_entry": 1.75, "rsi_max": 38.0, "atr_stop_mult": 1.8, "tp_z": 0.25},
        {"lookback": 14, "z_entry": 1.15, "rsi_max": 46.0, "atr_stop_mult": 1.5, "tp_z": 0.5},
        {"lookback": 24, "z_entry": 2.0, "rsi_max": 34.0, "atr_stop_mult": 2.0, "tp_z": 0.1},
    ],
    "compression_breakout": [
        {"range_lookback": 10, "squeeze_ratio": 1.12, "atr_stop_mult": 1.5, "atr_tp_mult": 2.8},
        {"range_lookback": 14, "squeeze_ratio": 1.05, "atr_stop_mult": 1.7, "atr_tp_mult": 3.2},
        {"range_lookback": 8, "squeeze_ratio": 1.25, "atr_stop_mult": 1.4, "atr_tp_mult": 2.5},
        {"range_lookback": 20, "squeeze_ratio": 0.95, "atr_stop_mult": 1.9, "atr_tp_mult": 3.6},
    ],
    "multifactor_vol_target": [
        {
            "mom_short": 5,
            "mom_long": 18,
            "score_entry": 0.45,
            "atr_stop_mult": 1.6,
            "atr_tp_mult": 3.0,
        },
        {
            "mom_short": 8,
            "mom_long": 24,
            "score_entry": 0.65,
            "atr_stop_mult": 1.8,
            "atr_tp_mult": 3.4,
        },
        {
            "mom_short": 4,
            "mom_long": 14,
            "score_entry": 0.25,
            "atr_stop_mult": 1.4,
            "atr_tp_mult": 2.5,
        },
        {
            "mom_short": 10,
            "mom_long": 30,
            "score_entry": 0.85,
            "atr_stop_mult": 2.0,
            "atr_tp_mult": 3.8,
        },
    ],
}


def synthesize_candidates(
    *,
    symbol: str,
    prompt: str,
    family: str | None = None,
    risk_per_trade_pct: float = 1.0,
    relaxed: bool = False,
) -> list[StrategyCandidate]:
    """Generate AST-verified QuantLoom Strategy candidates for Walk-Forward Optimization."""
    resolved = infer_strategy_family(prompt, family)
    risk_frac = _clamp_risk_pct(risk_per_trade_pct)
    grid = list(_PARAM_GRID[resolved])
    if relaxed:
        # Favor higher signal sensitivity candidate first when user requests relaxation
        grid = [grid[2], grid[0], grid[1], grid[3]]

    candidates: list[StrategyCandidate] = []
    for idx, params in enumerate(grid, start=1):
        if resolved == "regime_trend":
            code = _render_regime_trend(symbol, risk_frac, params)
            label = (
                f"Regime Trend #{idx} "
                f"(EMA {params['fast_ema']}/{params['slow_ema']}, ADX>={params['adx_min']})"
            )
            rationale = "Combines EMA crossover with ADX filter and dynamic ATR trailing stops."
        elif resolved == "volatility_mean_reversion":
            code = _render_mean_reversion(symbol, risk_frac, params)
            label = f"Vol Mean Reversion #{idx} (LB {params['lookback']}, Z<=-{params['z_entry']})"
            rationale = "Enters statistically oversold pullbacks filtered by RSI with ATR stops."
        elif resolved == "compression_breakout":
            code = _render_compression_breakout(symbol, risk_frac, params)
            label = (
                f"Compression Breakout #{idx} "
                f"(Range {params['range_lookback']}, Sqz<={params['squeeze_ratio']})"
            )
            rationale = (
                "Captures expansion out of ATR squeezes confirmed above VWAP and range high."
            )
        else:
            code = _render_multifactor_vol_target(symbol, risk_frac, params)
            label = f"MultiFactor VolTarget #{idx} (Mom {params['mom_short']}/{params['mom_long']})"
            rationale = "Blends dual-horizon momentum normalized by realized volatility targeting."

        validate_strategy_ast(code)
        candidates.append(
            StrategyCandidate(
                family=resolved,
                name=label,
                params=params,
                code=code,
                rationale=rationale,
            )
        )
    return candidates
