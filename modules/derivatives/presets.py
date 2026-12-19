"""One-click institutional F&O strategy presets.

Presets snap to real strikes, last-traded prices, and implied volatilities from
the active option-chain rows. Lot sizes are supplied by the caller (resolved
from the ``ContractMaster``) and are never hardcoded here.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from pydantic import BaseModel, ConfigDict

from modules.derivatives.margin_estimator import StrategyLeg


class StrategyPresetMeta(BaseModel):
    """Metadata for one-click strategy templates exposed by the REST API."""

    model_config = ConfigDict(extra="forbid")

    id: str
    name: str
    bias: str
    risk_profile: str
    description: str


_PRESET_DEFINITIONS: tuple[StrategyPresetMeta, ...] = (
    StrategyPresetMeta(
        id="iron_condor",
        name="Iron Condor",
        bias="Neutral / Range-bound",
        risk_profile="Defined risk, capped reward",
        description=(
            "Sell OTM CE and PE two strikes away from ATM and buy further OTM "
            "wings four strikes away to cap tail risk."
        ),
    ),
    StrategyPresetMeta(
        id="short_strangle",
        name="Short Strangle",
        bias="Neutral / Low volatility",
        risk_profile="Undefined risk, premium collection",
        description=(
            "Sell OTM call and put roughly two strikes away from ATM to collect "
            "theta while keeping a wide profit zone."
        ),
    ),
    StrategyPresetMeta(
        id="iron_fly",
        name="Iron Fly",
        bias="Neutral / Pin risk",
        risk_profile="Defined risk, high theta",
        description=(
            "Sell ATM CE and PE and buy OTM wings three strikes away for a "
            "defined-risk short-volatility structure."
        ),
    ),
    StrategyPresetMeta(
        id="bull_call_spread",
        name="Bull Call Spread",
        bias="Bullish",
        risk_profile="Defined risk, limited reward",
        description=(
            "Buy ATM call and sell an OTM call roughly two strikes higher to "
            "finance the debit."
        ),
    ),
    StrategyPresetMeta(
        id="bear_put_spread",
        name="Bear Put Spread",
        bias="Bearish",
        risk_profile="Defined risk, limited reward",
        description=(
            "Buy ATM put and sell an OTM put roughly two strikes lower to "
            "finance the debit."
        ),
    ),
    StrategyPresetMeta(
        id="call_calendar_spread",
        name="Call Calendar Spread",
        bias="Neutral / Term-structure",
        risk_profile="Defined risk, multi-expiry",
        description=(
            "Sell the near-expiry ATM call and buy the far-expiry ATM call to "
            "harvest calendar term-structure decay."
        ),
    ),
)

PRESET_IDS: tuple[str, ...] = tuple(item.id for item in _PRESET_DEFINITIONS)


def list_presets() -> list[StrategyPresetMeta]:
    """Return a copy of the supported preset metadata list."""
    return [item.model_copy() for item in _PRESET_DEFINITIONS]


def _field(obj: Any, key: str, default: Any = None) -> Any:
    if obj is None:
        return default
    if isinstance(obj, Mapping):
        return obj.get(key, default)
    return getattr(obj, key, default)


def _normalize_rows(chain_rows: list[dict[str, Any]]) -> list[Any]:
    rows = [row for row in chain_rows if row is not None]
    rows.sort(key=lambda row: float(_field(row, "strike", 0.0) or 0.0))
    return rows


def _clamp_index(index: int, count: int) -> int:
    return min(max(index, 0), count - 1)


def _entry_price(row: Any, side: str) -> float:
    leg = _field(row, side.lower())
    price = _field(leg, "ltp", 0.0) if leg is not None else 0.0
    try:
        value = float(price) if price is not None else 0.0
    except (TypeError, ValueError):
        value = 0.0
    return max(value, 0.0)


def _leg_iv(row: Any, side: str) -> float | None:
    leg = _field(row, side.lower())
    iv = _field(leg, "iv") if leg is not None else None
    if iv is None:
        return None
    try:
        value = float(iv)
    except (TypeError, ValueError):
        return None
    return value if value >= 0.0 else None


def _option_leg(
    leg_id: str,
    action: str,
    side: str,
    row: Any,
    expiry: str,
    lot_size: int,
) -> StrategyLeg:
    strike = float(_field(row, "strike", 0.0) or 0.0)
    return StrategyLeg(
        leg_id=leg_id,
        instrument_type=side,  # type: ignore[arg-type]
        action=action,  # type: ignore[arg-type]
        strike=strike,
        expiry=expiry,
        lots=1,
        lot_size=lot_size,
        entry_price=_entry_price(row, side),
        iv=_leg_iv(row, side),
        enabled=True,
    )


def build_preset_legs(
    preset_id: str,
    spot: float,
    chain_rows: list[dict[str, Any]],
    near_expiry: str,
    far_expiry: str | None,
    lot_size: int,
) -> list[StrategyLeg]:
    """Build preset legs snapped to real strikes and LTPs from ``chain_rows``."""
    normalized_id = str(preset_id or "").strip().lower()
    if normalized_id not in PRESET_IDS:
        raise ValueError(f"Unsupported strategy preset: {preset_id!r}")
    if lot_size <= 0:
        raise ValueError("lot_size must be a positive integer")
    if spot <= 0:
        raise ValueError("spot must be positive")

    rows = _normalize_rows(chain_rows)
    if not rows:
        raise ValueError("chain_rows must contain at least one strike row")
    if not near_expiry:
        raise ValueError("near_expiry is required")

    strikes = [float(_field(row, "strike", 0.0) or 0.0) for row in rows]
    count = len(rows)
    atm_index = min(
        range(count),
        key=lambda idx: (abs(strikes[idx] - float(spot)), strikes[idx]),
    )

    def row_at(offset: int) -> Any:
        return rows[_clamp_index(atm_index + offset, count)]

    def make_legs(specs: list[tuple[str, str, Any, str]]) -> list[StrategyLeg]:
        built: list[StrategyLeg] = []
        for index, (action, side, row, expiry) in enumerate(specs, start=1):
            built.append(
                _option_leg(
                    f"{normalized_id}-leg-{index}",
                    action,
                    side,
                    row,
                    expiry,
                    int(lot_size),
                )
            )
        return built

    if normalized_id == "iron_condor":
        return make_legs(
            [
                ("SELL", "CE", row_at(2), near_expiry),
                ("BUY", "CE", row_at(4), near_expiry),
                ("SELL", "PE", row_at(-2), near_expiry),
                ("BUY", "PE", row_at(-4), near_expiry),
            ]
        )

    if normalized_id == "short_strangle":
        return make_legs(
            [
                ("SELL", "CE", row_at(2), near_expiry),
                ("SELL", "PE", row_at(-2), near_expiry),
            ]
        )

    if normalized_id == "iron_fly":
        return make_legs(
            [
                ("SELL", "CE", row_at(0), near_expiry),
                ("SELL", "PE", row_at(0), near_expiry),
                ("BUY", "CE", row_at(3), near_expiry),
                ("BUY", "PE", row_at(-3), near_expiry),
            ]
        )

    if normalized_id == "bull_call_spread":
        return make_legs(
            [
                ("BUY", "CE", row_at(0), near_expiry),
                ("SELL", "CE", row_at(2), near_expiry),
            ]
        )

    if normalized_id == "bear_put_spread":
        return make_legs(
            [
                ("BUY", "PE", row_at(0), near_expiry),
                ("SELL", "PE", row_at(-2), near_expiry),
            ]
        )

    if normalized_id == "call_calendar_spread":
        if not far_expiry:
            raise ValueError("far_expiry is required for call_calendar_spread")
        return make_legs(
            [
                ("SELL", "CE", row_at(0), near_expiry),
                ("BUY", "CE", row_at(0), str(far_expiry)),
            ]
        )

    raise ValueError(f"Unsupported strategy preset: {preset_id!r}")


__all__ = [
    "PRESET_IDS",
    "StrategyPresetMeta",
    "build_preset_legs",
    "list_presets",
]
