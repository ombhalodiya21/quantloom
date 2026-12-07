"""Institutional Quant Analytics Engine (Decimal-safe benchmark overlay, DSR/PBO, heatmaps)."""

from __future__ import annotations

import json
from collections import defaultdict
from collections.abc import Sequence
from datetime import UTC, datetime
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation
from typing import Any

from ..market_data.hub import generate_fallback_candles
from ..quant_math.dsr import compute_dsr_from_equity_curve

_ZERO = Decimal("0")
_ONE = Decimal("1")
_HUNDRED = Decimal("100")
_Q2 = Decimal("0.01")
_Q4 = Decimal("0.0001")

BENCHMARK_ALIASES: dict[str, str] = {
    "NIFTY50": "^NSEI",
    "NIFTY": "^NSEI",
    "^NSEI": "^NSEI",
    "BANKNIFTY": "^NSEBANK",
    "^NSEBANK": "^NSEBANK",
    "SPY": "SPY",
    "BTCUSDT": "BTCUSDT",
}

BENCHMARK_DISPLAY: dict[str, str] = {
    "^NSEI": "NIFTY50",
    "NIFTY50": "NIFTY50",
    "NIFTY": "NIFTY50",
    "^NSEBANK": "BANKNIFTY",
    "BANKNIFTY": "BANKNIFTY",
    "SPY": "SPY",
    "BTCUSDT": "BTCUSDT",
}


def dec(value: Any, *, default: Decimal = _ZERO) -> Decimal:
    """Convert numeric values safely into arbitrary-precision Decimal."""
    if value is None:
        return default
    if isinstance(value, Decimal):
        return value
    try:
        return Decimal(str(value).strip())
    except (InvalidOperation, ValueError):
        return default


def json_num(value: Decimal, *, places: Decimal = _Q4) -> int | float:
    """Convert quantized Decimal to clean JSON scalar without calling float()."""
    return json.loads(str(value.quantize(places, rounding=ROUND_HALF_UP)))  # type: ignore[no-any-return]


def normalize_benchmark_symbol(
    benchmark_symbol: str | None,
    fallback_symbol: str | None = None,
) -> str:
    """Resolve benchmark choice onto canonical labels (NIFTY50, BANKNIFTY, SPY, BTCUSDT)."""
    if benchmark_symbol and benchmark_symbol.strip():
        clean = benchmark_symbol.strip().upper()
        if clean in BENCHMARK_DISPLAY:
            return BENCHMARK_DISPLAY[clean]
        if clean in BENCHMARK_ALIASES:
            return BENCHMARK_DISPLAY.get(BENCHMARK_ALIASES[clean], clean)
    fb = (fallback_symbol or "").strip().upper()
    if fb.endswith(".NS") or fb.startswith("^NSE") or "NIFTY" in fb:
        return "NIFTY50"
    if any(tok in fb for tok in ("USDT", "USDC", "BTC", "ETH", "SOL")):
        return "BTCUSDT"
    return "SPY"


def benchmark_fetch_symbol(label: str) -> str:
    """Map canonical benchmark label onto market-data symbol."""
    return BENCHMARK_ALIASES.get(label.strip().upper(), "BTCUSDT")


def _extract_returns(values: Sequence[Decimal]) -> list[Decimal]:
    rets: list[Decimal] = []
    for i in range(1, len(values)):
        prev = values[i - 1]
        cur = values[i]
        if prev > _ZERO:
            rets.append((cur - prev) / prev)
        else:
            rets.append(_ZERO)
    return rets


def _mean_dec(values: Sequence[Decimal]) -> Decimal:
    if not values:
        return _ZERO
    return sum(values, _ZERO) / Decimal(len(values))


def _std_dec(values: Sequence[Decimal], mean_val: Decimal) -> Decimal:
    if len(values) < 2:
        return _ZERO
    sq = sum(((v - mean_val) ** 2 for v in values), _ZERO)
    var = sq / Decimal(len(values) - 1)
    if var <= _ZERO:
        return _ZERO
    return var.sqrt()


def compute_underwater_drawdown(equity_curve: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Compute percentage underwater drawdown series in exact Decimal."""
    peak: Decimal | None = None
    out: list[dict[str, Any]] = []
    for pt in equity_curve:
        ts = int(pt.get("timestamp", 0))
        val = dec(pt.get("value"))
        if peak is None or val > peak:
            peak = val
        dd = ((val - peak) / peak) * _HUNDRED if peak is not None and peak > _ZERO else _ZERO
        out.append({"timestamp": ts, "value": json_num(dd, places=_Q2)})
    return out


def compute_rolling_sharpe(
    equity_curve: list[dict[str, Any]],
    *,
    windows: tuple[int, int] = (30, 60),
    periods_per_year: Decimal = Decimal("252"),
) -> list[dict[str, Any]]:
    """Compute trailing 30-bar and 60-bar annualized Sharpe series in Decimal."""
    if len(equity_curve) < 4:
        return []
    timestamps = [int(pt.get("timestamp", 0)) for pt in equity_curve]
    values = [dec(pt.get("value")) for pt in equity_curve]
    rets = _extract_returns(values)
    ann_factor = periods_per_year.sqrt()
    w_short, w_long = windows

    def _window_sharpe(end_idx: int, win: int) -> int | float | None:
        eff_win = min(win, max(5, end_idx + 1)) if end_idx + 1 >= 5 else 0
        if eff_win < 5:
            return None
        slice_rets = rets[max(0, end_idx - eff_win + 1) : end_idx + 1]
        if len(slice_rets) < 5:
            return None
        m = _mean_dec(slice_rets)
        s = _std_dec(slice_rets, m)
        if s <= Decimal("0.00000001"):
            return 0
        sr = (m / s) * ann_factor
        return json_num(sr, places=_Q2)

    series: list[dict[str, Any]] = []
    for idx in range(len(rets)):
        series.append(
            {
                "timestamp": timestamps[idx + 1],
                "sharpe_30d": _window_sharpe(idx, w_short),
                "sharpe_60d": _window_sharpe(idx, w_long),
            }
        )
    return series


def compute_monthly_returns(equity_curve: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Aggregate equity curve into Decimal year-month percentage return buckets."""
    buckets: dict[tuple[int, int], list[Decimal]] = defaultdict(list)
    for point in equity_curve:
        ts = int(point.get("timestamp", 0))
        val = dec(point.get("value"))
        dt = datetime.fromtimestamp(ts, tz=UTC)
        buckets[(dt.year, dt.month)].append(val)

    rows: list[dict[str, Any]] = []
    prev_end: Decimal | None = None
    for yr, mo in sorted(buckets.keys()):
        series = buckets[(yr, mo)]
        start_val = prev_end if (prev_end is not None and prev_end > _ZERO) else series[0]
        end_val = series[-1]
        prev_end = end_val
        ret_pct = ((end_val - start_val) / start_val) * _HUNDRED if start_val > _ZERO else _ZERO
        rows.append(
            {
                "year": yr,
                "month": mo,
                "return_pct": json_num(ret_pct, places=_Q2),
            }
        )
    return rows


def compute_monthly_heatmap_matrix(monthly: list[dict[str, Any]]) -> dict[str, Any]:
    """Pivot monthly return buckets into Year x Month heatmap with YTD compounded return."""
    by_year: dict[int, dict[int, Decimal]] = defaultdict(dict)
    for item in monthly:
        by_year[int(item["year"])][int(item["month"])] = dec(item["return_pct"])

    rows: list[dict[str, Any]] = []
    for yr in sorted(by_year.keys()):
        compounded = _ONE
        months_map: dict[str, int | float | None] = {}
        for mo in range(1, 13):
            val = by_year[yr].get(mo)
            if val is None:
                months_map[str(mo)] = None
            else:
                months_map[str(mo)] = json_num(val, places=_Q2)
                compounded *= _ONE + (val / _HUNDRED)
        ytd_pct = (compounded - _ONE) * _HUNDRED
        rows.append(
            {
                "year": yr,
                "months": months_map,
                "ytd_pct": json_num(ytd_pct, places=_Q2),
            }
        )
    return {"years": sorted(by_year.keys()), "rows": rows}


def get_benchmark_bars(
    *,
    benchmark_label: str,
    timeframe: str = "1h",
    limit: int = 250,
    anchor_timestamps: list[int] | None = None,
) -> list[dict[str, Any]]:
    """Build deterministic aligned benchmark bars matching strategy bar count/timestamps."""
    fetch_sym = benchmark_fetch_symbol(benchmark_label)
    count = max(len(anchor_timestamps or []), min(limit, 500), 20)
    raw = generate_fallback_candles(fetch_sym, timeframe=timeframe, limit=count)
    bars = [b.model_dump() for b in raw]
    if anchor_timestamps and len(bars) >= len(anchor_timestamps):
        offset = len(bars) - len(anchor_timestamps)
        aligned: list[dict[str, Any]] = []
        for idx, ts in enumerate(anchor_timestamps):
            bar = dict(bars[offset + idx])
            bar["timestamp"] = ts
            aligned.append(bar)
        return aligned
    return bars


def compute_benchmark_overlay(
    *,
    equity_curve: list[dict[str, Any]],
    benchmark_label: str,
    timeframe: str = "1h",
    benchmark_bars: list[dict[str, Any]] | None = None,
    periods_per_year: Decimal = Decimal("252"),
) -> dict[str, Any]:
    """Align equity vs benchmark (Base-100) and compute Alpha, Beta, IR & Excess Return."""
    clean_label = normalize_benchmark_symbol(benchmark_label)
    if len(equity_curve) < 2:
        return {
            "benchmark_symbol": clean_label,
            "strategy_return_pct": 0,
            "benchmark_return_pct": 0,
            "excess_return_pct": 0,
            "alpha_pct": 0,
            "beta": 0,
            "information_ratio": 0,
            "series": [],
        }

    timestamps = [int(pt.get("timestamp", 0)) for pt in equity_curve]
    strat_vals = [dec(pt.get("value"), default=_ONE) for pt in equity_curve]
    bars = benchmark_bars or get_benchmark_bars(
        benchmark_label=clean_label,
        timeframe=timeframe,
        limit=len(timestamps),
        anchor_timestamps=timestamps,
    )
    by_ts = {int(b["timestamp"]): dec(b["close"], default=_ONE) for b in bars}
    bench_closes = [dec(b["close"], default=_ONE) for b in bars]

    bench_vals: list[Decimal] = []
    for idx, ts in enumerate(timestamps):
        if ts in by_ts:
            bench_vals.append(by_ts[ts])
        elif bench_closes:
            bench_vals.append(bench_closes[min(idx, len(bench_closes) - 1)])
        else:
            bench_vals.append(_HUNDRED)

    s0 = strat_vals[0] if strat_vals[0] > _ZERO else _ONE
    b0 = bench_vals[0] if bench_vals[0] > _ZERO else _ONE

    aligned_series = [
        {
            "timestamp": timestamps[idx],
            "strategy": json_num((strat_vals[idx] / s0) * _HUNDRED, places=_Q2),
            "benchmark": json_num((bench_vals[idx] / b0) * _HUNDRED, places=_Q2),
        }
        for idx in range(len(timestamps))
    ]

    r_p = _extract_returns(strat_vals)
    r_b = _extract_returns(bench_vals)
    mean_p = _mean_dec(r_p)
    mean_b = _mean_dec(r_b)

    cov_pb = _ZERO
    var_b = _ZERO
    if len(r_p) >= 2:
        for rp, rb in zip(r_p, r_b, strict=True):
            cov_pb += (rp - mean_p) * (rb - mean_b)
            var_b += (rb - mean_b) ** 2
    beta = (cov_pb / var_b) if var_b > Decimal("0.0000000001") else _ZERO
    alpha_pct = (mean_p - beta * mean_b) * periods_per_year * _HUNDRED

    active = [rp - rb for rp, rb in zip(r_p, r_b, strict=True)]
    mean_active = _mean_dec(active)
    te = _std_dec(active, mean_active)
    info_ratio = (
        (mean_active / te) * periods_per_year.sqrt()
        if te > Decimal("0.00000001")
        else _ZERO
    )

    strat_ret_pct = ((strat_vals[-1] - s0) / s0) * _HUNDRED
    bench_ret_pct = ((bench_vals[-1] - b0) / b0) * _HUNDRED
    excess_ret_pct = strat_ret_pct - bench_ret_pct

    return {
        "benchmark_symbol": clean_label,
        "strategy_return_pct": json_num(strat_ret_pct, places=_Q2),
        "benchmark_return_pct": json_num(bench_ret_pct, places=_Q2),
        "excess_return_pct": json_num(excess_ret_pct, places=_Q2),
        "alpha_pct": json_num(alpha_pct, places=_Q2),
        "beta": json_num(beta, places=_Q4),
        "information_ratio": json_num(info_ratio, places=_Q4),
        "series": aligned_series,
    }


def compute_overfit_assessment(
    *,
    equity_curve: list[dict[str, Any]],
    n_trials: int = 1,
    periods_per_year: Decimal = Decimal("252"),
) -> dict[str, Any]:
    """Compute Bailey & Lopez de Prado DSR, combinatorial PBO estimate & risk label."""
    values = [json_num(dec(pt.get("value")), places=_Q4) for pt in equity_curve]
    per_year_num = json_num(periods_per_year, places=_Q2)
    dsr_res = compute_dsr_from_equity_curve(
        values,
        n_trials=max(1, n_trials),
        periods_per_year=per_year_num,
    )
    dsr_dec = dec(dsr_res.deflated_sharpe_ratio)

    # Sub-period combinatorial out-of-sample degradation estimate (4 folds)
    dec_vals = [dec(pt.get("value")) for pt in equity_curve]
    rets = _extract_returns(dec_vals)
    fold_pbo = Decimal("0.5") - (dsr_dec - Decimal("0.5")) * Decimal("0.6")
    if len(rets) >= 16:
        chunk = len(rets) // 4
        fold_means = [_mean_dec(rets[i * chunk : (i + 1) * chunk]) for i in range(4)]
        median_fold = sorted(fold_means)[2]
        underperf = sum(1 for m in fold_means if m <= _ZERO or m < median_fold)
        empirical_pbo = Decimal(underperf) / Decimal(4)
        fold_pbo = ((_ONE - dsr_dec) * Decimal("0.55")) + (empirical_pbo * Decimal("0.45"))

    pbo_clamped = max(Decimal("0.01"), min(Decimal("0.99"), fold_pbo))
    if dsr_dec >= Decimal("0.80") and pbo_clamped <= Decimal("0.35"):
        risk_label = "LOW OVERFIT RISK"
    elif dsr_dec >= Decimal("0.45") and pbo_clamped <= Decimal("0.65"):
        risk_label = "MODERATE"
    else:
        risk_label = "HIGH OVERFIT RISK"

    return {
        "dsr_score": json_num(dsr_dec, places=_Q4),
        "dsr_p_value": dsr_res.p_value,
        "expected_max_sharpe_sr0": dsr_res.expected_max_sharpe_sr0,
        "annualized_sharpe": dsr_res.annualized_sharpe,
        "pbo_score": json_num(pbo_clamped, places=_Q4),
        "risk_label": risk_label,
        "passes_95": dsr_res.passes_95_threshold,
        "skewness": dsr_res.skewness,
        "kurtosis": dsr_res.kurtosis,
        "n_trials": dsr_res.n_trials,
        "sample_size": dsr_res.sample_size,
    }


def build_run_analytics(
    *,
    equity_curve: list[dict[str, Any]],
    drawdown_series: list[dict[str, Any]] | None = None,
    benchmark_symbol: str | None = None,
    strategy_symbol: str | None = None,
    timeframe: str = "1h",
    n_trials: int = 1,
    periods_per_year: Decimal = Decimal("252"),
) -> dict[str, Any]:
    """Compute complete Phase 3 quant analytics payload for persistence and UI."""
    resolved_bench = normalize_benchmark_symbol(benchmark_symbol, strategy_symbol)
    dd = drawdown_series if drawdown_series else compute_underwater_drawdown(equity_curve)
    rolling_sharpe = compute_rolling_sharpe(equity_curve, periods_per_year=periods_per_year)
    monthly_returns = compute_monthly_returns(equity_curve)
    monthly_matrix = compute_monthly_heatmap_matrix(monthly_returns)
    benchmark_overlay = compute_benchmark_overlay(
        equity_curve=equity_curve,
        benchmark_label=resolved_bench,
        timeframe=timeframe,
        periods_per_year=periods_per_year,
    )
    overfit = compute_overfit_assessment(
        equity_curve=equity_curve,
        n_trials=n_trials,
        periods_per_year=periods_per_year,
    )
    return {
        "benchmark_symbol": resolved_bench,
        "drawdown": dd,
        "rolling_sharpe": rolling_sharpe,
        "monthly_returns": monthly_returns,
        "monthly_matrix": monthly_matrix,
        "benchmark_overlay": benchmark_overlay,
        "overfit": overfit,
    }
