"""Bailey & López de Prado (2014) Deflated Sharpe Ratio (DSR) via SciPy."""

from __future__ import annotations

import math
from collections.abc import Sequence

import numpy as np
from pydantic import BaseModel, Field
from scipy import stats

EULER_MASCHERONI = 0.5772156649015329


class DeflatedSharpeResult(BaseModel):
    observed_sharpe: float = Field(description="Per-bar Sharpe ratio")
    annualized_sharpe: float = Field(description="Annualized Sharpe ratio")
    expected_max_sharpe_sr0: float = Field(description="Per-bar expected max Sharpe SR_0")
    deflated_sharpe_ratio: float = Field(ge=0.0, le=1.0, description="DSR probability in [0, 1]")
    p_value: float = Field(ge=0.0, le=1.0, description="One-sided selection-bias p-value")
    skewness: float
    kurtosis: float = Field(description="Non-excess Pearson kurtosis (normal = 3.0)")
    n_trials: int = Field(ge=1)
    sample_size: int = Field(ge=0)
    passes_95_threshold: bool


def compute_deflated_sharpe_ratio(
    returns: Sequence[float] | np.ndarray,
    n_trials: int = 1,
    trial_sharpe_variance: float | None = None,
    periods_per_year: float = 252.0,
) -> DeflatedSharpeResult:
    """Compute Bailey & López de Prado (2014) Deflated Sharpe Ratio probability.

    When n_trials == 1, expected_max_sharpe_sr0 = 0 and DSR equals the standard
    Probabilistic Sharpe Ratio (PSR) accounting for non-normal skewness & kurtosis.
    """
    if n_trials < 1:
        raise ValueError("n_trials must be >= 1.")
    if periods_per_year <= 0:
        raise ValueError("periods_per_year must be > 0.")

    raw = np.asarray(list(returns), dtype=float)
    arr = raw[np.isfinite(raw)]
    sample_size = int(arr.size)

    if sample_size < 2:
        return DeflatedSharpeResult(
            observed_sharpe=0.0,
            annualized_sharpe=0.0,
            expected_max_sharpe_sr0=0.0,
            deflated_sharpe_ratio=0.5 if n_trials == 1 else 0.0,
            p_value=0.5 if n_trials == 1 else 1.0,
            skewness=0.0,
            kurtosis=3.0,
            n_trials=int(n_trials),
            sample_size=sample_size,
            passes_95_threshold=False,
        )

    mean_ret = float(np.mean(arr))
    std_ret = float(np.std(arr, ddof=1))
    obs_sr = (mean_ret / std_ret) if std_ret > 1e-12 else 0.0
    ann_sr = obs_sr * math.sqrt(float(periods_per_year))

    skew_val = float(stats.skew(arr, bias=False)) if sample_size >= 3 and std_ret > 1e-12 else 0.0
    if not math.isfinite(skew_val):
        skew_val = 0.0

    kurt_val = (
        float(stats.kurtosis(arr, fisher=False, bias=False))
        if sample_size >= 4 and std_ret > 1e-12
        else 3.0
    )
    if not math.isfinite(kurt_val) or kurt_val < 1.0:
        kurt_val = 3.0

    if n_trials == 1:
        sr0 = 0.0
    else:
        if trial_sharpe_variance is None:
            # Asymptotic per-bar Sharpe sampling variance across independent null trials
            var_sr = 1.0 / max(sample_size - 1, 1)
        else:
            var_sr = max(0.0, float(trial_sharpe_variance))
        z1 = float(stats.norm.ppf(1.0 - (1.0 / float(n_trials))))
        z2 = float(stats.norm.ppf(1.0 - (1.0 / (float(n_trials) * math.e))))
        sr0 = math.sqrt(var_sr) * ((1.0 - EULER_MASCHERONI) * z1 + EULER_MASCHERONI * z2)

    denom_sq = 1.0 - (skew_val * obs_sr) + (((kurt_val - 1.0) / 4.0) * (obs_sr**2))
    denom = math.sqrt(max(denom_sq, 1e-9))
    z_stat = ((obs_sr - sr0) * math.sqrt(float(sample_size - 1))) / denom
    dsr_prob = min(1.0, max(0.0, float(stats.norm.cdf(z_stat))))
    p_val = min(1.0, max(0.0, 1.0 - dsr_prob))

    return DeflatedSharpeResult(
        observed_sharpe=round(obs_sr, 6),
        annualized_sharpe=round(ann_sr, 4),
        expected_max_sharpe_sr0=round(sr0, 6),
        deflated_sharpe_ratio=round(dsr_prob, 6),
        p_value=round(p_val, 6),
        skewness=round(skew_val, 4),
        kurtosis=round(kurt_val, 4),
        n_trials=int(n_trials),
        sample_size=sample_size,
        passes_95_threshold=dsr_prob >= 0.95,
    )


def compute_dsr_from_equity_curve(
    equity_values: Sequence[float],
    n_trials: int = 1,
    trial_sharpe_variance: float | None = None,
    periods_per_year: float = 252.0,
) -> DeflatedSharpeResult:
    """Derive bar returns from an equity curve and compute DSR cleanly."""
    eq = np.asarray(list(equity_values), dtype=float)
    if eq.size < 2:
        return compute_deflated_sharpe_ratio(
            [], n_trials=n_trials, periods_per_year=periods_per_year
        )
    prev = eq[:-1]
    nxt = eq[1:]
    valid = (prev > 0.0) & np.isfinite(prev) & np.isfinite(nxt)
    rets = np.where(valid, (nxt - prev) / np.where(valid, prev, 1.0), 0.0)
    return compute_deflated_sharpe_ratio(
        rets,
        n_trials=n_trials,
        trial_sharpe_variance=trial_sharpe_variance,
        periods_per_year=periods_per_year,
    )
