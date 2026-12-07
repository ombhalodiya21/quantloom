"""Quantitative statistics and options pricing engine powered by SciPy."""

from .black_scholes import (
    BlackScholesResult,
    ImpliedVolatilityResult,
    black_scholes_vectorized,
    compute_black_scholes_greeks,
    solve_implied_volatility,
)
from .dsr import (
    EULER_MASCHERONI,
    DeflatedSharpeResult,
    compute_deflated_sharpe_ratio,
    compute_dsr_from_equity_curve,
)

__all__ = [
    "BlackScholesResult",
    "DeflatedSharpeResult",
    "EULER_MASCHERONI",
    "ImpliedVolatilityResult",
    "black_scholes_vectorized",
    "compute_black_scholes_greeks",
    "compute_deflated_sharpe_ratio",
    "compute_dsr_from_equity_curve",
    "solve_implied_volatility",
]
