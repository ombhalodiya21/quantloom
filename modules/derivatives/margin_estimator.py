"""Transparent margin and 2026 transaction-cost estimators.

The estimators in this module are deliberately pure and deterministic. They
provide educational, order-of-magnitude figures for multi-leg Indian F&O
strategies and encode the 2026 regulatory changes called out by SEBI/NSE:

- Budget 2026 STT rates effective 1 April 2026:
  * 0.15% on option sale premium (and 0.15% on exercised options)
  * 0.05% on futures sale value
- SEBI expiry-day margin rules (2026):
  * Long options require 100% upfront premium.
  * Short index options expiring on the evaluation day carry an extra +2% ELM
    on notional value.
  * Calendar spreads with any leg expiring on the evaluation day lose their
    calendar-spread margin and ELM offset for both index and single-stock
    derivatives (SEBI circular dated 5 February 2026, effective May 2026).

Nothing here is a broker margin certificate. Every output is explicitly tagged
with ``is_estimate=True`` and carries a disclaimer.
"""

from __future__ import annotations

from datetime import date
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

InstrumentType = Literal["CE", "PE", "FUT"]
Action = Literal["BUY", "SELL"]

MARGIN_DISCLAIMER = (
    "Educational estimate only — not a broker margin requirement. Verify SPAN/ELM "
    "with your broker and current SEBI/NSE circulars before placing orders."
)

COST_DISCLAIMER = (
    "Educational 2026 charge estimate (Budget 2026 STT effective 1 April 2026 and "
    "indicative NSE/SEBI/stamp rates). Actual contract notes may differ."
)

_INDEX_BASE_RATE = 0.11
_STOCK_BASE_RATE = 0.18
_SPREAD_BUFFER = 1.05
_EXPIRY_DAY_INDEX_ELM_RATE = 0.02

_BROKERAGE_PER_ORDER = 20.0
_STT_OPTION_SALE_RATE = 0.0015
_STT_OPTION_EXERCISE_RATE = 0.0015
_STT_FUTURES_SALE_RATE = 0.0005
_NSE_OPTION_TXN_RATE = 0.0003503
_NSE_FUTURES_TXN_RATE = 0.0000173
_SEBI_TURNOVER_RATE = 0.000001
_STAMP_OPTION_BUY_RATE = 0.00003
_STAMP_FUTURES_BUY_RATE = 0.00002
_GST_RATE = 0.18


class StrategyLeg(BaseModel):
    """One leg of a multi-leg F&O strategy."""

    model_config = ConfigDict(extra="forbid")

    leg_id: str = Field(min_length=1)
    instrument_type: InstrumentType
    action: Action
    strike: float | None = None
    expiry: str
    lots: int = Field(ge=1)
    lot_size: int | None = Field(default=None, gt=0)
    entry_price: float = Field(ge=0.0)
    iv: float | None = Field(default=None, ge=0.0)
    enabled: bool = True

    @field_validator("expiry")
    @classmethod
    def _validate_expiry(cls, value: str) -> str:
        try:
            parsed = date.fromisoformat(str(value).strip())
        except ValueError as exc:
            raise ValueError("expiry must be an ISO date (YYYY-MM-DD)") from exc
        return parsed.isoformat()

    @model_validator(mode="after")
    def _validate_instrument_fields(self) -> StrategyLeg:
        if self.instrument_type in {"CE", "PE"}:
            if self.strike is None or self.strike <= 0:
                raise ValueError("strike must be a positive number for CE/PE legs")
        else:
            # Futures have no strike; ignore any caller-supplied value.
            self.strike = None
        return self


class MarginEstimate(BaseModel):
    """Transparent estimate of upfront premium, SPAN/ELM, and expiry-day charges."""

    model_config = ConfigDict(extra="forbid")

    upfront_premium_required: float = 0.0
    net_credit_received: float = 0.0
    estimated_base_span_elm: float = 0.0
    expiry_day_extra_elm: float = 0.0
    calendar_benefit_lost_on_expiry: bool = False
    total_estimated_margin: float = 0.0
    margin_warnings: list[str] = Field(default_factory=list)
    is_estimate: bool = True
    disclaimer: str = MARGIN_DISCLAIMER


class CostPreview(BaseModel):
    """Round-trip 2026 transaction-cost preview for a strategy."""

    model_config = ConfigDict(extra="forbid")

    brokerage: float = 0.0
    stt: float = 0.0
    exchange_charges: float = 0.0
    sebi_charges: float = 0.0
    stamp_duty: float = 0.0
    gst: float = 0.0
    total_charges: float = 0.0
    assume_square_off: bool = True
    notes: list[str] = Field(default_factory=list)
    disclaimer: str = COST_DISCLAIMER


def leg_quantity(leg: StrategyLeg) -> int:
    """Return total units for a leg using its resolved lot size (or 1)."""
    lot_size = leg.lot_size if leg.lot_size is not None and leg.lot_size > 0 else 1
    return int(leg.lots) * int(lot_size)


def _parse_expiry(leg: StrategyLeg) -> date:
    return date.fromisoformat(leg.expiry)


def _base_margin_rate(is_index: bool) -> float:
    return _INDEX_BASE_RATE if is_index else _STOCK_BASE_RATE


def _defined_risk_base_margin(
    active_legs: list[StrategyLeg],
    spot: float,
    is_index: bool,
) -> float:
    """Compute base SPAN+ELM heuristic with vertical-spread risk capping.

    Naked shorts and futures carry ``rate * spot * qty``. Long options carry no
    base margin (their premium is collected in ``upfront_premium_required``).
    Opposite long options with the same expiry and option type cap the paired
    short quantity at a defined-risk vertical spread loss plus a small buffer.
    """
    rate = _base_margin_rate(is_index)
    total = 0.0

    # Pools of protective long option quantity keyed by (expiry, option type).
    long_pools: dict[tuple[str, str], list[list[float | int]]] = {}
    for leg in active_legs:
        if leg.instrument_type in {"CE", "PE"} and leg.action == "BUY":
            key = (_parse_expiry(leg).isoformat(), leg.instrument_type)
            long_pools.setdefault(key, []).append([float(leg.strike or 0.0), leg_quantity(leg)])

    short_legs = [
        leg
        for leg in active_legs
        if (leg.instrument_type == "FUT")
        or (leg.instrument_type in {"CE", "PE"} and leg.action == "SELL")
    ]
    # Process option shorts before futures for stable, deterministic allocation.
    short_legs.sort(
        key=lambda leg: (
            leg.instrument_type == "FUT",
            leg.expiry,
            leg.instrument_type,
            leg.strike or 0.0,
            leg.leg_id,
        )
    )

    for leg in short_legs:
        qty = leg_quantity(leg)
        if leg.instrument_type == "FUT":
            total += rate * spot * qty
            continue

        strike = float(leg.strike or 0.0)
        key = (_parse_expiry(leg).isoformat(), leg.instrument_type)
        pool = long_pools.get(key, [])
        if leg.instrument_type == "CE":
            # Prefer OTM protective calls (strike above short) nearest first;
            # fall back to ITM calls (debit-spread structure) after those.
            pool.sort(key=lambda item: (float(item[0]) <= strike, abs(float(item[0]) - strike)))
        else:
            pool.sort(key=lambda item: (float(item[0]) >= strike, abs(float(item[0]) - strike)))

        remaining = qty
        naked_per_unit = rate * spot
        for item in pool:
            if remaining <= 0:
                break
            long_strike = float(item[0])
            available = int(item[1])
            if available <= 0:
                continue
            hedged = min(remaining, available)
            item[1] = available - hedged
            remaining -= hedged

            width = abs(long_strike - strike)
            if width <= 0:
                # Same-strike same-expiry pairs do not cap directional risk.
                total += naked_per_unit * hedged
                continue

            if leg.instrument_type == "CE":
                credit_spread = long_strike > strike
            else:
                credit_spread = long_strike < strike

            if credit_spread:
                # Defined-risk credit vertical: max spread loss is width * qty;
                # add a modest buffer and never exceed naked short margin.
                capped = min(naked_per_unit * hedged, width * _SPREAD_BUFFER * hedged)
                total += capped
            else:
                # Debit vertical: the long leg premium is the maximum loss and is
                # already reflected in upfront_premium_required.
                total += 0.0

        if remaining > 0:
            total += naked_per_unit * remaining

    return float(total)


def estimate_strategy_margin(
    underlying: str,
    spot: float,
    legs: list[StrategyLeg],
    is_index: bool,
    evaluation_date: date,
) -> MarginEstimate:
    """Estimate upfront premium, base SPAN/ELM, and expiry-day ELM rules."""
    del underlying  # Underlying identity is reflected by ``is_index``; reserved for API parity.
    active = [leg for leg in legs if leg.enabled]
    warnings: list[str] = []

    if not active:
        warnings.append("No enabled legs were supplied for margin estimation.")
        return MarginEstimate(
            margin_warnings=warnings,
            is_estimate=True,
            disclaimer=MARGIN_DISCLAIMER,
        )

    spot_value = max(float(spot), 0.0)
    net_option_premium = 0.0
    for leg in active:
        if leg.instrument_type == "FUT":
            continue
        qty = leg_quantity(leg)
        cash = float(leg.entry_price) * qty
        net_option_premium += cash if leg.action == "SELL" else -cash

    if net_option_premium > 0.0:
        upfront_premium_required = 0.0
        net_credit_received = float(net_option_premium)
    else:
        upfront_premium_required = float(-net_option_premium)
        net_credit_received = 0.0

    base_span_elm = _defined_risk_base_margin(active, spot_value, is_index)

    expiring_short_index_qty = 0
    if is_index:
        for leg in active:
            if (
                leg.instrument_type in {"CE", "PE"}
                and leg.action == "SELL"
                and _parse_expiry(leg) == evaluation_date
            ):
                expiring_short_index_qty += leg_quantity(leg)
    expiry_day_extra_elm = (
        _EXPIRY_DAY_INDEX_ELM_RATE * spot_value * expiring_short_index_qty
        if is_index and expiring_short_index_qty > 0
        else 0.0
    )

    distinct_expiries = {_parse_expiry(leg) for leg in active}
    calendar_benefit_lost_on_expiry = (
        len(distinct_expiries) >= 2 and evaluation_date in distinct_expiries
    )

    if expiry_day_extra_elm > 0.0:
        warnings.append(
            "Expiry-day +2% ELM applies to short index options expiring on "
            f"{evaluation_date.isoformat()} (SEBI 2026 expiry-day margin rules)."
        )
    if calendar_benefit_lost_on_expiry:
        warnings.append(
            "Calendar spread margin benefit removed on expiry day — at least one leg "
            "expires today for both index and single-stock derivatives "
            "(SEBI circular dated 5 February 2026, effective May 2026)."
        )

    total_estimated_margin = (
        upfront_premium_required + base_span_elm + expiry_day_extra_elm
    )

    return MarginEstimate(
        upfront_premium_required=float(upfront_premium_required),
        net_credit_received=float(net_credit_received),
        estimated_base_span_elm=float(base_span_elm),
        expiry_day_extra_elm=float(expiry_day_extra_elm),
        calendar_benefit_lost_on_expiry=bool(calendar_benefit_lost_on_expiry),
        total_estimated_margin=float(total_estimated_margin),
        margin_warnings=warnings,
        is_estimate=True,
        disclaimer=MARGIN_DISCLAIMER,
    )


def estimate_2026_transaction_costs(
    legs: list[StrategyLeg],
    spot: float,
    assume_square_off: bool = True,
) -> CostPreview:
    """Estimate round-trip 2026 charges using Budget 2026 STT rates.

    STT is applied to SELL legs: 0.15% of option sale premium and 0.05% of
    futures sale value. When ``assume_square_off`` is False, long ITM options
    held to expiry additionally attract the 0.15% exercise STT on intrinsic
    settlement value.
    """
    active = [leg for leg in legs if leg.enabled]
    order_count = len(active) * (2 if assume_square_off else 1)
    brokerage = _BROKERAGE_PER_ORDER * order_count

    stt = 0.0
    option_turnover = 0.0
    futures_turnover = 0.0
    option_buy_premium = 0.0
    futures_buy_turnover = 0.0

    for leg in active:
        qty = leg_quantity(leg)
        price = max(float(leg.entry_price), 0.0)
        turnover = price * qty

        if leg.instrument_type == "FUT":
            futures_turnover += turnover
            if leg.action == "SELL":
                stt += _STT_FUTURES_SALE_RATE * turnover
            else:
                futures_buy_turnover += turnover
            continue

        option_turnover += turnover
        if leg.action == "SELL":
            stt += _STT_OPTION_SALE_RATE * turnover
        else:
            option_buy_premium += turnover
            if not assume_square_off and leg.strike is not None:
                strike = float(leg.strike)
                if leg.instrument_type == "CE":
                    intrinsic = max(float(spot) - strike, 0.0)
                else:
                    intrinsic = max(strike - float(spot), 0.0)
                if intrinsic > 0.0:
                    stt += _STT_OPTION_EXERCISE_RATE * intrinsic * qty

    exchange_charges = (
        option_turnover * _NSE_OPTION_TXN_RATE
        + futures_turnover * _NSE_FUTURES_TXN_RATE
    )
    sebi_charges = (option_turnover + futures_turnover) * _SEBI_TURNOVER_RATE
    stamp_duty = (
        option_buy_premium * _STAMP_OPTION_BUY_RATE
        + futures_buy_turnover * _STAMP_FUTURES_BUY_RATE
    )
    gst = _GST_RATE * (brokerage + exchange_charges + sebi_charges)

    total_charges = (
        brokerage + stt + exchange_charges + sebi_charges + stamp_duty + gst
    )

    return CostPreview(
        brokerage=float(brokerage),
        stt=float(stt),
        exchange_charges=float(exchange_charges),
        sebi_charges=float(sebi_charges),
        stamp_duty=float(stamp_duty),
        gst=float(gst),
        total_charges=float(total_charges),
        assume_square_off=bool(assume_square_off),
        notes=[
            "Budget 2026 STT (effective 1 April 2026): 0.15% on option sale premium "
            "and exercised options; 0.05% on futures sale.",
            "Brokerage approximated at ₹20 per order leg; NSE/SEBI/stamp and 18% GST "
            "are indicative.",
        ],
        disclaimer=COST_DISCLAIMER,
    )


__all__ = [
    "COST_DISCLAIMER",
    "MARGIN_DISCLAIMER",
    "CostPreview",
    "MarginEstimate",
    "StrategyLeg",
    "estimate_2026_transaction_costs",
    "estimate_strategy_margin",
    "leg_quantity",
]
