"""Clean-room Black-Scholes-Merton pricing, implied volatility, and Greeks.

The implementation is intentionally dependency-light: :mod:`scipy.stats` provides
the normal CDF/PDF and :func:`scipy.optimize.brentq` solves implied volatility.
All public helpers are deterministic and safe to call from FastAPI worker
threads; no module-level mutable state is used.
"""

from __future__ import annotations

import math
from datetime import UTC, date, datetime, time
from typing import Literal
from zoneinfo import ZoneInfo

from scipy.optimize import brentq
from scipy.stats import norm

from core.contracts import OptionContractSnapshot

OptionType = Literal["CE", "PE"]

_SECONDS_PER_YEAR = 365.0 * 24.0 * 60.0 * 60.0
_IST = ZoneInfo("Asia/Kolkata")
_EXPIRY_CLOCK = time(15, 30)
_IV_LOW = 1e-4
_IV_HIGH = 5.0


def _to_utc(value: datetime) -> datetime:
    """Normalize a datetime to timezone-aware UTC (naive values are UTC)."""
    if value.tzinfo is None:
        return value.replace(tzinfo=UTC)
    return value.astimezone(UTC)


def _validate_option_type(option_type: str) -> OptionType:
    normalized = str(option_type).strip().upper()
    if normalized not in {"CE", "PE"}:
        raise ValueError("option_type must be 'CE' or 'PE'")
    return normalized  # type: ignore[return-value]


def _intrinsic(spot: float, strike: float, option_type: OptionType) -> float:
    if option_type == "CE":
        return max(spot - strike, 0.0)
    return max(strike - spot, 0.0)


def _d1_d2(
    spot: float,
    strike: float,
    t_years: float,
    rate: float,
    sigma: float,
) -> tuple[float, float]:
    volatility_term = sigma * math.sqrt(t_years)
    d1 = (
        math.log(spot / strike)
        + (rate + 0.5 * sigma * sigma) * t_years
    ) / volatility_term
    return d1, d1 - volatility_term


def bs_price(
    spot: float,
    strike: float,
    t_years: float,
    rate: float,
    sigma: float,
    option_type: OptionType,
) -> float:
    """Return the Black-Scholes-Merton price of a European option.

    Expired or zero-volatility contracts collapse to their discounted intrinsic
    value, which keeps downstream analytics numerically stable on expiry day.
    """
    option = _validate_option_type(option_type)
    if spot <= 0 or strike <= 0:
        return 0.0
    if t_years <= 0:
        return _intrinsic(spot, strike, option)
    if sigma <= 0:
        discounted_strike = strike * math.exp(-rate * t_years)
        if option == "CE":
            return max(spot - discounted_strike, 0.0)
        return max(discounted_strike - spot, 0.0)

    d1, d2 = _d1_d2(spot, strike, t_years, rate, sigma)
    if option == "CE":
        return spot * norm.cdf(d1) - strike * math.exp(-rate * t_years) * norm.cdf(d2)
    return strike * math.exp(-rate * t_years) * norm.cdf(-d2) - spot * norm.cdf(-d1)


def implied_volatility(
    market_price: float,
    spot: float,
    strike: float,
    t_years: float,
    rate: float,
    option_type: OptionType,
) -> float | None:
    """Solve implied volatility in ``[1e-4, 5.0]`` or return ``None`` cleanly.

    ``None`` is returned for non-positive inputs, prices at/below intrinsic
    value, and prices that do not bracket a root. This is deliberately a soft
    failure so a single illiquid strike never breaks an entire option chain.
    """
    option = _validate_option_type(option_type)
    values = (market_price, spot, strike, t_years)
    if any(not math.isfinite(value) or value <= 0 for value in values):
        return None
    if not math.isfinite(rate):
        return None
    if market_price <= _intrinsic(spot, strike, option):
        return None

    def objective(sigma: float) -> float:
        return bs_price(spot, strike, t_years, rate, sigma, option) - market_price

    try:
        low = objective(_IV_LOW)
        high = objective(_IV_HIGH)
    except (OverflowError, ValueError):
        return None
    if not math.isfinite(low) or not math.isfinite(high):
        return None
    if low == 0.0:
        return _IV_LOW
    if high == 0.0:
        return _IV_HIGH
    if (low > 0.0) == (high > 0.0):
        return None

    try:
        solved = brentq(objective, _IV_LOW, _IV_HIGH, xtol=1e-8, maxiter=100)
    except (ValueError, RuntimeError, OverflowError):
        return None
    if not math.isfinite(solved) or solved <= 0:
        return None
    return float(solved)


def bs_greeks(
    spot: float,
    strike: float,
    t_years: float,
    rate: float,
    sigma: float,
    option_type: OptionType,
) -> dict[str, float]:
    """Return daily theta and per-1%-IV vega alongside delta and gamma."""
    option = _validate_option_type(option_type)
    if spot <= 0 or strike <= 0:
        return {"delta": 0.0, "gamma": 0.0, "theta": 0.0, "vega": 0.0}

    if t_years <= 0:
        if option == "CE":
            delta = 1.0 if spot > strike else 0.0
        else:
            delta = -1.0 if spot < strike else 0.0
        return {"delta": delta, "gamma": 0.0, "theta": 0.0, "vega": 0.0}

    if sigma <= 0:
        discounted_strike = strike * math.exp(-rate * t_years)
        if option == "CE":
            delta = 1.0 if spot > discounted_strike else 0.0
        else:
            delta = -1.0 if spot < discounted_strike else 0.0
        return {"delta": delta, "gamma": 0.0, "theta": 0.0, "vega": 0.0}

    d1, d2 = _d1_d2(spot, strike, t_years, rate, sigma)
    sqrt_t = math.sqrt(t_years)
    pdf_d1 = norm.pdf(d1)
    discount = math.exp(-rate * t_years)

    gamma = pdf_d1 / (spot * sigma * sqrt_t)
    vega_annual = spot * pdf_d1 * sqrt_t
    if option == "CE":
        delta = norm.cdf(d1)
        theta_annual = (
            -spot * pdf_d1 * sigma / (2.0 * sqrt_t)
            - rate * strike * discount * norm.cdf(d2)
        )
    else:
        delta = norm.cdf(d1) - 1.0
        theta_annual = (
            -spot * pdf_d1 * sigma / (2.0 * sqrt_t)
            + rate * strike * discount * norm.cdf(-d2)
        )

    return {
        "delta": float(delta),
        "gamma": float(gamma),
        "theta": float(theta_annual / 365.0),
        "vega": float(vega_annual / 100.0),
    }


def time_to_expiry_years(expiry_date: date, now_utc: datetime) -> float:
    """Return year fraction from ``now_utc`` to the 15:30 IST expiry close."""
    now = _to_utc(now_utc)
    expiry_local = datetime.combine(expiry_date, _EXPIRY_CLOCK, tzinfo=_IST)
    expiry_utc = expiry_local.astimezone(UTC)
    return max((expiry_utc - now).total_seconds() / _SECONDS_PER_YEAR, 0.0)


def _expired_greeks(
    contract: OptionContractSnapshot,
    spot: float,
) -> dict[str, float | None]:
    if contract.option_type == "CE":
        delta = 1.0 if spot > contract.strike else 0.0
    else:
        delta = -1.0 if spot < contract.strike else 0.0
    return {"delta": delta, "gamma": 0.0, "theta": 0.0, "vega": 0.0}


def enrich_chain_greeks(
    contracts: list[OptionContractSnapshot],
    spot: float,
    expiry_date: date,
    now_utc: datetime,
    risk_free_rate: float = 0.065,
) -> list[OptionContractSnapshot]:
    """Populate IV and Greeks across a full option chain.

    Existing valid IVs are preserved; missing or out-of-range IVs are solved
    from the last traded price. Contracts without a usable price/IV keep their
    Greek fields as ``None`` rather than receiving fabricated values.
    """
    t_years = time_to_expiry_years(expiry_date, now_utc)
    enriched: list[OptionContractSnapshot] = []

    for contract in contracts:
        if t_years <= 0:
            enriched.append(
                contract.model_copy(update=_expired_greeks(contract, spot))
            )
            continue

        sigma = contract.iv
        if sigma is not None and not (_IV_LOW <= sigma <= _IV_HIGH):
            sigma = None
        if sigma is None and contract.ltp is not None and contract.ltp > 0:
            sigma = implied_volatility(
                contract.ltp,
                spot,
                contract.strike,
                t_years,
                risk_free_rate,
                contract.option_type,
            )
        if sigma is None or not math.isfinite(sigma) or sigma <= 0:
            enriched.append(contract.model_copy(update={"iv": contract.iv}))
            continue

        greeks = bs_greeks(
            spot,
            contract.strike,
            t_years,
            risk_free_rate,
            sigma,
            contract.option_type,
        )
        enriched.append(
            contract.model_copy(
                update={
                    "iv": float(sigma),
                    "delta": greeks["delta"],
                    "gamma": greeks["gamma"],
                    "theta": greeks["theta"],
                    "vega": greeks["vega"],
                }
            )
        )

    return enriched


__all__ = [
    "bs_greeks",
    "bs_price",
    "enrich_chain_greeks",
    "implied_volatility",
    "time_to_expiry_years",
]
