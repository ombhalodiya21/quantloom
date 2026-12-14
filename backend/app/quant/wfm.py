"""Walk-Forward Matrix (WFM), System-Parameter Permutations (SPP), and CSCV PBO engine."""

from __future__ import annotations

from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from decimal import ROUND_HALF_UP, Decimal
from itertools import combinations
from statistics import median
from typing import Any

from app.backtest.sandbox import run_sandboxed_backtest
from app.quant.decimal_utils import ONE, Q2, Q4, ZERO, dec, json_num
from app.schemas import OHLCVBar

_HUNDRED = Decimal("100")


def _dec_mean(values: list[Decimal]) -> Decimal:
    if not values:
        return ZERO
    return sum(values, ZERO) / Decimal(len(values))


def _dec_stdev(values: list[Decimal], mean_val: Decimal | None = None) -> Decimal:
    if len(values) < 2:
        return ZERO
    mu = _dec_mean(values) if mean_val is None else mean_val
    var = sum(((x - mu) * (x - mu) for x in values), ZERO) / Decimal(len(values) - 1)
    if var <= ZERO:
        return ZERO
    return var.sqrt()


def _dec_sharpe(
    returns: list[Decimal],
    periods_per_year: Decimal = Decimal("252"),
    *,
    clamp_bounds: bool = True,
) -> Decimal:
    if len(returns) < 2:
        return ZERO
    mu = _dec_mean(returns)
    sd = _dec_stdev(returns, mu)
    if sd <= Decimal("1e-12"):
        if mu > ZERO:
            return Decimal("3.0")
        if mu < ZERO:
            return Decimal("-3.0")
        return ZERO
    ann = periods_per_year.sqrt()
    raw = (mu / sd) * ann
    if clamp_bounds:
        raw = max(Decimal("-10"), min(Decimal("10"), raw))
    return raw.quantize(Q4, rounding=ROUND_HALF_UP)


def extract_returns_from_equity(equity_curve: list[dict[str, Any]]) -> list[Decimal]:
    """Compute bar-over-bar fractional returns in Decimal from equity curve points."""
    rets: list[Decimal] = []
    if len(equity_curve) < 2:
        return rets
    prev = dec(equity_curve[0].get("value"))
    for pt in equity_curve[1:]:
        cur = dec(pt.get("value"))
        if prev > ZERO:
            rets.append((cur - prev) / prev)
        else:
            rets.append(ZERO)
        prev = cur
    return rets


def _score_metric_dec(metrics: dict[str, Any], objective: str) -> Decimal:
    if objective == "total_return":
        return dec(metrics.get("total_return_pct"))
    if objective == "profit_factor":
        return dec(metrics.get("profit_factor"))
    if objective == "calmar":
        cagr = dec(metrics.get("cagr_pct"))
        dd = abs(dec(metrics.get("max_drawdown_pct")))
        denom = dd if dd > Decimal("0.01") else Decimal("0.01")
        return (cagr / denom).quantize(Q4, rounding=ROUND_HALF_UP)
    return dec(metrics.get("sharpe_ratio"))


def compute_cscv_pbo(
    trial_returns_matrix: list[list[Decimal]],
    *,
    num_slices: int | None = None,
) -> dict[str, Any]:
    """Compute Combinatorial Symmetric Cross-Validation Probability of Backtest Overfitting.

    Implements Bailey, Borwein, Lopez de Prado & Zhu (2016) over M trial return vectors
    of equal length T partitioned into S chronological sub-matrices.
    """
    valid_rows = [row for row in trial_returns_matrix if len(row) >= 8]
    if len(valid_rows) < 2:
        return {
            "pbo": 0.5,
            "median_logit": 0.0,
            "combinations_evaluated": 0,
            "num_slices": 0,
            "num_trials": len(valid_rows),
            "verdict": "INSUFFICIENT_DATA",
        }

    min_len = min(len(r) for r in valid_rows)
    aligned = [r[:min_len] for r in valid_rows]

    if num_slices is None:
        if min_len >= 48:
            slices = 8
        elif min_len >= 24:
            slices = 6
        else:
            slices = 4
    else:
        slices = max(4, num_slices if num_slices % 2 == 0 else num_slices - 1)

    chunk = min_len // slices
    if chunk < 2:
        slices = 4
        chunk = min_len // slices
    if chunk < 1:
        return {
            "pbo": 0.5,
            "median_logit": 0.0,
            "combinations_evaluated": 0,
            "num_slices": 0,
            "num_trials": len(aligned),
            "verdict": "INSUFFICIENT_DATA",
        }

    # Partition each trial's return vector into `slices` blocks
    sub_blocks: list[list[list[Decimal]]] = []
    for trial_row in aligned:
        blocks = [trial_row[i * chunk : (i + 1) * chunk] for i in range(slices)]
        sub_blocks.append(blocks)

    half = slices // 2
    all_idx = set(range(slices))
    logits: list[Decimal] = []
    overfit_events = 0
    m_count = len(aligned)

    for is_indices in combinations(range(slices), half):
        oos_indices = sorted(all_idx - set(is_indices))
        is_sharpes: list[Decimal] = []
        oos_sharpes: list[Decimal] = []

        for m in range(m_count):
            is_series: list[Decimal] = []
            for idx in is_indices:
                is_series.extend(sub_blocks[m][idx])
            oos_series: list[Decimal] = []
            for idx in oos_indices:
                oos_series.extend(sub_blocks[m][idx])
            is_sharpes.append(_dec_sharpe(is_series, clamp_bounds=False))
            oos_sharpes.append(_dec_sharpe(oos_series, clamp_bounds=False))

        n_star = max(range(m_count), key=lambda idx: is_sharpes[idx])
        oos_winner_score = oos_sharpes[n_star]

        # Midpoint tie-aware percentile rank of IS winner's OOS Sharpe among all M trials
        less = sum(1 for val in oos_sharpes if val < oos_winner_score)
        equal_others = sum(
            1
            for idx_m, val in enumerate(oos_sharpes)
            if idx_m != n_star and val == oos_winner_score
        )
        rank = ONE + Decimal(less) + (Decimal(equal_others) * Decimal("0.5"))
        w_bar = rank / Decimal(m_count + 1)
        w_clamped = max(Decimal("0.001"), min(Decimal("0.999"), w_bar))
        logit = (w_clamped / (ONE - w_clamped)).ln().quantize(Q4, rounding=ROUND_HALF_UP)
        logits.append(logit)
        if logit <= ZERO:
            overfit_events += 1

    combos = len(logits)
    pbo_dec = (
        (Decimal(overfit_events) / Decimal(combos)).quantize(Q4, rounding=ROUND_HALF_UP)
        if combos > 0
        else Decimal("0.5000")
    )
    med_logit = Decimal(median(logits)).quantize(Q4, rounding=ROUND_HALF_UP) if logits else ZERO
    if pbo_dec <= Decimal("0.35"):
        verdict = "LOW OVERFIT RISK"
    elif pbo_dec <= Decimal("0.65"):
        verdict = "MODERATE"
    else:
        verdict = "HIGH OVERFIT RISK"

    return {
        "pbo": json_num(pbo_dec, places=Q4),
        "median_logit": json_num(med_logit, places=Q4),
        "combinations_evaluated": combos,
        "num_slices": slices,
        "num_trials": m_count,
        "verdict": verdict,
    }


def _quantile_dec(sorted_vals: list[Decimal], q: Decimal) -> Decimal:
    if not sorted_vals:
        return ZERO
    if len(sorted_vals) == 1:
        return sorted_vals[0]
    pos = q * Decimal(len(sorted_vals) - 1)
    lo = int(pos)
    hi = min(len(sorted_vals) - 1, lo + 1)
    frac = pos - Decimal(lo)
    val = sorted_vals[lo] * (ONE - frac) + sorted_vals[hi] * frac
    return val.quantize(Q4, rounding=ROUND_HALF_UP)


def compute_spp_analysis(
    trials: list[dict[str, Any]],
    param_space: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Evaluate System-Parameter Permutations (SPP) stability across completed trials."""
    succeeded = [
        t
        for t in trials
        if t.get("status") == "SUCCEEDED" and t.get("objective_score") is not None
    ]
    if not succeeded:
        return {
            "sample_count": 0,
            "best_score": 0.0,
            "median_score": 0.0,
            "mean_score": 0.0,
            "p10_score": 0.0,
            "p90_score": 0.0,
            "iqr": 0.0,
            "positive_pct": 0.0,
            "cliff_retention_pct": 0.0,
            "neighborhood_retention_pct": 0.0,
            "stability_score": 0.0,
            "verdict": "INSUFFICIENT_DATA",
            "param_sensitivity": [],
        }

    scores = sorted(dec(t.get("objective_score")) for t in succeeded)
    best_trial = max(succeeded, key=lambda t: dec(t.get("objective_score")))
    best_score = dec(best_trial.get("objective_score")).quantize(Q4, rounding=ROUND_HALF_UP)
    mean_score = _dec_mean(scores).quantize(Q4, rounding=ROUND_HALF_UP)
    p10 = _quantile_dec(scores, Decimal("0.10"))
    p25 = _quantile_dec(scores, Decimal("0.25"))
    p50 = _quantile_dec(scores, Decimal("0.50"))
    p75 = _quantile_dec(scores, Decimal("0.75"))
    p90 = _quantile_dec(scores, Decimal("0.90"))
    iqr = (p75 - p25).quantize(Q4, rounding=ROUND_HALF_UP)

    pos_pct = (
        Decimal(sum(1 for s in scores if s > ZERO)) * _HUNDRED / Decimal(len(scores))
    ).quantize(Q2, rounding=ROUND_HALF_UP)

    if best_score > ZERO:
        cliff_ret = max(ZERO, min(_HUNDRED, (p50 / best_score) * _HUNDRED)).quantize(
            Q2, rounding=ROUND_HALF_UP
        )
    else:
        cliff_ret = ZERO

    # Parameter neighborhood cluster retention around best parameters
    best_params = dict(best_trial.get("params") or {})
    spans: dict[str, Decimal] = {}
    for spec in param_space or []:
        name = str(spec.get("name", ""))
        span = abs(dec(spec.get("max_val")) - dec(spec.get("min_val")))
        if name and span > ZERO:
            spans[name] = span
    if not spans:
        for key in best_params:
            vals = [dec((t.get("params") or {}).get(key)) for t in succeeded]
            if vals:
                span = max(vals) - min(vals)
                if span > ZERO:
                    spans[key] = span

    neighbor_scores: list[Decimal] = []
    if spans:
        for t in succeeded:
            params = dict(t.get("params") or {})
            dists: list[Decimal] = []
            for key, span in spans.items():
                dists.append(abs(dec(params.get(key)) - dec(best_params.get(key))) / span)
            avg_dist = _dec_mean(dists) if dists else ONE
            if avg_dist <= Decimal("0.35"):
                neighbor_scores.append(dec(t.get("objective_score")))
    else:
        neighbor_scores = list(scores)

    neighbor_mean = _dec_mean(neighbor_scores) if neighbor_scores else p50
    if best_score > ZERO:
        neigh_ret = max(ZERO, min(_HUNDRED, (neighbor_mean / best_score) * _HUNDRED)).quantize(
            Q2, rounding=ROUND_HALF_UP
        )
    else:
        neigh_ret = ZERO

    # Composite stability score (0..100)
    stability = (
        pos_pct * Decimal("0.35")
        + cliff_ret * Decimal("0.35")
        + neigh_ret * Decimal("0.30")
    ).quantize(Q2, rounding=ROUND_HALF_UP)

    if stability >= Decimal("65"):
        verdict = "ROBUST"
    elif stability >= Decimal("40"):
        verdict = "MODERATE"
    else:
        verdict = "FRAGILE"

    # Per-parameter sensitivity breakdown
    param_sensitivity: list[dict[str, Any]] = []
    param_names = list(spans.keys()) if spans else list(best_params.keys())
    for key in param_names:
        buckets: dict[str, list[Decimal]] = {}
        for t in succeeded:
            raw_v = (t.get("params") or {}).get(key)
            if raw_v is None:
                continue
            buckets.setdefault(str(raw_v), []).append(dec(t.get("objective_score")))
        if len(buckets) < 2:
            continue
        bucket_means = [_dec_mean(v) for v in buckets.values()]
        spread = (max(bucket_means) - min(bucket_means)).quantize(Q4, rounding=ROUND_HALF_UP)
        param_sensitivity.append(
            {
                "param": key,
                "best_value": best_params.get(key),
                "distinct_values": len(buckets),
                "score_spread": json_num(spread, places=Q4),
            }
        )
    param_sensitivity.sort(key=lambda item: dec(item["score_spread"]), reverse=True)

    return {
        "sample_count": len(succeeded),
        "best_score": json_num(best_score, places=Q4),
        "median_score": json_num(p50, places=Q4),
        "mean_score": json_num(mean_score, places=Q4),
        "p10_score": json_num(p10, places=Q4),
        "p90_score": json_num(p90, places=Q4),
        "iqr": json_num(iqr, places=Q4),
        "positive_pct": json_num(pos_pct, places=Q2),
        "cliff_retention_pct": json_num(cliff_ret, places=Q2),
        "neighborhood_retention_pct": json_num(neigh_ret, places=Q2),
        "stability_score": json_num(stability, places=Q2),
        "verdict": verdict,
        "param_sensitivity": param_sensitivity,
    }


def compute_walk_forward_matrix(
    *,
    code: str,
    bars: list[OHLCVBar],
    param_sets: list[dict[str, int | float]],
    symbol: str,
    timeframe: str = "1h",
    objective: str = "sharpe",
    window_counts: tuple[int, ...] = (3, 4, 5),
    oos_ratios: tuple[Decimal, ...] = (Decimal("0.20"), Decimal("0.25"), Decimal("0.33")),
    initial_capital: float = 100_000.0,
    slippage_bps: float = 5.0,
    commission_model: str = "binance_spot",
    commission_pct: float = 0.1,
    base_currency: str | None = None,
    margin_mode: str = "CASH",
    india_segment: str | None = None,
    max_candidates_per_fold: int = 6,
    code_renderer: Callable[[str, dict[str, int | float]], str] | None = None,
) -> dict[str, Any]:
    """Evaluate a multi-grid Walk-Forward Matrix across IS/OOS window lengths in Decimal."""
    renderer: Callable[[str, dict[str, int | float]], str]
    if code_renderer is None:
        from app.quant.optimizer import inject_strategy_params

        renderer = inject_strategy_params
    else:
        renderer = code_renderer

    candidates = param_sets[: max(1, max_candidates_per_fold)]
    if not candidates:
        candidates = [{}]

    rendered_code_by_key: dict[tuple[tuple[str, int | float], ...], str] = {}
    for cand in candidates:
        cand_key = tuple(sorted(cand.items()))
        rendered_code_by_key[cand_key] = renderer(code, cand) if cand else code

    eval_memo: dict[tuple[int, int, tuple[tuple[str, int | float], ...]], dict[str, Any]] = {}

    def _run_uncached_slice(
        slice_bars: list[OHLCVBar],
        params: dict[str, int | float],
    ) -> dict[str, Any]:
        cand_key = tuple(sorted(params.items()))
        patched = rendered_code_by_key.get(cand_key) or (renderer(code, params) if params else code)
        res = run_sandboxed_backtest(
            code=patched,
            bars=slice_bars,
            symbol=symbol,
            timeframe=timeframe,
            initial_capital=initial_capital,
            slippage_bps=slippage_bps,
            commission_model=commission_model,
            commission_pct=commission_pct,
            base_currency=base_currency,
            margin_mode=margin_mode,
            india_segment=india_segment,
        )
        return res.metrics.model_dump()

    def _run_batch_slices(
        tasks: dict[
            tuple[int, int, tuple[tuple[str, int | float], ...]],
            tuple[list[OHLCVBar], dict[str, int | float]],
        ],
    ) -> None:
        missing = {k: v for k, v in tasks.items() if k not in eval_memo}
        if not missing:
            return
        with ThreadPoolExecutor(max_workers=4) as pool:
            futures = {
                key: pool.submit(_run_uncached_slice, slice_bars, params)
                for key, (slice_bars, params) in missing.items()
            }
            for key, fut in futures.items():
                eval_memo[key] = fut.result()

    total_bars = len(bars)
    cell_plans: list[dict[str, Any]] = []
    is_batch: dict[
        tuple[int, int, tuple[tuple[str, int | float], ...]],
        tuple[list[OHLCVBar], dict[str, int | float]],
    ] = {}

    for w_count in window_counts:
        for ratio in oos_ratios:
            raw_oos = (Decimal(total_bars) * ratio / Decimal(w_count)).to_integral_value(
                rounding=ROUND_HALF_UP
            )
            oos_len = max(3, int(raw_oos))
            desired_is = max(
                6,
                int(
                    (Decimal(oos_len) * (ONE - ratio) / ratio).to_integral_value(
                        rounding=ROUND_HALF_UP
                    )
                ),
            )
            max_is_possible = total_bars - (w_count * oos_len)
            if max_is_possible < 4:
                cell_plans.append(
                    {
                        "windows": w_count,
                        "oos_ratio": ratio,
                        "is_len": 0,
                        "oos_len": oos_len,
                        "skipped": True,
                        "fold_slices": [],
                    }
                )
                continue

            is_len = min(desired_is, max_is_possible)
            base_offset = total_bars - (is_len + w_count * oos_len)
            fold_slices: list[tuple[list[OHLCVBar], list[OHLCVBar]]] = []
            for k in range(w_count):
                fold_start = base_offset + k * oos_len
                is_bars = bars[fold_start : fold_start + is_len]
                oos_bars = bars[fold_start + is_len : fold_start + is_len + oos_len]
                fold_slices.append((is_bars, oos_bars))
                for params in candidates:
                    cand_key = tuple(sorted(params.items()))
                    is_batch[(is_bars[0].timestamp, is_bars[-1].timestamp, cand_key)] = (
                        is_bars,
                        params,
                    )
            cell_plans.append(
                {
                    "windows": w_count,
                    "oos_ratio": ratio,
                    "is_len": is_len,
                    "oos_len": oos_len,
                    "skipped": False,
                    "fold_slices": fold_slices,
                }
            )

    _run_batch_slices(is_batch)

    oos_batch: dict[
        tuple[int, int, tuple[tuple[str, int | float], ...]],
        tuple[list[OHLCVBar], dict[str, int | float]],
    ] = {}
    selected_folds_by_plan: list[
        list[tuple[list[OHLCVBar], list[OHLCVBar], dict[str, int | float], dict[str, Any]]]
    ] = []
    for plan in cell_plans:
        if plan["skipped"]:
            selected_folds_by_plan.append([])
            continue
        chosen_list: list[
            tuple[list[OHLCVBar], list[OHLCVBar], dict[str, int | float], dict[str, Any]]
        ] = []
        for is_bars, oos_bars in plan["fold_slices"]:
            best_params = candidates[0]
            best_is_score = Decimal("-999999")
            best_is_metrics: dict[str, Any] = {}
            for params in candidates:
                cand_key = tuple(sorted(params.items()))
                m_dict = eval_memo[(is_bars[0].timestamp, is_bars[-1].timestamp, cand_key)]
                sc = _score_metric_dec(m_dict, objective)
                if sc > best_is_score:
                    best_is_score = sc
                    best_params = params
                    best_is_metrics = m_dict
            best_key = tuple(sorted(best_params.items()))
            oos_batch[(oos_bars[0].timestamp, oos_bars[-1].timestamp, best_key)] = (
                oos_bars,
                best_params,
            )
            chosen_list.append((is_bars, oos_bars, best_params, best_is_metrics))
        selected_folds_by_plan.append(chosen_list)

    _run_batch_slices(oos_batch)

    cells: list[dict[str, Any]] = []
    passed_cells = 0
    evaluated_cells = 0
    best_cell: dict[str, Any] | None = None

    for plan, chosen_list in zip(cell_plans, selected_folds_by_plan, strict=True):
        w_count = int(plan["windows"])
        ratio = plan["oos_ratio"]
        is_len = int(plan["is_len"])
        oos_len = int(plan["oos_len"])
        if plan["skipped"]:
            cells.append(
                {
                    "windows": w_count,
                    "oos_ratio": json_num(ratio, places=Q2),
                    "is_bars": 0,
                    "oos_bars": oos_len,
                    "avg_is_sharpe": 0.0,
                    "avg_oos_sharpe": 0.0,
                    "avg_wfe_pct": 0.0,
                    "cumulative_oos_return_pct": 0.0,
                    "passed": False,
                    "skipped": True,
                    "folds": [],
                }
            )
            continue

        folds: list[dict[str, Any]] = []
        is_sharpes: list[Decimal] = []
        oos_sharpes: list[Decimal] = []
        wfes: list[Decimal] = []
        cum_oos_mult = ONE

        for k, (is_bars, oos_bars, best_params, best_is_metrics) in enumerate(chosen_list):
            best_key = tuple(sorted(best_params.items()))
            oos_m = eval_memo[(oos_bars[0].timestamp, oos_bars[-1].timestamp, best_key)]
            is_sh = dec(best_is_metrics.get("sharpe_ratio"))
            oos_sh = dec(oos_m.get("sharpe_ratio"))
            is_ret = dec(best_is_metrics.get("total_return_pct"))
            oos_ret = dec(oos_m.get("total_return_pct"))

            # Walk-Forward Efficiency (%): annualized OOS vs IS edge retention
            if is_sh > Decimal("0.05"):
                wfe = (oos_sh / is_sh) * _HUNDRED
            elif is_ret > ZERO:
                oos_per_bar = oos_ret / Decimal(max(1, len(oos_bars)))
                is_per_bar = is_ret / Decimal(max(1, len(is_bars)))
                wfe = (oos_per_bar / is_per_bar) * _HUNDRED
            else:
                wfe = _HUNDRED if oos_ret > ZERO else ZERO
            wfe_clamped = max(Decimal("-200"), min(Decimal("300"), wfe)).quantize(
                Q2, rounding=ROUND_HALF_UP
            )

            is_sharpes.append(is_sh)
            oos_sharpes.append(oos_sh)
            wfes.append(wfe_clamped)
            cum_oos_mult *= ONE + (oos_ret / _HUNDRED)

            folds.append(
                {
                    "fold": k + 1,
                    "best_params": best_params,
                    "is_sharpe": json_num(is_sh, places=Q4),
                    "oos_sharpe": json_num(oos_sh, places=Q4),
                    "is_return_pct": json_num(is_ret, places=Q2),
                    "oos_return_pct": json_num(oos_ret, places=Q2),
                    "wfe_pct": json_num(wfe_clamped, places=Q2),
                }
            )

        avg_is_sh = _dec_mean(is_sharpes).quantize(Q4, rounding=ROUND_HALF_UP)
        avg_oos_sh = _dec_mean(oos_sharpes).quantize(Q4, rounding=ROUND_HALF_UP)
        avg_wfe = _dec_mean(wfes).quantize(Q2, rounding=ROUND_HALF_UP)
        cum_oos_ret = ((cum_oos_mult - ONE) * _HUNDRED).quantize(Q2, rounding=ROUND_HALF_UP)
        passed = avg_wfe >= Decimal("30") and avg_oos_sh > ZERO and cum_oos_ret > ZERO

        evaluated_cells += 1
        if passed:
            passed_cells += 1

            cell = {
                "windows": w_count,
                "oos_ratio": json_num(ratio, places=Q2),
                "is_bars": is_len,
                "oos_bars": oos_len,
                "avg_is_sharpe": json_num(avg_is_sh, places=Q4),
                "avg_oos_sharpe": json_num(avg_oos_sh, places=Q4),
                "avg_wfe_pct": json_num(avg_wfe, places=Q2),
                "cumulative_oos_return_pct": json_num(cum_oos_ret, places=Q2),
                "passed": passed,
                "skipped": False,
                "folds": folds,
            }
            cells.append(cell)
            if best_cell is None or (
                dec(cell["avg_oos_sharpe"]),
                dec(cell["avg_wfe_pct"]),
            ) > (
                dec(best_cell["avg_oos_sharpe"]),
                dec(best_cell["avg_wfe_pct"]),
            ):
                best_cell = cell

    pass_rate = (
        (Decimal(passed_cells) * _HUNDRED / Decimal(evaluated_cells)).quantize(
            Q2, rounding=ROUND_HALF_UP
        )
        if evaluated_cells > 0
        else ZERO
    )
    avg_matrix_wfe = (
        _dec_mean([dec(c["avg_wfe_pct"]) for c in cells if not c["skipped"]]).quantize(
            Q2, rounding=ROUND_HALF_UP
        )
        if evaluated_cells > 0
        else ZERO
    )
    wfe_component = max(ZERO, min(_HUNDRED, avg_matrix_wfe)) * Decimal("0.35")
    stability_score = max(
        ZERO,
        min(_HUNDRED, pass_rate * Decimal("0.65") + wfe_component),
    ).quantize(Q2, rounding=ROUND_HALF_UP)

    if pass_rate >= Decimal("60"):
        verdict = "PASS"
    elif pass_rate >= Decimal("40"):
        verdict = "MARGINAL"
    else:
        verdict = "FAIL"

    return {
        "windows": list(window_counts),
        "oos_ratios": [json_num(r, places=Q2) for r in oos_ratios],
        "evaluated_cells": evaluated_cells,
        "passed_cells": passed_cells,
        "pass_rate_pct": json_num(pass_rate, places=Q2),
        "avg_wfe_pct": json_num(avg_matrix_wfe, places=Q2),
        "stability_score": json_num(stability_score, places=Q2),
        "verdict": verdict,
        "recommended_cell": (
            {
                "windows": best_cell["windows"],
                "oos_ratio": best_cell["oos_ratio"],
                "avg_oos_sharpe": best_cell["avg_oos_sharpe"],
                "avg_wfe_pct": best_cell["avg_wfe_pct"],
            }
            if best_cell
            else None
        ),
        "cells": cells,
    }
