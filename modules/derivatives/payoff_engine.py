"""Multi-leg F&O payoff, What-If, Greeks, and probability engine.

The engine is deterministic and uses the Black-Scholes-Merton helpers
for longer-dated legs, T+0 What-If curves, and portfolio Greeks. Expiring legs
settle at exact intrinsic value. All functions are safe to call from FastAPI
worker threads and keep no module-level mutable state.
"""

from __future__ import annotations

import math
from datetime import date

import numpy as np
from pydantic import BaseModel, ConfigDict, Field
from scipy.stats import norm

from core.calendar_master import ContractMaster
from core.contracts import utc_now
from modules.derivatives.greeks import bs_greeks
from modules.derivatives.margin_estimator import (
    CostPreview,
    MarginEstimate,
    StrategyLeg,
    estimate_2026_transaction_costs,
    estimate_strategy_margin,
    leg_quantity,
)

_INDEX_SYMBOLS = frozenset(
    {
        "NIFTY",
        "NIFTY50",
        "BANKNIFTY",
        "FINNIFTY",
        "MIDCPNIFTY",
        "NIFTYNXT50",
        "SENSEX",
        "BANKEX",
    }
)
_GRID_POINTS = 201
_MIN_SPAN_PCT = 0.12
_EXPECTED_MOVE_MULT = 2.5
_MIN_IV = 0.01
_SLOPE_EPS = 1e-7


class PayoffSimulationRequest(BaseModel):
    """Inputs for a multi-leg payoff / What-If simulation."""

    model_config = ConfigDict(extra="forbid")

    underlying: str = Field(min_length=1)
    spot: float = Field(gt=0.0)
    legs: list[StrategyLeg] = Field(min_length=1)
    spot_shift_pct: float = 0.0
    iv_shift_pct: float = 0.0
    days_forward: float = Field(default=0.0, ge=0.0)
    risk_free_rate: float = 0.065
    evaluation_date: date | None = None
    call_wall: float | None = None
    put_wall: float | None = None
    default_iv: float = Field(default=0.18, gt=0.0)


class PayoffPoint(BaseModel):
    """One spot-grid point with expiry and What-If P&L."""

    model_config = ConfigDict(extra="forbid")

    spot: float
    expiry_pnl: float
    t_plus_pnl: float


class NetGreeks(BaseModel):
    """Net portfolio Greeks evaluated at the shifted What-If spot."""

    model_config = ConfigDict(extra="forbid")

    delta: float = 0.0
    gamma: float = 0.0
    theta_daily: float = 0.0
    vega: float = 0.0


class PayoffSimulationResult(BaseModel):
    """Complete payoff simulation response consumed by the strategy UI."""

    model_config = ConfigDict(extra="forbid")

    underlying: str
    spot: float
    shifted_spot: float
    nearest_expiry: str
    grid: list[PayoffPoint] = Field(default_factory=list)
    breakevens: list[float] = Field(default_factory=list)
    max_profit: float | None = None
    max_loss: float | None = None
    unlimited_profit: bool = False
    unlimited_loss: bool = False
    max_profit_display: str = ""
    max_loss_display: str = ""
    risk_reward_ratio: float | None = None
    net_cost_adjusted_max_profit: float | None = None
    net_cost_adjusted_max_loss: float | None = None
    total_charges: float = 0.0
    net_greeks: NetGreeks = Field(default_factory=NetGreeks)
    pop_pct: float = 0.0
    pop_net_pct: float = 0.0
    margin: MarginEstimate = Field(default_factory=MarginEstimate)
    costs: CostPreview = Field(default_factory=CostPreview)
    warnings: list[str] = Field(default_factory=list)
    call_wall: float | None = None
    put_wall: float | None = None
    resolved_legs: list[StrategyLeg] = Field(default_factory=list)
    is_estimate: bool = True

    @property
    def points(self) -> list[PayoffPoint]:
        """Alias for consumers that refer to the grid as points."""
        return self.grid


def canonical_underlying(underlying: str) -> str:
    raw = str(underlying or "").strip().upper()
    if not raw:
        raise ValueError("underlying must be a non-empty canonical id")
    return raw if ":" in raw else f"NFO:{raw}"


def is_index_underlying(underlying: str) -> bool:
    """Return True for known Indian index F&O underlyings."""
    symbol = str(underlying or "").strip().upper().split(":")[-1]
    return symbol in _INDEX_SYMBOLS


def _effective_iv(leg: StrategyLeg, default_iv: float, iv_shift_pct: float) -> float:
    base = float(leg.iv) if leg.iv is not None and leg.iv > 0 else float(default_iv)
    return max(_MIN_IV, base + float(iv_shift_pct) / 100.0)


def _intrinsic_array(spots: np.ndarray, strike: float, instrument_type: str) -> np.ndarray:
    if instrument_type == "CE":
        return np.maximum(spots - strike, 0.0)
    return np.maximum(strike - spots, 0.0)


def _intrinsic_scalar(spot: float, strike: float, instrument_type: str) -> float:
    if instrument_type == "CE":
        return max(spot - strike, 0.0)
    return max(strike - spot, 0.0)


def _bs_price_array(
    spots: np.ndarray,
    strike: float,
    t_years: float,
    rate: float,
    sigma: float,
    instrument_type: str,
) -> np.ndarray:
    """Vectorized Black-Scholes-Merton option price over a spot array."""
    if t_years <= 0.0:
        return _intrinsic_array(spots, strike, instrument_type)
    if sigma <= 0.0:
        discounted = strike * math.exp(-rate * t_years)
        if instrument_type == "CE":
            return np.maximum(spots - discounted, 0.0)
        return np.maximum(discounted - spots, 0.0)

    safe_spots = np.maximum(spots, 1e-12)
    sqrt_t = math.sqrt(t_years)
    vol_term = sigma * sqrt_t
    d1 = (
        np.log(safe_spots / strike)
        + (rate + 0.5 * sigma * sigma) * t_years
    ) / vol_term
    d2 = d1 - vol_term
    discounted_strike = strike * math.exp(-rate * t_years)
    if instrument_type == "CE":
        prices = safe_spots * norm.cdf(d1) - discounted_strike * norm.cdf(d2)
    else:
        prices = discounted_strike * norm.cdf(-d2) - safe_spots * norm.cdf(-d1)
    return np.maximum(prices, 0.0)


def _leg_values_array(
    spots: np.ndarray,
    leg: StrategyLeg,
    t_years: float,
    rate: float,
    iv: float,
) -> np.ndarray:
    if leg.instrument_type == "FUT":
        return np.asarray(spots, dtype=float)
    strike = float(leg.strike or 0.0)
    if t_years <= 0.0:
        return _intrinsic_array(spots, strike, leg.instrument_type)
    return _bs_price_array(spots, strike, t_years, rate, iv, leg.instrument_type)


def _leg_value_at_zero(
    leg: StrategyLeg,
    t_years: float,
    rate: float,
) -> float:
    """Return per-unit settlement/valuation at spot=0."""
    if leg.instrument_type == "FUT":
        return 0.0
    strike = float(leg.strike or 0.0)
    if leg.instrument_type == "CE":
        return 0.0
    if t_years <= 0.0:
        return strike
    return strike * math.exp(-rate * t_years)


def _expiry_pnl_at_zero(
    active_legs: list[StrategyLeg],
    nearest_expiry: date,
    rate: float,
) -> float:
    total = 0.0
    for leg in active_legs:
        qty = leg_quantity(leg)
        leg_expiry = date.fromisoformat(leg.expiry)
        if leg.instrument_type == "FUT":
            t_remaining = 0.0
        else:
            t_remaining = max((leg_expiry - nearest_expiry).days, 0) / 365.0
        value = _leg_value_at_zero(leg, t_remaining, rate)
        sign = 1.0 if leg.action == "BUY" else -1.0
        total += sign * (value - float(leg.entry_price)) * qty
    return float(total)


def _interpolate_zero(x0: float, y0: float, x1: float, y1: float) -> float:
    denominator = y1 - y0
    if abs(denominator) <= 1e-15:
        return x0
    return x0 - y0 * (x1 - x0) / denominator


def _find_breakevens(
    spots: np.ndarray,
    pnl: np.ndarray,
    pnl_at_zero: float,
) -> list[float]:
    xs = [0.0] + [float(value) for value in spots]
    ys = [float(pnl_at_zero)] + [float(value) for value in pnl]
    tolerance = 1e-9
    roots: list[float] = []

    for index in range(len(xs) - 1):
        x0, y0 = xs[index], ys[index]
        x1, y1 = xs[index + 1], ys[index + 1]
        scale = max(1.0, abs(y0), abs(y1))
        if abs(y0) <= tolerance * scale:
            roots.append(x0)
            continue
        if (y0 < 0.0 < y1) or (y0 > 0.0 > y1):
            roots.append(_interpolate_zero(x0, y0, x1, y1))
        elif abs(y1) <= tolerance * scale:
            roots.append(x1)

    deduped: list[float] = []
    for root in sorted(roots):
        if not deduped or abs(root - deduped[-1]) > max(1e-6, abs(root) * 1e-8):
            deduped.append(float(root))
    return deduped


def _net_greeks(
    active_legs: list[StrategyLeg],
    spot_eval: float,
    evaluation_date: date,
    days_forward: float,
    risk_free_rate: float,
    iv_shift_pct: float,
    default_iv: float,
) -> NetGreeks:
    delta = 0.0
    gamma = 0.0
    theta = 0.0
    vega = 0.0

    for leg in active_legs:
        qty = leg_quantity(leg)
        direction = 1.0 if leg.action == "BUY" else -1.0
        if leg.instrument_type == "FUT":
            delta += direction * qty
            continue

        expiry_date = date.fromisoformat(leg.expiry)
        dte = max((expiry_date - evaluation_date).days, 0)
        t_years = max(0.0, dte - days_forward) / 365.0
        sigma = _effective_iv(leg, default_iv, iv_shift_pct)
        greeks = bs_greeks(
            spot_eval,
            float(leg.strike or 0.0),
            t_years,
            risk_free_rate,
            sigma,
            leg.instrument_type,
        )
        delta += direction * qty * greeks["delta"]
        gamma += direction * qty * greeks["gamma"]
        theta += direction * qty * greeks["theta"]
        vega += direction * qty * greeks["vega"]

    return NetGreeks(
        delta=float(delta),
        gamma=float(gamma),
        theta_daily=float(theta),
        vega=float(vega),
    )


def _profit_probability(
    spots: np.ndarray,
    pnl: np.ndarray,
    pnl_at_zero: float,
    *,
    spot0: float,
    risk_free_rate: float,
    sigma: float,
    t_years: float,
    high_slope: float,
    charges: float = 0.0,
) -> float:
    """Log-normal probability mass over all intervals where P&L > charges."""
    xs = np.asarray(spots, dtype=float)
    ys = np.asarray(pnl, dtype=float) - float(charges)
    y_zero = float(pnl_at_zero) - float(charges)

    if xs.size == 0:
        return 0.0

    if t_years <= 1e-12 or sigma <= 0.0:
        if spot0 <= float(xs[0]):
            value = y_zero
        elif spot0 >= float(xs[-1]):
            value = float(ys[-1])
        else:
            value = float(np.interp(spot0, xs, ys))
        return 100.0 if value > 0.0 else 0.0

    sqrt_t = math.sqrt(t_years)
    drift = (risk_free_rate - 0.5 * sigma * sigma) * t_years
    denom = sigma * sqrt_t

    def cdf_at(price: float) -> float:
        if price <= 0.0:
            return 0.0
        if not math.isfinite(price):
            return 1.0
        z = (math.log(price / spot0) - drift) / denom
        return float(norm.cdf(z))

    total_probability = 0.0
    count = ys.size
    index = 0
    while index < count:
        if ys[index] <= 0.0:
            index += 1
            continue
        start = index
        while index + 1 < count and ys[index + 1] > 0.0:
            index += 1
        end = index

        if start == 0:
            if y_zero > 0.0:
                lower = 0.0
            elif abs(y_zero - ys[0]) <= 1e-15:
                lower = float(xs[0])
            else:
                lower = _interpolate_zero(0.0, y_zero, float(xs[0]), float(ys[0]))
        else:
            lower = _interpolate_zero(
                float(xs[start - 1]),
                float(ys[start - 1]),
                float(xs[start]),
                float(ys[start]),
            )

        if end == count - 1:
            if high_slope > _SLOPE_EPS:
                upper = math.inf
            elif high_slope < -_SLOPE_EPS:
                upper = float(xs[-1]) + float(ys[-1]) / (-high_slope)
            else:
                upper = math.inf
        else:
            upper = _interpolate_zero(
                float(xs[end]),
                float(ys[end]),
                float(xs[end + 1]),
                float(ys[end + 1]),
            )

        if upper > lower:
            total_probability += max(0.0, cdf_at(upper) - cdf_at(lower))
        index += 1

    return float(min(100.0, max(0.0, total_probability * 100.0)))


def _resolve_leg_lot_sizes(
    legs: list[StrategyLeg],
    underlying: str,
    contract_master: ContractMaster | None,
) -> list[StrategyLeg]:
    resolved: list[StrategyLeg] = []
    master = contract_master
    canonical = canonical_underlying(underlying)
    for leg in legs:
        if leg.lot_size is None:
            if master is None:
                master = ContractMaster()
            expiry_date = date.fromisoformat(leg.expiry)
            lot = master.get_lot_size(canonical, expiry_date)
            leg = leg.model_copy(update={"lot_size": max(int(lot), 1)})
        resolved.append(leg)
    return resolved


def _empty_result(
    request: PayoffSimulationRequest,
    resolved_legs: list[StrategyLeg],
    evaluation_date: date,
    is_index: bool,
    warnings: list[str],
) -> PayoffSimulationResult:
    spot = float(request.spot)
    low = max(spot * (1.0 - _MIN_SPAN_PCT), spot * 0.01)
    high = spot * (1.0 + _MIN_SPAN_PCT)
    spots = np.linspace(low, high, _GRID_POINTS)
    grid = [
        PayoffPoint(spot=float(s), expiry_pnl=0.0, t_plus_pnl=0.0)
        for s in spots
    ]
    expiries = sorted(leg.expiry for leg in resolved_legs)
    margin = estimate_strategy_margin(
        request.underlying,
        spot,
        resolved_legs,
        is_index,
        evaluation_date,
    )
    costs = estimate_2026_transaction_costs(resolved_legs, spot)
    all_warnings = list(dict.fromkeys([*warnings, *margin.margin_warnings]))
    return PayoffSimulationResult(
        underlying=canonical_underlying(request.underlying),
        spot=spot,
        shifted_spot=spot * (1.0 + request.spot_shift_pct / 100.0),
        nearest_expiry=expiries[0] if expiries else evaluation_date.isoformat(),
        grid=grid,
        breakevens=[],
        max_profit=0.0,
        max_loss=0.0,
        unlimited_profit=False,
        unlimited_loss=False,
        max_profit_display="0.00",
        max_loss_display="0.00",
        risk_reward_ratio=None,
        net_cost_adjusted_max_profit=float(-costs.total_charges),
        net_cost_adjusted_max_loss=float(-costs.total_charges),
        total_charges=float(costs.total_charges),
        net_greeks=NetGreeks(),
        pop_pct=0.0,
        pop_net_pct=0.0,
        margin=margin,
        costs=costs,
        warnings=all_warnings,
        call_wall=request.call_wall,
        put_wall=request.put_wall,
        resolved_legs=resolved_legs,
        is_estimate=True,
    )


def simulate_payoff(
    request: PayoffSimulationRequest,
    *,
    contract_master: ContractMaster | None = None,
) -> PayoffSimulationResult:
    """Simulate expiry and What-If P&L curves, Greeks, margin, and costs."""
    evaluation_date = request.evaluation_date or utc_now().date()
    resolved_legs = _resolve_leg_lot_sizes(
        list(request.legs), request.underlying, contract_master
    )
    active_legs = [leg for leg in resolved_legs if leg.enabled]
    is_index = is_index_underlying(request.underlying)
    spot = float(request.spot)
    risk_free_rate = float(request.risk_free_rate)

    if not active_legs:
        return _empty_result(
            request,
            resolved_legs,
            evaluation_date,
            is_index,
            ["No enabled strategy legs were supplied for payoff simulation."],
        )

    nearest_expiry = min(date.fromisoformat(leg.expiry) for leg in active_legs)
    t_near_years = max((nearest_expiry - evaluation_date).days, 0) / 365.0

    near_option_legs = [
        leg
        for leg in active_legs
        if leg.instrument_type in {"CE", "PE"}
        and date.fromisoformat(leg.expiry) == nearest_expiry
    ]
    option_legs = [leg for leg in active_legs if leg.instrument_type in {"CE", "PE"}]
    iv_pool = near_option_legs or option_legs
    if iv_pool:
        sigma_pop = float(
            sum(
                _effective_iv(leg, request.default_iv, request.iv_shift_pct)
                for leg in iv_pool
            )
            / len(iv_pool)
        )
    else:
        sigma_pop = max(_MIN_IV, request.default_iv + request.iv_shift_pct / 100.0)

    expected_move = spot * sigma_pop * math.sqrt(t_near_years) if t_near_years > 0 else 0.0
    span = max(_MIN_SPAN_PCT * spot, _EXPECTED_MOVE_MULT * expected_move)
    grid_low = max(spot * 0.01, spot - span)
    grid_high = spot + span

    strikes = [
        float(leg.strike)
        for leg in active_legs
        if leg.instrument_type in {"CE", "PE"} and leg.strike is not None
    ]
    if strikes:
        pad = 0.02 * spot
        grid_low = max(spot * 0.01, min(grid_low, min(strikes) - pad))
        grid_high = max(grid_high, max(strikes) + pad)

    base_grid = np.linspace(grid_low, grid_high, _GRID_POINTS)
    if strikes:
        spots = np.unique(np.concatenate([base_grid, np.asarray(strikes, dtype=float)]))
    else:
        spots = base_grid

    expiry_curve = np.zeros_like(spots, dtype=float)
    t_plus_curve = np.zeros_like(spots, dtype=float)

    for leg in active_legs:
        qty = leg_quantity(leg)
        direction = 1.0 if leg.action == "BUY" else -1.0
        expiry_date = date.fromisoformat(leg.expiry)
        sigma = _effective_iv(leg, request.default_iv, request.iv_shift_pct)

        # Expiry P&L at the nearest expiry.
        if leg.instrument_type == "FUT":
            expiry_values = spots
        elif expiry_date == nearest_expiry:
            expiry_values = _leg_values_array(
                spots, leg, 0.0, risk_free_rate, sigma
            )
        else:
            t_remaining = max((expiry_date - nearest_expiry).days, 0) / 365.0
            expiry_values = _leg_values_array(
                spots, leg, t_remaining, risk_free_rate, sigma
            )
        expiry_curve += (
            direction * (expiry_values - float(leg.entry_price)) * qty
        )

        # What-If T+0 / days-forward P&L.
        dte = max((expiry_date - evaluation_date).days, 0)
        t_rem = max(0.0, dte - float(request.days_forward)) / 365.0
        if leg.instrument_type == "FUT":
            t_plus_values = spots
        else:
            t_plus_values = _leg_values_array(
                spots, leg, t_rem, risk_free_rate, sigma
            )
        t_plus_curve += (
            direction * (t_plus_values - float(leg.entry_price)) * qty
        )

    pnl_at_zero = _expiry_pnl_at_zero(active_legs, nearest_expiry, risk_free_rate)
    breakevens = _find_breakevens(spots, expiry_curve, pnl_at_zero)

    dx_high = float(spots[-1] - spots[-2]) if spots.size > 1 else 1.0
    high_slope = (
        float(expiry_curve[-1] - expiry_curve[-2]) / dx_high
        if spots.size > 1 and dx_high > 0
        else 0.0
    )
    if abs(high_slope) <= _SLOPE_EPS:
        high_slope = 0.0

    unlimited_profit = high_slope > _SLOPE_EPS
    unlimited_loss = high_slope < -_SLOPE_EPS

    all_values = np.concatenate([expiry_curve, np.asarray([pnl_at_zero])])
    if unlimited_profit:
        max_profit: float | None = None
        max_profit_display = "Unlimited"
    else:
        max_profit = float(np.max(all_values))
        max_profit_display = f"{max_profit:.2f}"
    if unlimited_loss:
        max_loss: float | None = None
        max_loss_display = "Unlimited"
    else:
        max_loss = float(np.min(all_values))
        max_loss_display = f"{max_loss:.2f}"

    if max_profit is not None and max_loss is not None and max_loss < 0.0:
        risk_reward_ratio: float | None = float(max_profit / abs(max_loss))
    else:
        risk_reward_ratio = None

    costs = estimate_2026_transaction_costs(active_legs, spot)
    total_charges = float(costs.total_charges)
    margin = estimate_strategy_margin(
        request.underlying,
        spot,
        active_legs,
        is_index,
        evaluation_date,
    )

    net_cost_adjusted_max_profit = (
        None if max_profit is None else float(max_profit - total_charges)
    )
    net_cost_adjusted_max_loss = (
        None if max_loss is None else float(max_loss - total_charges)
    )

    shifted_spot = spot * (1.0 + float(request.spot_shift_pct) / 100.0)
    greeks = _net_greeks(
        active_legs,
        shifted_spot,
        evaluation_date,
        float(request.days_forward),
        risk_free_rate,
        float(request.iv_shift_pct),
        float(request.default_iv),
    )

    pop_pct = _profit_probability(
        spots,
        expiry_curve,
        pnl_at_zero,
        spot0=spot,
        risk_free_rate=risk_free_rate,
        sigma=sigma_pop,
        t_years=t_near_years,
        high_slope=high_slope,
        charges=0.0,
    )
    pop_net_pct = _profit_probability(
        spots,
        expiry_curve,
        pnl_at_zero,
        spot0=spot,
        risk_free_rate=risk_free_rate,
        sigma=sigma_pop,
        t_years=t_near_years,
        high_slope=high_slope,
        charges=total_charges,
    )

    grid = [
        PayoffPoint(
            spot=float(spots[index]),
            expiry_pnl=float(expiry_curve[index]),
            t_plus_pnl=float(t_plus_curve[index]),
        )
        for index in range(spots.size)
    ]

    warnings = list(dict.fromkeys(margin.margin_warnings))

    return PayoffSimulationResult(
        underlying=canonical_underlying(request.underlying),
        spot=spot,
        shifted_spot=float(shifted_spot),
        nearest_expiry=nearest_expiry.isoformat(),
        grid=grid,
        breakevens=breakevens,
        max_profit=max_profit,
        max_loss=max_loss,
        unlimited_profit=unlimited_profit,
        unlimited_loss=unlimited_loss,
        max_profit_display=max_profit_display,
        max_loss_display=max_loss_display,
        risk_reward_ratio=risk_reward_ratio,
        net_cost_adjusted_max_profit=net_cost_adjusted_max_profit,
        net_cost_adjusted_max_loss=net_cost_adjusted_max_loss,
        total_charges=total_charges,
        net_greeks=greeks,
        pop_pct=pop_pct,
        pop_net_pct=pop_net_pct,
        margin=margin,
        costs=costs,
        warnings=warnings,
        call_wall=request.call_wall,
        put_wall=request.put_wall,
        resolved_legs=resolved_legs,
        is_estimate=True,
    )


__all__ = [
    "NetGreeks",
    "PayoffPoint",
    "PayoffSimulationRequest",
    "PayoffSimulationResult",
    "canonical_underlying",
    "is_index_underlying",
    "simulate_payoff",
]
