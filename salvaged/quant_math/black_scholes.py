"""Black-Scholes-Merton European pricing, exact Greeks, and Implied Volatility via SciPy."""

from __future__ import annotations

import math
from typing import Any, Literal

import numpy as np
from pydantic import BaseModel, Field
from scipy import optimize, stats

OptionType = Literal["call", "put"]


class BlackScholesResult(BaseModel):
    option_type: OptionType
    spot: float = Field(gt=0.0)
    strike: float = Field(gt=0.0)
    rate: float
    dividend_yield: float
    volatility: float = Field(ge=0.0)
    time_to_expiry_years: float = Field(ge=0.0)
    days_to_expiry: float = Field(ge=0.0)
    price: float
    delta: float
    gamma: float
    vega: float = Field(description="Price change per +1% (0.01) implied volatility move")
    theta: float = Field(description="Price change per calendar day (annual theta / 365)")
    rho: float = Field(description="Price change per +1% (0.01) risk-free rate move")
    intrinsic_value: float
    time_value: float


class ImpliedVolatilityResult(BaseModel):
    option_type: OptionType
    spot: float
    strike: float
    rate: float
    dividend_yield: float
    time_to_expiry_years: float
    market_price: float
    implied_volatility: float
    theoretical_price: float
    pricing_error: float
    converged: bool


def black_scholes_vectorized(
    *,
    spot: np.ndarray | float,
    strike: np.ndarray | float,
    rate: np.ndarray | float,
    volatility: np.ndarray | float,
    time_to_expiry: np.ndarray | float,
    option_type: OptionType = "call",
    dividend_yield: np.ndarray | float = 0.0,
) -> dict[str, np.ndarray]:
    """Compute vectorized Black-Scholes-Merton prices and exact analytical Greeks."""
    S = np.asarray(spot, dtype=float)
    K = np.asarray(strike, dtype=float)
    r = np.asarray(rate, dtype=float)
    q = np.asarray(dividend_yield, dtype=float)
    sigma = np.asarray(volatility, dtype=float)
    T = np.asarray(time_to_expiry, dtype=float)

    S, K, r, q, sigma, T = np.broadcast_arrays(S, K, r, q, sigma, T)
    if np.any(S <= 0.0) or np.any(K <= 0.0):
        raise ValueError("spot and strike must be strictly positive.")
    if np.any(T < 0.0) or np.any(sigma < 0.0):
        raise ValueError("time_to_expiry and volatility must be non-negative.")

    is_call = option_type == "call"
    intrinsic = np.maximum(S - K, 0.0) if is_call else np.maximum(K - S, 0.0)
    live_mask = (T > 1e-12) & (sigma > 1e-12)

    safe_T = np.where(live_mask, T, 1.0)
    safe_sigma = np.where(live_mask, sigma, 1.0)
    sqrt_T = np.sqrt(safe_T)

    d1 = (np.log(S / K) + (r - q + 0.5 * safe_sigma**2) * safe_T) / (safe_sigma * sqrt_T)
    d2 = d1 - safe_sigma * sqrt_T

    disc_r = np.exp(-r * safe_T)
    disc_q = np.exp(-q * safe_T)

    nd1_call = stats.norm.cdf(d1)
    nd2_call = stats.norm.cdf(d2)
    nd1_put = stats.norm.cdf(-d1)
    nd2_put = stats.norm.cdf(-d2)
    pdf_d1 = stats.norm.pdf(d1)

    if is_call:
        live_price = S * disc_q * nd1_call - K * disc_r * nd2_call
        live_delta = disc_q * nd1_call
        live_theta_ann = (
            -(S * disc_q * pdf_d1 * safe_sigma) / (2.0 * sqrt_T)
            - r * K * disc_r * nd2_call
            + q * S * disc_q * nd1_call
        )
        live_rho_raw = K * safe_T * disc_r * nd2_call
    else:
        live_price = K * disc_r * nd2_put - S * disc_q * nd1_put
        live_delta = disc_q * (nd1_call - 1.0)
        live_theta_ann = (
            -(S * disc_q * pdf_d1 * safe_sigma) / (2.0 * sqrt_T)
            + r * K * disc_r * nd2_put
            - q * S * disc_q * nd1_put
        )
        live_rho_raw = -K * safe_T * disc_r * nd2_put

    live_gamma = (disc_q * pdf_d1) / (S * safe_sigma * sqrt_T)
    live_vega_raw = S * disc_q * pdf_d1 * sqrt_T

    # Deterministic boundary when T -> 0 or sigma -> 0
    disc_r_edge = np.exp(-r * T)
    disc_q_edge = np.exp(-q * T)
    if is_call:
        edge_price = np.maximum(S * disc_q_edge - K * disc_r_edge, 0.0)
        edge_delta = np.where(
            S * disc_q_edge > K * disc_r_edge,
            disc_q_edge,
            np.where(np.isclose(S * disc_q_edge, K * disc_r_edge), 0.5 * disc_q_edge, 0.0),
        )
    else:
        edge_price = np.maximum(K * disc_r_edge - S * disc_q_edge, 0.0)
        edge_delta = np.where(
            K * disc_r_edge > S * disc_q_edge,
            -disc_q_edge,
            np.where(np.isclose(K * disc_r_edge, S * disc_q_edge), -0.5 * disc_q_edge, 0.0),
        )

    price = np.where(live_mask, live_price, edge_price)
    delta = np.where(live_mask, live_delta, edge_delta)
    gamma = np.where(live_mask, live_gamma, 0.0)
    vega = np.where(live_mask, live_vega_raw / 100.0, 0.0)
    theta = np.where(live_mask, live_theta_ann / 365.0, 0.0)
    rho = np.where(live_mask, live_rho_raw / 100.0, 0.0)
    time_value = np.maximum(price - intrinsic, 0.0)

    return {
        "price": price,
        "delta": delta,
        "gamma": gamma,
        "vega": vega,
        "theta": theta,
        "rho": rho,
        "intrinsic_value": intrinsic,
        "time_value": time_value,
    }


def compute_black_scholes_greeks(
    *,
    spot: float,
    strike: float,
    rate: float,
    volatility: float,
    days_to_expiry: float | None = None,
    time_to_expiry_years: float | None = None,
    option_type: OptionType = "call",
    dividend_yield: float = 0.0,
) -> BlackScholesResult:
    """Compute scalar Black-Scholes-Merton price and exact Greeks."""
    if time_to_expiry_years is None:
        dte = 30.0 if days_to_expiry is None else float(days_to_expiry)
        t_years = max(0.0, dte / 365.0)
    else:
        t_years = max(0.0, float(time_to_expiry_years))
        dte = t_years * 365.0 if days_to_expiry is None else float(days_to_expiry)

    out = black_scholes_vectorized(
        spot=spot,
        strike=strike,
        rate=rate,
        volatility=volatility,
        time_to_expiry=t_years,
        option_type=option_type,
        dividend_yield=dividend_yield,
    )
    return BlackScholesResult(
        option_type=option_type,
        spot=float(spot),
        strike=float(strike),
        rate=float(rate),
        dividend_yield=float(dividend_yield),
        volatility=float(volatility),
        time_to_expiry_years=round(t_years, 8),
        days_to_expiry=round(dte, 4),
        price=round(float(out["price"].item()), 6),
        delta=round(float(out["delta"].item()), 6),
        gamma=round(float(out["gamma"].item()), 6),
        vega=round(float(out["vega"].item()), 6),
        theta=round(float(out["theta"].item()), 6),
        rho=round(float(out["rho"].item()), 6),
        intrinsic_value=round(float(out["intrinsic_value"].item()), 6),
        time_value=round(float(out["time_value"].item()), 6),
    )


def solve_implied_volatility(
    *,
    market_price: float,
    spot: float,
    strike: float,
    rate: float,
    days_to_expiry: float | None = None,
    time_to_expiry_years: float | None = None,
    option_type: OptionType = "call",
    dividend_yield: float = 0.0,
) -> ImpliedVolatilityResult:
    """Recover Black-Scholes implied volatility using SciPy Brent's root finder."""
    if spot <= 0 or strike <= 0:
        raise ValueError("spot and strike must be > 0.")
    if market_price < 0:
        raise ValueError("market_price must be >= 0.")

    if time_to_expiry_years is None:
        dte = 30.0 if days_to_expiry is None else float(days_to_expiry)
        t_years = max(0.0, dte / 365.0)
    else:
        t_years = max(0.0, float(time_to_expiry_years))

    if t_years <= 1e-10:
        edge = compute_black_scholes_greeks(
            spot=spot,
            strike=strike,
            rate=rate,
            volatility=0.0,
            time_to_expiry_years=0.0,
            option_type=option_type,
            dividend_yield=dividend_yield,
        )
        return ImpliedVolatilityResult(
            option_type=option_type,
            spot=spot,
            strike=strike,
            rate=rate,
            dividend_yield=dividend_yield,
            time_to_expiry_years=t_years,
            market_price=market_price,
            implied_volatility=0.0,
            theoretical_price=edge.price,
            pricing_error=round(abs(market_price - edge.price), 8),
            converged=math.isclose(market_price, edge.price, abs_tol=1e-4),
        )

    disc_r = math.exp(-rate * t_years)
    disc_q = math.exp(-dividend_yield * t_years)
    if option_type == "call":
        lower_bound = max(0.0, spot * disc_q - strike * disc_r)
        upper_bound = spot * disc_q
    else:
        lower_bound = max(0.0, strike * disc_r - spot * disc_q)
        upper_bound = strike * disc_r

    if market_price < lower_bound - 1e-6 or market_price > upper_bound + 1e-6:
        raise ValueError(
            f"market_price {market_price:.6f} violates no-arbitrage bounds "
            f"[{lower_bound:.6f}, {upper_bound:.6f}]."
        )
    if math.isclose(market_price, lower_bound, abs_tol=1e-7):
        return ImpliedVolatilityResult(
            option_type=option_type,
            spot=spot,
            strike=strike,
            rate=rate,
            dividend_yield=dividend_yield,
            time_to_expiry_years=round(t_years, 8),
            market_price=market_price,
            implied_volatility=0.0,
            theoretical_price=round(lower_bound, 6),
            pricing_error=round(abs(market_price - lower_bound), 8),
            converged=True,
        )

    def _objective(sigma: float) -> float:
        res: dict[str, Any] = black_scholes_vectorized(
            spot=spot,
            strike=strike,
            rate=rate,
            volatility=sigma,
            time_to_expiry=t_years,
            option_type=option_type,
            dividend_yield=dividend_yield,
        )
        return float(res["price"].item()) - market_price

    low_vol = 1e-6
    high_vol = 10.0
    if _objective(low_vol) * _objective(high_vol) > 0:
        raise ValueError("Unable to bracket implied volatility in [1e-6, 10.0].")

    solved_vol = float(optimize.brentq(_objective, low_vol, high_vol, xtol=1e-8, maxiter=200))
    check = compute_black_scholes_greeks(
        spot=spot,
        strike=strike,
        rate=rate,
        volatility=solved_vol,
        time_to_expiry_years=t_years,
        option_type=option_type,
        dividend_yield=dividend_yield,
    )
    return ImpliedVolatilityResult(
        option_type=option_type,
        spot=spot,
        strike=strike,
        rate=rate,
        dividend_yield=dividend_yield,
        time_to_expiry_years=round(t_years, 8),
        market_price=market_price,
        implied_volatility=round(solved_vol, 6),
        theoretical_price=check.price,
        pricing_error=round(abs(market_price - check.price), 8),
        converged=True,
    )
