"""Pure option-chain analytics: buildup, max pain, PCR, and dealer GEX."""

from __future__ import annotations

from collections import defaultdict
from datetime import date
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from core.contracts import OptionContractSnapshot

BuildupLabel = Literal[
    "Long Buildup",
    "Short Buildup",
    "Long Unwinding",
    "Short Covering",
    "Neutral",
]

_EPSILON = 1e-12


class OptionLegView(BaseModel):
    """One side of a strike in the API-facing option chain."""

    model_config = ConfigDict(extra="forbid")

    canonical_id: str
    strike: float
    option_type: Literal["CE", "PE"]
    ltp: float | None = None
    bid: float | None = None
    ask: float | None = None
    volume: float | None = None
    open_interest: float | None = None
    oi_change: float | None = None
    price_change: float | None = None
    iv: float | None = None
    delta: float | None = None
    gamma: float | None = None
    theta: float | None = None
    vega: float | None = None
    buildup: BuildupLabel = "Neutral"


class OptionChainRow(BaseModel):
    """Strike-grouped CE + PE row consumed by the React chain table."""

    model_config = ConfigDict(extra="forbid")

    strike: float
    is_atm: bool = False
    ce: OptionLegView | None = None
    pe: OptionLegView | None = None
    call_buildup: BuildupLabel | None = None
    put_buildup: BuildupLabel | None = None


class GexStrikePoint(BaseModel):
    """Per-strike open interest and dealer gamma exposure."""

    model_config = ConfigDict(extra="forbid")

    strike: float
    call_oi: float = 0.0
    put_oi: float = 0.0
    call_gex: float = 0.0
    put_gex: float = 0.0
    net_gex: float = 0.0


class OptionChainSummary(BaseModel):
    """High-signal option-chain summary plus strike-grouped rows."""

    model_config = ConfigDict(extra="forbid")

    underlying: str = ""
    expiry_date: date
    spot: float
    lot_size: int
    atm_strike: float
    atm_straddle_price: float
    expected_move_pct: float
    pcr_oi: float
    pcr_volume: float
    max_pain: float
    iv_skew_25d: float | None = None
    total_ce_oi: float = 0.0
    total_pe_oi: float = 0.0
    total_ce_volume: float = 0.0
    total_pe_volume: float = 0.0
    call_wall_strike: float | None = None
    put_wall_strike: float | None = None
    zero_gamma_flip: float | None = None
    total_net_gex: float = 0.0
    rows: list[OptionChainRow] = Field(default_factory=list)


def classify_buildup(price_change: float, oi_change: float) -> BuildupLabel:
    """Classify a leg into one of the four classic OI/price quadrants."""
    price = float(price_change)
    oi = float(oi_change)
    if abs(price) <= _EPSILON or abs(oi) <= _EPSILON:
        return "Neutral"
    if price > 0 and oi > 0:
        return "Long Buildup"
    if price < 0 and oi > 0:
        return "Short Buildup"
    if price < 0 and oi < 0:
        return "Long Unwinding"
    return "Short Covering"


def _group_contracts(
    contracts: list[OptionContractSnapshot],
) -> dict[float, dict[str, OptionContractSnapshot]]:
    grouped: dict[float, dict[str, OptionContractSnapshot]] = defaultdict(dict)
    for contract in contracts:
        grouped[float(contract.strike)][contract.option_type] = contract
    return dict(grouped)


def _oi(contract: OptionContractSnapshot | None) -> float:
    if contract is None or contract.open_interest is None:
        return 0.0
    return float(contract.open_interest)


def _volume(contract: OptionContractSnapshot | None) -> float:
    if contract is None or contract.volume is None:
        return 0.0
    return float(contract.volume)


def _gamma(contract: OptionContractSnapshot | None) -> float:
    if contract is None or contract.gamma is None:
        return 0.0
    return float(contract.gamma)


def compute_max_pain(
    contracts: list[OptionContractSnapshot],
    fallback_spot: float,
) -> float:
    """Return the strike that minimizes total option-holder intrinsic value."""
    if not contracts:
        return float(fallback_spot)

    grouped = _group_contracts(contracts)
    strikes = sorted(grouped)
    if not strikes:
        return float(fallback_spot)

    total_oi = sum(
        _oi(contract) for contract in contracts if contract.open_interest is not None
    )
    if total_oi <= 0:
        return float(fallback_spot)

    best_strike = strikes[0]
    best_pain = float("inf")
    for candidate in strikes:
        pain = 0.0
        for strike in strikes:
            ce = grouped[strike].get("CE")
            pe = grouped[strike].get("PE")
            pain += _oi(ce) * max(candidate - strike, 0.0)
            pain += _oi(pe) * max(strike - candidate, 0.0)
        tie_break = abs(candidate - float(fallback_spot))
        best_tie = abs(best_strike - float(fallback_spot))
        if pain < best_pain - _EPSILON or (
            abs(pain - best_pain) <= _EPSILON and tie_break < best_tie
        ):
            best_strike = candidate
            best_pain = pain
    return float(best_strike)


def compute_gex_profile(
    contracts: list[OptionContractSnapshot],
    spot: float,
    lot_size: int,
) -> dict[str, object]:
    """Compute per-strike dealer gamma exposure and structural walls."""
    if lot_size <= 0:
        raise ValueError("lot_size must be a positive integer")

    grouped = _group_contracts(contracts)
    scale = float(spot) ** 2 * 0.01 * float(lot_size)
    points: list[GexStrikePoint] = []

    for strike in sorted(grouped):
        ce = grouped[strike].get("CE")
        pe = grouped[strike].get("PE")
        call_gex = _gamma(ce) * _oi(ce) * scale
        put_gex = -_gamma(pe) * _oi(pe) * scale
        points.append(
            GexStrikePoint(
                strike=float(strike),
                call_oi=_oi(ce),
                put_oi=_oi(pe),
                call_gex=call_gex,
                put_gex=put_gex,
                net_gex=call_gex + put_gex,
            )
        )

    total_net_gex = sum(point.net_gex for point in points)
    call_candidates = [point for point in points if point.call_oi > 0]
    put_candidates = [point for point in points if point.put_oi > 0]
    call_wall = (
        max(call_candidates, key=lambda point: (point.call_oi, point.call_gex))
        if call_candidates
        else max(points, key=lambda point: point.call_gex, default=None)
    )
    put_wall = (
        max(put_candidates, key=lambda point: (point.put_oi, -point.put_gex))
        if put_candidates
        else min(points, key=lambda point: point.put_gex, default=None)
    )

    zero_gamma_flip: float | None = None
    cumulative = 0.0
    previous: GexStrikePoint | None = None
    previous_cumulative = 0.0
    for point in points:
        cumulative += point.net_gex
        if previous is None:
            if abs(cumulative) <= _EPSILON:
                zero_gamma_flip = point.strike
                break
        else:
            crossed = (previous_cumulative < 0.0 <= cumulative) or (
                previous_cumulative > 0.0 >= cumulative
            )
            if crossed:
                denominator = cumulative - previous_cumulative
                if abs(denominator) <= _EPSILON:
                    zero_gamma_flip = point.strike
                else:
                    zero_gamma_flip = previous.strike + (
                        (0.0 - previous_cumulative)
                        * (point.strike - previous.strike)
                        / denominator
                    )
                break
        previous = point
        previous_cumulative = cumulative

    return {
        "strikes": points,
        "points": points,
        "total_net_gex": total_net_gex,
        "total_call_gex": sum(point.call_gex for point in points),
        "total_put_gex": sum(point.put_gex for point in points),
        "call_wall_strike": call_wall.strike if call_wall is not None else None,
        "put_wall_strike": put_wall.strike if put_wall is not None else None,
        "zero_gamma_flip": zero_gamma_flip,
    }


def _leg_view(contract: OptionContractSnapshot) -> OptionLegView:
    return OptionLegView(
        canonical_id=contract.canonical_id,
        strike=contract.strike,
        option_type=contract.option_type,
        ltp=contract.ltp,
        bid=contract.bid,
        ask=contract.ask,
        volume=contract.volume,
        open_interest=contract.open_interest,
        oi_change=contract.oi_change,
        price_change=contract.price_change,
        iv=contract.iv,
        delta=contract.delta,
        gamma=contract.gamma,
        theta=contract.theta,
        vega=contract.vega,
        buildup=classify_buildup(
            contract.price_change or 0.0,
            contract.oi_change or 0.0,
        ),
    )


def _iv_skew_25d(contracts: list[OptionContractSnapshot], spot: float) -> float | None:
    calls = [
        contract
        for contract in contracts
        if contract.option_type == "CE" and contract.iv is not None
    ]
    puts = [
        contract
        for contract in contracts
        if contract.option_type == "PE" and contract.iv is not None
    ]
    if not calls or not puts:
        return None

    delta_calls = [contract for contract in calls if contract.delta is not None]
    delta_puts = [contract for contract in puts if contract.delta is not None]
    if delta_calls and delta_puts:
        call_25 = min(delta_calls, key=lambda c: abs(float(c.delta) - 0.25))
        put_25 = min(delta_puts, key=lambda c: abs(float(c.delta) + 0.25))
        if abs(float(call_25.delta) - 0.25) <= 0.15 and abs(
            float(put_25.delta) + 0.25
        ) <= 0.15:
            return float(put_25.iv) - float(call_25.iv)

    otm_calls = [contract for contract in calls if contract.strike > spot]
    otm_puts = [contract for contract in puts if contract.strike < spot]
    call_ref = (
        min(otm_calls, key=lambda c: c.strike)
        if otm_calls
        else min(calls, key=lambda c: abs(c.strike - spot))
    )
    put_ref = (
        max(otm_puts, key=lambda c: c.strike)
        if otm_puts
        else min(puts, key=lambda c: abs(c.strike - spot))
    )
    if call_ref.iv is None or put_ref.iv is None:
        return None
    return float(put_ref.iv) - float(call_ref.iv)


def compute_chain_summary(
    contracts: list[OptionContractSnapshot],
    spot: float,
    lot_size: int,
    expiry_date: date,
) -> OptionChainSummary:
    """Compute the full F&O summary and the symmetrical chain rows."""
    grouped = _group_contracts(contracts)
    strikes = sorted(grouped)
    spot = float(spot)

    atm_strike = (
        min(strikes, key=lambda strike: (abs(strike - spot), strike))
        if strikes
        else spot
    )
    atm_ce = grouped.get(atm_strike, {}).get("CE")
    atm_pe = grouped.get(atm_strike, {}).get("PE")
    atm_ce_ltp = float(atm_ce.ltp) if atm_ce is not None and atm_ce.ltp else 0.0
    atm_pe_ltp = float(atm_pe.ltp) if atm_pe is not None and atm_pe.ltp else 0.0
    atm_straddle = atm_ce_ltp + atm_pe_ltp

    total_ce_oi = sum(_oi(grouped[strike].get("CE")) for strike in strikes)
    total_pe_oi = sum(_oi(grouped[strike].get("PE")) for strike in strikes)
    total_ce_volume = sum(_volume(grouped[strike].get("CE")) for strike in strikes)
    total_pe_volume = sum(_volume(grouped[strike].get("PE")) for strike in strikes)
    pcr_oi = total_pe_oi / total_ce_oi if total_ce_oi > 0 else 0.0
    pcr_volume = (
        total_pe_volume / total_ce_volume if total_ce_volume > 0 else 0.0
    )

    gex_profile = compute_gex_profile(contracts, spot, lot_size)

    rows: list[OptionChainRow] = []
    for strike in strikes:
        ce = grouped[strike].get("CE")
        pe = grouped[strike].get("PE")
        ce_view = _leg_view(ce) if ce is not None else None
        pe_view = _leg_view(pe) if pe is not None else None
        rows.append(
            OptionChainRow(
                strike=float(strike),
                is_atm=abs(float(strike) - float(atm_strike)) <= _EPSILON,
                ce=ce_view,
                pe=pe_view,
                call_buildup=ce_view.buildup if ce_view is not None else None,
                put_buildup=pe_view.buildup if pe_view is not None else None,
            )
        )

    return OptionChainSummary(
        underlying=contracts[0].underlying if contracts else "",
        expiry_date=expiry_date,
        spot=spot,
        lot_size=int(lot_size),
        atm_strike=float(atm_strike),
        atm_straddle_price=atm_straddle,
        expected_move_pct=(atm_straddle / spot * 100.0) if spot > 0 else 0.0,
        pcr_oi=pcr_oi,
        pcr_volume=pcr_volume,
        max_pain=compute_max_pain(contracts, spot),
        iv_skew_25d=_iv_skew_25d(contracts, spot),
        total_ce_oi=total_ce_oi,
        total_pe_oi=total_pe_oi,
        total_ce_volume=total_ce_volume,
        total_pe_volume=total_pe_volume,
        call_wall_strike=gex_profile["call_wall_strike"],  # type: ignore[arg-type]
        put_wall_strike=gex_profile["put_wall_strike"],  # type: ignore[arg-type]
        zero_gamma_flip=gex_profile["zero_gamma_flip"],  # type: ignore[arg-type]
        total_net_gex=float(gex_profile["total_net_gex"]),  # type: ignore[arg-type]
        rows=rows,
    )


__all__ = [
    "BuildupLabel",
    "GexStrikePoint",
    "OptionChainRow",
    "OptionChainSummary",
    "OptionLegView",
    "classify_buildup",
    "compute_chain_summary",
    "compute_gex_profile",
    "compute_max_pain",
]
