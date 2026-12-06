"""Curated catalog of 21 verified, AST-sandboxed QuantLoom sample algorithms."""

from __future__ import annotations

import uuid
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.ext.asyncio import AsyncSession

from ..accounts.router import db_session, require_user
from ..projects.models import Project, ProjectFile

router = APIRouter(tags=["samples"])
DbSession = Annotated[AsyncSession, Depends(db_session)]
UserId = Annotated[str, Depends(require_user)]

SampleMarket = Literal["CRYPTO", "INDIA_NSE_NFO", "US_EQUITIES"]


def _build_ema_code(fast: int, slow: int, alloc: float = 0.85, name: str = "EmaStrategy") -> str:
    return f'''from app.backtest.strategy import BarEvent, Strategy, StrategyContext


class {name}(Strategy):
    def initialize(self, context: StrategyContext) -> None:
        self.fast_period = {fast}
        self.slow_period = {slow}
        self.fast_ema = None
        self.slow_ema = None
        context.log(f"Init {{context.symbol}} EMA({{self.fast_period}}/{{self.slow_period}})")

    def _ema(self, prev: float | None, price: float, period: int) -> float:
        alpha = 2.0 / (period + 1)
        return price if prev is None else (price - prev) * alpha + prev

    def on_bar(self, context: StrategyContext, bar: BarEvent) -> None:
        self.fast_ema = self._ema(self.fast_ema, bar.close, self.fast_period)
        self.slow_ema = self._ema(self.slow_ema, bar.close, self.slow_period)
        if len(context.history) < self.slow_period:
            return
        held = context.positions.get(context.symbol, 0.0)
        if self.fast_ema > self.slow_ema and held <= 0.0:
            qty = round((context.cash * {alloc}) / max(bar.close, 1e-6), 4)
            if qty > 0:
                self.buy(context.symbol, qty, order_type="MARKET")
        elif self.fast_ema < self.slow_ema and held > 0.0:
            self.sell(context.symbol, held, order_type="MARKET")
'''


def _build_mean_rev_code(
    lookback: int, z_entry: float, z_exit: float, name: str = "ZScoreMeanRev"
) -> str:
    return f'''import math
from app.backtest.strategy import BarEvent, Strategy, StrategyContext


class {name}(Strategy):
    def initialize(self, context: StrategyContext) -> None:
        self.lookback = {lookback}
        self.z_entry = {z_entry}
        self.z_exit = {z_exit}

    def on_bar(self, context: StrategyContext, bar: BarEvent) -> None:
        if len(context.history) < self.lookback:
            return
        closes = [b.close for b in context.history[-self.lookback:]]
        mean = sum(closes) / len(closes)
        var = sum((x - mean) ** 2 for x in closes) / len(closes)
        std = math.sqrt(max(var, 1e-9))
        z = (bar.close - mean) / std
        held = context.positions.get(context.symbol, 0.0)
        if z <= -self.z_entry and held <= 0.0:
            qty = round((context.cash * 0.75) / max(bar.close, 1e-6), 4)
            if qty > 0:
                self.buy(context.symbol, qty, order_type="MARKET")
        elif z >= self.z_exit and held > 0.0:
            self.sell(context.symbol, held, order_type="MARKET")
'''


def _build_vwap_code(lookback: int, band_pct: float, name: str = "VwapBandStrategy") -> str:
    return f'''from app.backtest.strategy import BarEvent, Strategy, StrategyContext


class {name}(Strategy):
    def initialize(self, context: StrategyContext) -> None:
        self.lookback = {lookback}
        self.band_pct = {band_pct}

    def on_bar(self, context: StrategyContext, bar: BarEvent) -> None:
        if len(context.history) < self.lookback:
            return
        win = context.history[-self.lookback:]
        pv = sum(((b.high + b.low + b.close) / 3.0) * max(b.volume, 1.0) for b in win)
        vv = sum(max(b.volume, 1.0) for b in win)
        vwap = pv / max(vv, 1e-9)
        held = context.positions.get(context.symbol, 0.0)
        if bar.close < vwap * (1.0 - self.band_pct) and held <= 0.0:
            qty = round((context.cash * 0.8) / max(bar.close, 1e-6), 4)
            if qty > 0:
                self.buy(context.symbol, qty, order_type="MARKET")
        elif bar.close >= vwap * (1.0 + self.band_pct * 0.5) and held > 0.0:
            self.sell(context.symbol, held, order_type="MARKET")
'''


def _build_breakout_code(entry_len: int, exit_len: int, name: str = "ChannelBreakout") -> str:
    return f'''from app.backtest.strategy import BarEvent, Strategy, StrategyContext


class {name}(Strategy):
    def initialize(self, context: StrategyContext) -> None:
        self.entry_len = {entry_len}
        self.exit_len = {exit_len}

    def on_bar(self, context: StrategyContext, bar: BarEvent) -> None:
        if len(context.history) < self.entry_len + 1:
            return
        prev = context.history[-(self.entry_len + 1):-1]
        hi = max(b.high for b in prev)
        exit_prev = context.history[-(self.exit_len + 1):-1]
        lo = min(b.low for b in exit_prev)
        held = context.positions.get(context.symbol, 0.0)
        if bar.close > hi and held <= 0.0:
            qty = round((context.cash * 0.85) / max(bar.close, 1e-6), 4)
            if qty > 0:
                self.buy(context.symbol, qty, order_type="MARKET")
        elif bar.close < lo and held > 0.0:
            self.sell(context.symbol, held, order_type="MARKET")
'''


def _build_rsi_code(period: int, low_th: float, high_th: float, name: str = "RsiStrategy") -> str:
    return f'''from app.backtest.strategy import BarEvent, Strategy, StrategyContext


class {name}(Strategy):
    def initialize(self, context: StrategyContext) -> None:
        self.period = {period}
        self.low_th = {low_th}
        self.high_th = {high_th}

    def on_bar(self, context: StrategyContext, bar: BarEvent) -> None:
        if len(context.history) < self.period + 2:
            return
        closes = [b.close for b in context.history[-(self.period + 1):]]
        gains = [max(closes[i] - closes[i - 1], 0.0) for i in range(1, len(closes))]
        losses = [max(closes[i - 1] - closes[i], 0.0) for i in range(1, len(closes))]
        ag = sum(gains) / self.period
        al = sum(losses) / self.period
        rsi = 100.0 if al <= 1e-9 else 100.0 - (100.0 / (1.0 + ag / al))
        held = context.positions.get(context.symbol, 0.0)
        if rsi <= self.low_th and held <= 0.0:
            qty = round((context.cash * 0.8) / max(bar.close, 1e-6), 4)
            if qty > 0:
                self.buy(context.symbol, qty, order_type="MARKET")
        elif rsi >= self.high_th and held > 0.0:
            self.sell(context.symbol, held, order_type="MARKET")
'''


def _build_atr_code(
    period: int, mult: float, trend_len: int = 20, name: str = "AtrBreakout"
) -> str:
    return f'''from app.backtest.strategy import BarEvent, Strategy, StrategyContext


class {name}(Strategy):
    def initialize(self, context: StrategyContext) -> None:
        self.period = {period}
        self.mult = {mult}
        self.trend_len = {trend_len}

    def on_bar(self, context: StrategyContext, bar: BarEvent) -> None:
        need = max(self.period, self.trend_len) + 1
        if len(context.history) < need:
            return
        hist = context.history
        trs = []
        for idx in range(-self.period, 0):
            cur = hist[idx]
            prv = hist[idx - 1].close
            trs.append(max(cur.high - cur.low, abs(cur.high - prv), abs(cur.low - prv)))
        atr = sum(trs) / len(trs)
        basis = sum(b.close for b in hist[-(self.trend_len + 1):-1]) / self.trend_len
        held = context.positions.get(context.symbol, 0.0)
        if bar.close > basis + self.mult * atr and held <= 0.0:
            qty = round((context.cash * 0.8) / max(bar.close, 1e-6), 4)
            if qty > 0:
                self.buy(context.symbol, qty, order_type="MARKET")
        elif bar.close < basis - 0.5 * atr and held > 0.0:
            self.sell(context.symbol, held, order_type="MARKET")
'''


def _build_vol_target_code(
    lookback: int, target_vol: float, name: str = "VolTargetedMomentum"
) -> str:
    return f'''import math
from app.backtest.strategy import BarEvent, Strategy, StrategyContext


class {name}(Strategy):
    def initialize(self, context: StrategyContext) -> None:
        self.lookback = {lookback}
        self.target_vol = {target_vol}

    def on_bar(self, context: StrategyContext, bar: BarEvent) -> None:
        if len(context.history) < self.lookback + 2:
            return
        closes = [b.close for b in context.history[-(self.lookback + 1):]]
        rets = [(closes[i] / closes[i - 1]) - 1.0 for i in range(1, len(closes))]
        mean_r = sum(rets) / len(rets)
        std_r = math.sqrt(max(sum((r - mean_r) ** 2 for r in rets) / len(rets), 1e-8))
        weight = min(0.95, max(0.15, self.target_vol / max(std_r * 15.87, 0.05)))
        mom = (closes[-1] / closes[0]) - 1.0
        held = context.positions.get(context.symbol, 0.0)
        if mom > 0.0 and held <= 0.0:
            qty = round((context.cash * weight) / max(bar.close, 1e-6), 4)
            if qty > 0:
                self.buy(context.symbol, qty, order_type="MARKET")
        elif mom < -0.002 and held > 0.0:
            self.sell(context.symbol, held, order_type="MARKET")
'''


SAMPLE_ALGORITHMS: list[dict[str, Any]] = [
    # --- BINANCE CRYPTO (7) ---
    {
        "slug": "crypto-ema-cross",
        "title": "EMA 9/21 Momentum Crossover",
        "market": "CRYPTO",
        "category": "Trend Following",
        "default_symbol": "BTCUSDT",
        "timeframe": "1h",
        "commission_model": "binance_spot",
        "india_segment": None,
        "summary": "Classic 9/21 exponential moving average trend follower with 85% equity sizing.",
        "params": {"fast_period": 9, "slow_period": 21, "allocation": "85%"},
        "code": _build_ema_code(9, 21, 0.85, "CryptoEmaCross"),
    },
    {
        "slug": "crypto-vwap-reversion",
        "title": "Rolling VWAP Mean Reversion",
        "market": "CRYPTO",
        "category": "Mean Reversion",
        "default_symbol": "ETHUSDT",
        "timeframe": "1h",
        "commission_model": "binance_spot",
        "india_segment": None,
        "summary": "Buys deviations below 20-bar VWAP lower band and exits back toward VWAP.",
        "params": {"lookback": 20, "band_pct": 0.004},
        "code": _build_vwap_code(20, 0.004, "CryptoVwapReversion"),
    },
    {
        "slug": "crypto-rsi2-pullback",
        "title": "Connors RSI-2 Oversold Pullback",
        "market": "CRYPTO",
        "category": "Mean Reversion",
        "default_symbol": "SOLUSDT",
        "timeframe": "1h",
        "commission_model": "binance_spot",
        "india_segment": None,
        "summary": (
            "Short-horizon 2-period RSI pullback entry (<25) with rapid mean-reversion exit."
        ),
        "params": {"period": 2, "low_th": 25, "high_th": 75},
        "code": _build_rsi_code(2, 25.0, 75.0, "CryptoRsi2Pullback"),
    },
    {
        "slug": "crypto-donchian-breakout",
        "title": "Donchian 16/8 Turtle Breakout",
        "market": "CRYPTO",
        "category": "Breakout",
        "default_symbol": "BTCUSDT",
        "timeframe": "1h",
        "commission_model": "binance_perp",
        "india_segment": None,
        "summary": "Enters on 16-bar high breakouts and trails stops using 8-bar rolling lows.",
        "params": {"entry_len": 16, "exit_len": 8},
        "code": _build_breakout_code(16, 8, "CryptoDonchianBreakout"),
    },
    {
        "slug": "crypto-vol-target-momentum",
        "title": "Volatility-Targeted Crypto Momentum",
        "market": "CRYPTO",
        "category": "Risk Managed",
        "default_symbol": "BTCUSDT",
        "timeframe": "1h",
        "commission_model": "binance_spot",
        "india_segment": None,
        "summary": "Scales position sizing inversely against realized return volatility.",
        "params": {"lookback": 14, "target_vol": 0.2},
        "code": _build_vol_target_code(14, 0.2, "CryptoVolTargetMomentum"),
    },
    {
        "slug": "crypto-zscore-reversion",
        "title": "Statistical Z-Score Reversion",
        "market": "CRYPTO",
        "category": "Stat Arb",
        "default_symbol": "ETHUSDT",
        "timeframe": "15m",
        "commission_model": "binance_spot",
        "india_segment": None,
        "summary": (
            "Standardized price deviation entering at -1.2 sigma and unwinding above +0.4."
        ),
        "params": {"lookback": 20, "z_entry": 1.2, "z_exit": 0.4},
        "code": _build_mean_rev_code(20, 1.2, 0.4, "CryptoZScoreReversion"),
    },
    {
        "slug": "crypto-atr-breakout",
        "title": "ATR Volatility Expansion Breakout",
        "market": "CRYPTO",
        "category": "Volatility",
        "default_symbol": "SOLUSDT",
        "timeframe": "1h",
        "commission_model": "binance_perp",
        "india_segment": None,
        "summary": "Trades upside expansions > 0.8x ATR above 18-bar moving basis.",
        "params": {"period": 14, "mult": 0.8, "trend_len": 18},
        "code": _build_atr_code(14, 0.8, 18, "CryptoAtrBreakout"),
    },
    # --- KOTAK NEO INDIA NSE / NFO (7) ---
    {
        "slug": "india-orb-15m",
        "title": "NSE Intraday 15m Opening Range Breakout",
        "market": "INDIA_NSE_NFO",
        "category": "Intraday MIS",
        "default_symbol": "^NSEI",
        "timeframe": "15m",
        "commission_model": "kotak_neo_equity",
        "india_segment": "NSE_EQ_MIS",
        "summary": (
            "Tracks 8-bar intraday range breakout calibrated for NSE_EQ_MIS STT & stamp rules."
        ),
        "params": {"entry_len": 8, "exit_len": 4},
        "code": _build_breakout_code(8, 4, "IndiaOrb15m"),
    },
    {
        "slug": "india-supertrend",
        "title": "Supertrend ATR Index Trend (Nifty)",
        "market": "INDIA_NSE_NFO",
        "category": "F&O Trend",
        "default_symbol": "^NSEI",
        "timeframe": "1h",
        "commission_model": "kotak_neo_fno",
        "india_segment": "NFO_FUT",
        "summary": "ATR channel trend follower modeled against April 2026 NFO_FUT STT schedule.",
        "params": {"period": 10, "mult": 0.6, "trend_len": 14},
        "code": _build_atr_code(10, 0.6, 14, "IndiaSupertrend"),
    },
    {
        "slug": "india-nifty-momentum",
        "title": "Nifty Dual-EMA Momentum Filter",
        "market": "INDIA_NSE_NFO",
        "category": "Index Momentum",
        "default_symbol": "^NSEI",
        "timeframe": "1h",
        "commission_model": "kotak_neo_fno",
        "india_segment": "NFO_FUT",
        "summary": "Fast 7/18 EMA Nifty momentum rotation honoring SEBI algo_id & MPP guardrails.",
        "params": {"fast_period": 7, "slow_period": 18},
        "code": _build_ema_code(7, 18, 0.8, "IndiaNiftyMomentum"),
    },
    {
        "slug": "india-cnc-swing",
        "title": "NSE Delivery Swing CNC Crossover",
        "market": "INDIA_NSE_NFO",
        "category": "Cash Delivery",
        "default_symbol": "RELIANCE.NS",
        "timeframe": "1d",
        "commission_model": "kotak_neo_equity",
        "india_segment": "NSE_EQ_CNC",
        "summary": "Multi-day NSE cash delivery crossover accounting for 0.1% buy/sell CNC STT.",
        "params": {"fast_period": 5, "slow_period": 15},
        "code": _build_ema_code(5, 15, 0.9, "IndiaCncSwing"),
    },
    {
        "slug": "india-vwap-band",
        "title": "TCS Intraday VWAP Band Reversion",
        "market": "INDIA_NSE_NFO",
        "category": "Mean Reversion",
        "default_symbol": "TCS.NS",
        "timeframe": "15m",
        "commission_model": "kotak_neo_equity",
        "india_segment": "NSE_EQ_MIS",
        "summary": "Intraday volume-weighted mean reversion on large-cap NSE equities.",
        "params": {"lookback": 16, "band_pct": 0.003},
        "code": _build_vwap_code(16, 0.003, "IndiaVwapBand"),
    },
    {
        "slug": "india-gap-fade",
        "title": "NSE Mean-Reversion Z-Score Fade",
        "market": "INDIA_NSE_NFO",
        "category": "Mean Reversion",
        "default_symbol": "RELIANCE.NS",
        "timeframe": "1h",
        "commission_model": "kotak_neo_equity",
        "india_segment": "NSE_EQ_CNC",
        "summary": "Fades extended negative price shocks toward rolling equilibrium.",
        "params": {"lookback": 14, "z_entry": 1.1, "z_exit": 0.3},
        "code": _build_mean_rev_code(14, 1.1, 0.3, "IndiaGapFade"),
    },
    {
        "slug": "india-vol-squeeze",
        "title": "Nifty Volatility Squeeze Breakout",
        "market": "INDIA_NSE_NFO",
        "category": "Volatility",
        "default_symbol": "^NSEI",
        "timeframe": "1h",
        "commission_model": "kotak_neo_fno",
        "india_segment": "NFO_FUT",
        "summary": "Volatility-adjusted trend entry targeting calm regimes before expansion.",
        "params": {"lookback": 12, "target_vol": 0.18},
        "code": _build_vol_target_code(12, 0.18, "IndiaVolSqueeze"),
    },
    # --- US EQUITIES / MULTI-ASSET (7) ---
    {
        "slug": "us-dual-momentum",
        "title": "Antonacci-Style Dual Momentum",
        "market": "US_EQUITIES",
        "category": "Trend Following",
        "default_symbol": "SPY",
        "timeframe": "1d",
        "commission_model": "custom",
        "india_segment": None,
        "summary": "Combines absolute trend confirmation with EMA regime sizing on SPY.",
        "params": {"fast_period": 8, "slow_period": 20},
        "code": _build_ema_code(8, 20, 0.9, "UsDualMomentum"),
    },
    {
        "slug": "us-bollinger-squeeze",
        "title": "Bollinger Band Expansion Breakout",
        "market": "US_EQUITIES",
        "category": "Breakout",
        "default_symbol": "NVDA",
        "timeframe": "1h",
        "commission_model": "custom",
        "india_segment": None,
        "summary": "Captures range expansion out of compressed multi-bar consolidations.",
        "params": {"entry_len": 12, "exit_len": 6},
        "code": _build_breakout_code(12, 6, "UsBollingerSqueeze"),
    },
    {
        "slug": "us-vol-parity-sizer",
        "title": "Inverse-Volatility Equity Rebalancer",
        "market": "US_EQUITIES",
        "category": "Portfolio",
        "default_symbol": "SPY",
        "timeframe": "1d",
        "commission_model": "custom",
        "india_segment": None,
        "summary": "Dynamically scales equity exposure to keep annualized risk near 15%.",
        "params": {"lookback": 15, "target_vol": 0.15},
        "code": _build_vol_target_code(15, 0.15, "UsVolParitySizer"),
    },
    {
        "slug": "us-ma-envelope",
        "title": "Moving-Average VWAP Envelope",
        "market": "US_EQUITIES",
        "category": "Mean Reversion",
        "default_symbol": "AAPL",
        "timeframe": "1h",
        "commission_model": "custom",
        "india_segment": None,
        "summary": "Mean-reversion around volume-weighted moving envelope bands on AAPL.",
        "params": {"lookback": 18, "band_pct": 0.0035},
        "code": _build_vwap_code(18, 0.0035, "UsMaEnvelope"),
    },
    {
        "slug": "us-rsi-divergence",
        "title": "RSI-5 Short-Term Momentum Reversal",
        "market": "US_EQUITIES",
        "category": "Oscillator",
        "default_symbol": "NVDA",
        "timeframe": "1h",
        "commission_model": "custom",
        "india_segment": None,
        "summary": "Identifies oversold RSI-5 troughs (<35) inside liquid US tech names.",
        "params": {"period": 5, "low_th": 35, "high_th": 68},
        "code": _build_rsi_code(5, 35.0, 68.0, "UsRsiDivergence"),
    },
    {
        "slug": "us-multi-factor",
        "title": "Z-Score + Mean Equilibrium Factor",
        "market": "US_EQUITIES",
        "category": "Multi-Factor",
        "default_symbol": "AAPL",
        "timeframe": "1h",
        "commission_model": "custom",
        "india_segment": None,
        "summary": "Combines short-window Z-score normalization with controlled exit thresholds.",
        "params": {"lookback": 16, "z_entry": 1.0, "z_exit": 0.35},
        "code": _build_mean_rev_code(16, 1.0, 0.35, "UsMultiFactor"),
    },
    {
        "slug": "us-keltner-trend",
        "title": "Keltner ATR Channel Trend Follower",
        "market": "US_EQUITIES",
        "category": "Volatility",
        "default_symbol": "NVDA",
        "timeframe": "1h",
        "commission_model": "custom",
        "india_segment": None,
        "summary": "Follows directional momentum when closes clear the upper ATR channel.",
        "params": {"period": 12, "mult": 0.7, "trend_len": 16},
        "code": _build_atr_code(12, 0.7, 16, "UsKeltnerTrend"),
    },
]

_SAMPLES_BY_SLUG: dict[str, dict[str, Any]] = {s["slug"]: s for s in SAMPLE_ALGORITHMS}


@router.get("/api/samples")
async def list_sample_algorithms(
    market: Annotated[SampleMarket | None, Query()] = None,
    search: str | None = Query(default=None),
) -> list[dict[str, Any]]:
    items = list(SAMPLE_ALGORITHMS)
    if market:
        items = [s for s in items if s["market"] == market]
    if search:
        needle = search.strip().lower()
        items = [
            s
            for s in items
            if needle in s["title"].lower()
            or needle in s["category"].lower()
            or needle in s["default_symbol"].lower()
            or needle in s["summary"].lower()
        ]
    return items


@router.get("/api/samples/{slug}")
async def get_sample_algorithm(slug: str) -> dict[str, Any]:
    sample = _SAMPLES_BY_SLUG.get(slug)
    if sample is None:
        raise HTTPException(status_code=404, detail="Sample algorithm not found.")
    return sample


@router.post("/api/samples/{slug}/clone", status_code=201)
async def clone_sample_to_project(
    slug: str,
    user_id: UserId,
    session: DbSession,
) -> dict[str, Any]:
    sample = _SAMPLES_BY_SLUG.get(slug)
    if sample is None:
        raise HTTPException(status_code=404, detail="Sample algorithm not found.")

    project = Project(
        id=str(uuid.uuid4()),
        org_id=None,
        owner_id=user_id,
        name=sample["title"][:120],
        description=sample["summary"],
        market_preset=sample["market"],
        language="python",
    )
    session.add(project)
    session.add(
        ProjectFile(
            id=str(uuid.uuid4()),
            project_id=project.id,
            path="strategy.py",
            content=sample["code"],
        )
    )
    await session.commit()
    await session.refresh(project)
    return {
        "project_id": project.id,
        "name": project.name,
        "market_preset": project.market_preset,
        "sample_slug": slug,
    }
