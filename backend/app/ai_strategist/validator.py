"""4-Gate Anti-Overfitting Validation Pipeline."""

from __future__ import annotations

import asyncio
import builtins
import math
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import Literal

import numpy as np

from ..backtest.engine import _PERIODS_PER_YEAR, run_event_driven_backtest
from ..backtest.sandbox import ALLOWED_IMPORT_MODULES, validate_strategy_ast
from ..backtest.strategy import BarEvent, CurvePoint, Strategy, StrategyContext, TradeRecord
from ..market_data.base import OHLCVBar
from ..quant_math.dsr import compute_deflated_sharpe_ratio
from .synthesizer import StrategyCandidate

GateStatus = Literal["PASS", "FAIL"]
VerdictStatus = Literal["PAPER-READY", "REJECTED: OVERFIT / WEAK EDGE"]


@dataclass(frozen=True)
class WindowResult:
    window_index: int
    is_bars: int
    oos_bars: int
    selected_candidate: str
    is_return_pct: float
    oos_return_pct: float
    oos_trades: int
    oos_sharpe: float


@dataclass(frozen=True)
class GateCheck:
    gate_id: str
    label: str
    status: GateStatus
    observed: str
    threshold: str
    explanation: str


@dataclass(frozen=True)
class ValidationReport:
    verdict: VerdictStatus
    strategy_name: str
    strategy_family: str
    generation_mode: str
    code: str
    rationale: str
    oos_win_rate_pct: float
    oos_expectancy_usd: float
    oos_profit_factor: float
    oos_sharpe_ratio: float
    oos_sortino_ratio: float
    oos_max_drawdown_pct: float
    oos_total_return_pct: float
    oos_trade_count: int
    wfo_efficiency: float
    mc_drawdown_95_pct: float
    mc_drawdown_median_pct: float
    mc_probability_of_ruin_pct: float
    mc_median_return_pct: float
    windows: list[WindowResult]
    gates: list[GateCheck]
    suggestions: list[str]
    oos_deflated_sharpe_ratio: float = 0.0
    oos_dsr_passes_95: bool = False
    dsr_trials_evaluated: int = 1
    disclaimer: str = (
        "Historical and out-of-sample backtest metrics "
        "do not guarantee future live trading results."
    )


_SAFE_BUILTINS: dict[str, object] = {
    "abs": abs,
    "all": all,
    "any": any,
    "bool": bool,
    "dict": dict,
    "enumerate": enumerate,
    "float": float,
    "int": int,
    "isinstance": isinstance,
    "len": len,
    "list": list,
    "max": max,
    "min": min,
    "pow": pow,
    "range": range,
    "reversed": reversed,
    "round": round,
    "set": set,
    "sorted": sorted,
    "str": str,
    "sum": sum,
    "tuple": tuple,
    "zip": zip,
}


def _safe_import(
    name: str,
    globals_dict: dict[str, object] | None = None,
    locals_dict: dict[str, object] | None = None,
    fromlist: tuple[str, ...] = (),
    level: int = 0,
) -> object:
    if level != 0 or name not in ALLOWED_IMPORT_MODULES:
        raise ImportError(f"Blocked import '{name}' inside strategy validator.")
    return __import__(name, globals_dict, locals_dict, fromlist, level)


def compile_strategy_from_code(code: str) -> Strategy:
    """Compile AST-verified strategy source and return an instantiated Strategy subclass."""
    validate_strategy_ast(code)
    exec_builtins = dict(_SAFE_BUILTINS)
    exec_builtins["__build_class__"] = builtins.__build_class__
    exec_builtins["__import__"] = _safe_import
    namespace: dict[str, object] = {
        "__builtins__": exec_builtins,
        "__name__": "quantloom_validated_strategy",
    }
    compiled = compile(code, "<quantloom-ai-strategy>", "exec")
    exec(compiled, namespace, namespace)

    for obj in namespace.values():
        if isinstance(obj, type) and issubclass(obj, Strategy) and obj is not Strategy:
            return obj()
    raise ValueError("Validated strategy code does not define a Strategy subclass.")


class _WarmupStrategyProxy(Strategy):
    """Feeds historical warmup bars to indicators while suppressing order fills until OOS start."""

    def __init__(self, inner: Strategy, warmup_count: int) -> None:
        super().__init__()
        self._inner = inner
        self._warmup_count = warmup_count
        self._inner_ctx: StrategyContext | None = None

    def initialize(self, context: StrategyContext) -> None:
        self._inner_ctx = StrategyContext(
            symbol=context.symbol,
            timeframe=context.timeframe,
            initial_capital=context.initial_capital,
        )
        self._inner.bind_context(self._inner_ctx)
        self._inner.initialize(self._inner_ctx)

    def on_bar(self, context: StrategyContext, bar: BarEvent) -> None:
        assert self._inner_ctx is not None
        self._inner_ctx.cash = context.cash
        self._inner_ctx.positions = dict(context.positions)
        self._inner_ctx.avg_entry_prices = dict(context.avg_entry_prices)
        self._inner_ctx.history = list(context.history)
        self._inner_ctx._pending_orders.clear()

        self._inner.on_bar(self._inner_ctx, bar)

        if bar.index >= self._warmup_count:
            for order in self._inner_ctx._pending_orders:
                context.queue_order(
                    symbol=order.symbol,
                    side=order.side,
                    qty=order.qty,
                    order_type=order.order_type,
                    limit_price=order.limit_price,
                )


def _run_oos_with_warmup(
    *,
    code: str,
    full_bars: list[OHLCVBar],
    oos_start_idx: int,
    oos_end_idx: int,
    symbol: str,
    timeframe: str,
    initial_capital: float,
    slippage_bps: float,
    commission_model: str,
    commission_pct: float,
    warmup_bars: int = 40,
) -> tuple[list[TradeRecord], list[CurvePoint]]:
    """Run unseen OOS slice strictly after warmup bars from the IS window."""
    warm_start = max(0, oos_start_idx - warmup_bars)
    actual_warmup = oos_start_idx - warm_start
    slice_bars = full_bars[warm_start:oos_end_idx]
    strategy = _WarmupStrategyProxy(compile_strategy_from_code(code), actual_warmup)
    res = run_event_driven_backtest(
        strategy=strategy,
        bars=slice_bars,
        symbol=symbol,
        timeframe=timeframe,
        initial_capital=initial_capital,
        slippage_bps=slippage_bps,
        commission_model=commission_model,
        commission_pct=commission_pct,
    )
    oos_start_ts = full_bars[oos_start_idx].timestamp
    oos_trades = [t for t in res.trades if t.entry_time >= oos_start_ts]
    oos_curve = [pt for pt in res.equity_curve if pt.timestamp >= oos_start_ts]
    return oos_trades, oos_curve


def _periods_per_year(timeframe: str) -> float:
    return {
        "1m": 365.25 * 24 * 60,
        "5m": 365.25 * 24 * 12,
        "15m": 365.25 * 24 * 4,
        "1h": 365.25 * 24,
        "1d": 252.0,
    }.get(timeframe, 252.0)


def _compute_oos_metrics(
    *,
    window_curves: list[list[CurvePoint]],
    oos_trades: list[TradeRecord],
    initial_capital: float,
    timeframe: str,
) -> dict[str, float]:
    """Stitch disjoint OOS equity segments continuously and compute edge metrics."""
    stitched_values: list[float] = [initial_capital]
    prev_end_equity = initial_capital

    for curve in window_curves:
        if len(curve) < 2:
            continue
        base = curve[0].value if curve[0].value > 0 else initial_capital
        for pt in curve[1:]:
            scaled = prev_end_equity * (pt.value / base)
            stitched_values.append(scaled)
        prev_end_equity = stitched_values[-1]

    eq_arr = np.asarray(stitched_values, dtype=float)
    peak_arr = np.maximum.accumulate(eq_arr)
    dd_pct_arr = np.where(peak_arr > 1e-12, (peak_arr - eq_arr) / peak_arr * 100.0, 0.0)
    max_drawdown_pct = float(np.max(dd_pct_arr)) if len(dd_pct_arr) > 0 else 0.0

    final_equity = float(eq_arr[-1])
    total_return_pct = (
        (final_equity / initial_capital - 1.0) * 100.0 if initial_capital > 0 else 0.0
    )

    rets = np.diff(eq_arr) / np.where(eq_arr[:-1] > 1e-12, eq_arr[:-1], np.nan)
    rets = rets[np.isfinite(rets)]
    ppy = _periods_per_year(timeframe)

    if len(rets) > 1:
        mean_r = float(np.mean(rets))
        std_r = float(np.std(rets, ddof=1))
        sharpe = (mean_r / std_r * math.sqrt(ppy)) if std_r > 1e-12 else 0.0
        downside = np.minimum(rets, 0.0)
        down_rms = float(np.sqrt(np.mean(np.square(downside))))
        sortino = (mean_r / down_rms * math.sqrt(ppy)) if down_rms > 1e-12 else 0.0
    else:
        sharpe = 0.0
        sortino = 0.0

    trade_count = len(oos_trades)
    if trade_count > 0:
        wins = [t for t in oos_trades if t.net_pnl > 0]
        losses = [t for t in oos_trades if t.net_pnl <= 0]
        win_rate_pct = len(wins) / trade_count * 100.0
        avg_win = sum(t.net_pnl for t in wins) / len(wins) if wins else 0.0
        avg_loss = abs(sum(t.net_pnl for t in losses) / len(losses)) if losses else 0.0
        loss_rate = len(losses) / trade_count
        expectancy = (len(wins) / trade_count) * avg_win - loss_rate * avg_loss
        gross_profit = sum(t.net_pnl for t in wins)
        gross_loss = abs(sum(t.net_pnl for t in losses))
        profit_factor = (
            gross_profit / gross_loss
            if gross_loss > 1e-9
            else (gross_profit if gross_profit > 0 else 0.0)
        )
    else:
        win_rate_pct = 0.0
        expectancy = 0.0
        profit_factor = 0.0

    return {
        "win_rate_pct": round(win_rate_pct, 2),
        "expectancy_usd": round(expectancy, 2),
        "profit_factor": round(profit_factor, 4),
        "sharpe_ratio": round(sharpe, 4),
        "sortino_ratio": round(sortino, 4),
        "max_drawdown_pct": round(max_drawdown_pct, 4),
        "total_return_pct": round(total_return_pct, 4),
        "trade_count": float(trade_count),
    }


def _run_monte_carlo(
    *,
    oos_trades: list[TradeRecord],
    initial_capital: float,
    max_drawdown_cap_pct: float,
    iterations: int = 1000,
) -> tuple[float, float, float, float]:
    """Bootstrap resample stressed OOS trade outcomes 1,000 times for left-tail risk."""
    if not oos_trades:
        return 0.0, 0.0, 100.0, 0.0

    trade_impacts = np.asarray(
        [max(-0.95, t.net_pnl / max(initial_capital, 1.0)) for t in oos_trades],
        dtype=float,
    )
    n_trades = len(trade_impacts)
    rng = np.random.default_rng(seed=20260401)
    sampled_idx = rng.integers(0, n_trades, size=(iterations, n_trades))
    sampled_rets = trade_impacts[sampled_idx]

    equity_paths = initial_capital * np.cumprod(1.0 + sampled_rets, axis=1)
    equity_paths = np.column_stack([np.full(iterations, initial_capital), equity_paths])
    running_peaks = np.maximum.accumulate(equity_paths, axis=1)
    drawdowns = (
        (running_peaks - equity_paths) / np.where(running_peaks > 1e-9, running_peaks, 1.0) * 100.0
    )

    sim_max_dds = np.max(drawdowns, axis=1)
    sim_returns = (equity_paths[:, -1] / initial_capital - 1.0) * 100.0
    ruin_threshold = max(30.0, max_drawdown_cap_pct * 2.0)
    ruin_prob = float(np.mean(sim_max_dds >= ruin_threshold) * 100.0)

    return (
        round(float(np.percentile(sim_max_dds, 95)), 2),
        round(float(np.median(sim_max_dds)), 2),
        round(ruin_prob, 2),
        round(float(np.median(sim_returns)), 2),
    )


async def run_validation_pipeline(
    *,
    candidates: list[StrategyCandidate],
    bars: list[OHLCVBar],
    symbol: str,
    timeframe: str,
    generation_mode: str,
    initial_capital: float = 100000.0,
    base_slippage_bps: float = 5.0,
    commission_model: str = "binance_spot",
    commission_pct: float = 0.1,
    max_drawdown_cap_pct: float = 15.0,
    num_windows: int = 4,
    progress_callback: Callable[[str, int, str], Awaitable[None]] | None = None,
) -> ValidationReport:
    """Execute the strict 4-Gate Anti-Overfitting Pipeline against chronological OHLCV bars."""
    if len(bars) < 160:
        raise ValueError(
            f"Walk-Forward Validation requires at least 160 historical bars (received {len(bars)})."
        )

    async def notify(stage: str, pct: int, detail: str) -> None:
        if progress_callback is not None:
            await progress_callback(stage, pct, detail)

    k = max(4, num_windows)
    total_bars = len(bars)
    # Solve IS / (IS + OOS) = 0.70 with disjoint contiguous OOS windows covering tail of series
    oos_len = max(25, (total_bars * 3) // (7 + 3 * k))
    is_len = total_bars - k * oos_len
    if is_len < 60:
        is_len = max(60, int(total_bars * 0.40))
        oos_len = max(25, (total_bars - is_len) // k)

    await notify(
        "in_sample",
        18,
        f"Evaluating {len(candidates)} candidate(s) across {k} rolling 70/30 In-Sample windows...",
    )

    window_specs: list[tuple[int, int, int]] = []
    for w_idx in range(k):
        oos_start = is_len + w_idx * oos_len
        oos_end = total_bars if w_idx == k - 1 else min(total_bars, oos_start + oos_len)
        is_start = max(0, oos_start - is_len)
        if oos_end - oos_start >= 15 and oos_start - is_start >= 40:
            window_specs.append((is_start, oos_start, oos_end))

    if len(window_specs) < 4:
        raise ValueError("Insufficient bar span to construct 4 valid rolling 70/30 WFO windows.")

    def _evaluate_is_and_wfo() -> tuple[
        StrategyCandidate,
        list[WindowResult],
        list[tuple[int, int, StrategyCandidate]],
        float,
    ]:
        selected_per_window: list[tuple[int, int, StrategyCandidate]] = []
        win_summaries: list[WindowResult] = []
        is_per_bar_rates: list[float] = []
        candidate_wins: dict[str, int] = {c.name: 0 for c in candidates}

        for idx, (is_start, oos_start, oos_end) in enumerate(window_specs, start=1):
            is_slice = bars[is_start:oos_start]
            best_cand = candidates[0]
            best_score = -1e9
            best_is_ret = 0.0

            for cand in candidates:
                strat = compile_strategy_from_code(cand.code)
                is_res = run_event_driven_backtest(
                    strategy=strat,
                    bars=is_slice,
                    symbol=symbol,
                    timeframe=timeframe,
                    initial_capital=initial_capital,
                    slippage_bps=base_slippage_bps,
                    commission_model=commission_model,
                    commission_pct=commission_pct,
                )
                # Penalize zero-trade solutions during IS selection
                trade_bonus = min(is_res.metrics.total_trades, 30) * 0.05
                dd_penalty = max(0.0, is_res.metrics.max_drawdown_pct - max_drawdown_cap_pct) * 0.25
                score = is_res.metrics.sharpe_ratio + trade_bonus - dd_penalty
                if is_res.metrics.total_trades == 0:
                    score -= 100.0
                if score > best_score:
                    best_score = score
                    best_cand = cand
                    best_is_ret = is_res.metrics.total_return_pct

            candidate_wins[best_cand.name] = candidate_wins.get(best_cand.name, 0) + 1
            oos_trades_w, oos_curve_w = _run_oos_with_warmup(
                code=best_cand.code,
                full_bars=bars,
                oos_start_idx=oos_start,
                oos_end_idx=oos_end,
                symbol=symbol,
                timeframe=timeframe,
                initial_capital=initial_capital,
                slippage_bps=base_slippage_bps,
                commission_model=commission_model,
                commission_pct=commission_pct,
            )
            w_metrics = _compute_oos_metrics(
                window_curves=[oos_curve_w],
                oos_trades=oos_trades_w,
                initial_capital=initial_capital,
                timeframe=timeframe,
            )
            is_per_bar_rates.append(best_is_ret / max(len(is_slice), 1))
            win_summaries.append(
                WindowResult(
                    window_index=idx,
                    is_bars=len(is_slice),
                    oos_bars=oos_end - oos_start,
                    selected_candidate=best_cand.name,
                    is_return_pct=round(best_is_ret, 2),
                    oos_return_pct=round(w_metrics["total_return_pct"], 2),
                    oos_trades=int(w_metrics["trade_count"]),
                    oos_sharpe=round(w_metrics["sharpe_ratio"], 2),
                )
            )
            selected_per_window.append((oos_start, oos_end, best_cand))

        dominant_name = max(candidate_wins.items(), key=lambda item: item[1])[0]
        dominant = next(c for c in candidates if c.name == dominant_name)
        avg_is_per_bar = sum(is_per_bar_rates) / max(len(is_per_bar_rates), 1)
        return dominant, win_summaries, selected_per_window, avg_is_per_bar

    dominant_cand, win_summaries, selected_per_window, avg_is_per_bar = await asyncio.to_thread(
        _evaluate_is_and_wfo
    )

    await notify(
        "walk_forward_oos",
        48,
        f"Stitched {len(window_specs)} unseen Out-of-Sample windows for {dominant_cand.name}.",
    )

    # Gate 2: Stress test all OOS windows under 1.5x slippage + full commission schedule
    stressed_slippage = round(base_slippage_bps * 1.5, 2)
    await notify(
        "friction_stress",
        68,
        f"Running 1.5x slippage stress ({stressed_slippage:.1f} bps + {commission_model} fees)...",
    )

    def _run_stressed_oos() -> tuple[list[TradeRecord], list[list[CurvePoint]], float]:
        all_trades: list[TradeRecord] = []
        all_curves: list[list[CurvePoint]] = []
        oos_rates: list[float] = []
        for oos_start, oos_end, cand in selected_per_window:
            trades_w, curve_w = _run_oos_with_warmup(
                code=cand.code,
                full_bars=bars,
                oos_start_idx=oos_start,
                oos_end_idx=oos_end,
                symbol=symbol,
                timeframe=timeframe,
                initial_capital=initial_capital,
                slippage_bps=stressed_slippage,
                commission_model=commission_model,
                commission_pct=commission_pct,
            )
            all_trades.extend(trades_w)
            all_curves.append(curve_w)
            ret_w = (
                (curve_w[-1].value / curve_w[0].value - 1.0) * 100.0
                if len(curve_w) >= 2 and curve_w[0].value > 0
                else 0.0
            )
            oos_rates.append(ret_w / max(oos_end - oos_start, 1))
        avg_oos_per_bar = sum(oos_rates) / max(len(oos_rates), 1)
        return all_trades, all_curves, avg_oos_per_bar

    stressed_trades, stressed_curves, avg_oos_per_bar = await asyncio.to_thread(_run_stressed_oos)
    stressed_metrics = _compute_oos_metrics(
        window_curves=stressed_curves,
        oos_trades=stressed_trades,
        initial_capital=initial_capital,
        timeframe=timeframe,
    )

    if avg_is_per_bar > 1e-6:
        wfo_efficiency = round(max(0.0, avg_oos_per_bar / avg_is_per_bar), 3)
    elif avg_oos_per_bar > 0 and avg_is_per_bar <= 0:
        wfo_efficiency = 0.0
    else:
        wfo_efficiency = 0.0

    # Gate 3: Monte Carlo 1,000-iteration trade resampling
    await notify(
        "monte_carlo",
        86,
        f"Running 1,000 Monte Carlo bootstrap runs on {len(stressed_trades)} OOS trades...",
    )
    mc_dd95, mc_dd_med, mc_ruin, mc_med_ret = await asyncio.to_thread(
        _run_monte_carlo,
        oos_trades=stressed_trades,
        initial_capital=initial_capital,
        max_drawdown_cap_pct=max_drawdown_cap_pct,
        iterations=1000,
    )

    # Gate 4: Statistical Edge Scorecard (zero metric inflation)
    await notify("scorecard", 96, "Computing Statistical Edge Scorecard thresholds...")

    win_rate = stressed_metrics["win_rate_pct"]
    expectancy = stressed_metrics["expectancy_usd"]
    pf = stressed_metrics["profit_factor"]
    sharpe = stressed_metrics["sharpe_ratio"]
    sortino = stressed_metrics["sortino_ratio"]
    max_dd = stressed_metrics["max_drawdown_pct"]
    oos_count = int(stressed_metrics["trade_count"])

    oos_returns_list: list[float] = []
    for curve in stressed_curves:
        if len(curve) >= 2:
            for j in range(1, len(curve)):
                prev_v = float(curve[j - 1].value)
                cur_v = float(curve[j].value)
                if prev_v > 0:
                    oos_returns_list.append((cur_v - prev_v) / prev_v)

    n_trials = max(1, len(candidates))
    dsr_res = compute_deflated_sharpe_ratio(
        oos_returns_list,
        n_trials=n_trials,
        periods_per_year=_PERIODS_PER_YEAR.get(timeframe, 252.0),
    )

    edge_ok = win_rate >= 51.0 or (expectancy > 0.0 and pf >= 1.35)
    sharpe_ok = sharpe >= 1.25
    sample_ok = oos_count >= 50
    wfo_ok = wfo_efficiency >= 0.50
    dd_ok = max_dd <= max_drawdown_cap_pct

    gates: list[GateCheck] = [
        GateCheck(
            gate_id="edge_expectancy",
            label="Win Rate >= 51% or Positive Expectancy (PF >= 1.35)",
            status="PASS" if edge_ok else "FAIL",
            observed=f"Win {win_rate:.1f}% | Exp ${expectancy:.2f} | PF {pf:.2f}",
            threshold="Win >= 51% OR (Exp > $0 & PF >= 1.35)",
            explanation=(
                "Out-of-sample stressed expectancy and payoff asymmetry remain positive."
                if edge_ok
                else "Win rate is under 51% and friction erodes Profit Factor below 1.35."
            ),
        ),
        GateCheck(
            gate_id="oos_sharpe",
            label="OOS Annualized Sharpe Ratio & Deflated Sharpe (DSR)",
            status="PASS" if sharpe_ok else "FAIL",
            observed=f"{sharpe:.2f} (DSR {dsr_res.deflated_sharpe_ratio:.1%})",
            threshold=">= 1.25 (DSR >= 95% recommended)",
            explanation=(
                "Risk-adjusted OOS return clears the 1.25 institutional Sharpe hurdle "
                f"(DSR={dsr_res.deflated_sharpe_ratio:.1%} across {n_trials} trials)."
                if sharpe_ok
                else f"Observed OOS Sharpe ({sharpe:.2f}) trails the 1.25 volatility threshold."
            ),
        ),
        GateCheck(
            gate_id="sample_size",
            label="Minimum OOS Trade Sample",
            status="PASS" if sample_ok else "FAIL",
            observed=f"{oos_count} trades",
            threshold=">= 50 trades",
            explanation=(
                "OOS trade count gives adequate statistical confidence against small-sample luck."
                if sample_ok
                else f"Only {oos_count} OOS trades fired across 4 windows (< 50 trade hurdle)."
            ),
        ),
        GateCheck(
            gate_id="wfo_efficiency",
            label="Walk-Forward Efficiency (OOS vs IS)",
            status="PASS" if wfo_ok else "FAIL",
            observed=f"{wfo_efficiency:.2f}",
            threshold=">= 0.50",
            explanation=(
                "Strategy retains >= 50% of its In-Sample per-bar alpha on unseen OOS windows."
                if wfo_ok
                else f"WFO Efficiency ({wfo_efficiency:.2f}) < 0.50, signaling IS-to-OOS decay."
            ),
        ),
        GateCheck(
            gate_id="max_drawdown",
            label="Stressed OOS Max Drawdown Cap",
            status="PASS" if dd_ok else "FAIL",
            observed=f"-{max_dd:.2f}% (MC 95%: -{mc_dd95:.2f}%)",
            threshold=f"<= {max_drawdown_cap_pct:.1f}%",
            explanation=(
                "OOS drawdown stays inside the user risk cap under 1.5x stressed friction."
                if dd_ok
                else f"Drawdown (-{max_dd:.2f}%) breached the {max_drawdown_cap_pct:.1f}% limit."
            ),
        ),
    ]

    all_passed = all(g.status == "PASS" for g in gates)
    verdict: VerdictStatus = "PAPER-READY" if all_passed else "REJECTED: OVERFIT / WEAK EDGE"

    suggestions: list[str] = []
    if not sample_ok:
        suggestions.append(
            "Increase sample density via 15m/5m timeframe or Relaxed Entry Thresholds."
        )
    if not edge_ok or not sharpe_ok:
        suggestions.append(
            "Try Regime-Filtered Trend or Compression Breakout to reduce whipsaw friction."
        )
    if not wfo_ok:
        suggestions.append(
            "IS alpha decayed OOS; smooth EMA lookbacks or add an ADX/volatility filter."
        )
    if not dd_ok:
        suggestions.append("Lower Risk per Trade % (e.g. 0.5%) or tighten ATR stop-loss multiple.")
    if not dsr_res.passes_95_threshold:
        suggestions.append(
            f"Selection bias warning: Deflated Sharpe Ratio is "
            f"{dsr_res.deflated_sharpe_ratio:.1%} (< 95.0% confidence across {n_trials} trials)."
        )

    await notify("complete", 100, f"Validation completed: {verdict}")

    return ValidationReport(
        verdict=verdict,
        strategy_name=dominant_cand.name,
        strategy_family=dominant_cand.family,
        generation_mode=generation_mode,
        code=dominant_cand.code,
        rationale=dominant_cand.rationale,
        oos_win_rate_pct=win_rate,
        oos_expectancy_usd=expectancy,
        oos_profit_factor=pf,
        oos_sharpe_ratio=sharpe,
        oos_sortino_ratio=sortino,
        oos_max_drawdown_pct=max_dd,
        oos_total_return_pct=stressed_metrics["total_return_pct"],
        oos_trade_count=oos_count,
        wfo_efficiency=wfo_efficiency,
        mc_drawdown_95_pct=mc_dd95,
        mc_drawdown_median_pct=mc_dd_med,
        mc_probability_of_ruin_pct=mc_ruin,
        mc_median_return_pct=mc_med_ret,
        windows=win_summaries,
        gates=gates,
        suggestions=suggestions,
        oos_deflated_sharpe_ratio=dsr_res.deflated_sharpe_ratio,
        oos_dsr_passes_95=dsr_res.passes_95_threshold,
        dsr_trials_evaluated=n_trials,
    )
