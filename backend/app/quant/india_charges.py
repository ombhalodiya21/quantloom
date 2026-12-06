"""Exact Decimal statutory charges calculator for Indian equities & F&O (April 2026 STT)."""

from __future__ import annotations

from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal
from typing import Literal

IndiaSegment = Literal["NSE_EQ_CNC", "NSE_EQ_MIS", "NFO_FUT", "NFO_OPT"]
SUPPORTED_INDIA_SEGMENTS = frozenset({"NSE_EQ_CNC", "NSE_EQ_MIS", "NFO_FUT", "NFO_OPT"})

_ZERO = Decimal("0")
_ONE_RUPEE = Decimal("1")
_ONE_PAISA = Decimal("0.01")
_GST_RATE = Decimal("0.18")
_SEBI_RATE = Decimal("0.000001")  # INR 10 per crore (0.0001%)

# April 2026 STT rates (Securities Transaction Tax rounded to nearest Rupee)
_STT_RATES: dict[str, tuple[Decimal, Decimal]] = {
    # segment: (buy_rate, sell_rate)
    "NSE_EQ_CNC": (Decimal("0.001"), Decimal("0.001")),      # 0.1% both buy & sell
    "NSE_EQ_MIS": (_ZERO, Decimal("0.00025")),               # 0.025% sell only
    "NFO_FUT": (_ZERO, Decimal("0.0005")),                   # 0.05% sell only (Apr 2026)
    "NFO_OPT": (_ZERO, Decimal("0.0015")),                   # 0.15% option premium sell (Apr 2026)
}
_ITM_EXERCISE_STT_RATE = Decimal("0.0015")  # 0.15% on exercised ITM buyer

_EXCHANGE_TXN_RATES: dict[str, Decimal] = {
    "NSE_EQ_CNC": Decimal("0.0000297"),
    "NSE_EQ_MIS": Decimal("0.0000297"),
    "NFO_FUT": Decimal("0.0000173"),
    "NFO_OPT": Decimal("0.0003503"),
}

_STAMP_BUY_RATES: dict[str, Decimal] = {
    "NSE_EQ_CNC": Decimal("0.00015"),  # 0.015%
    "NSE_EQ_MIS": Decimal("0.00003"),  # 0.003%
    "NFO_FUT": Decimal("0.00002"),     # 0.002%
    "NFO_OPT": Decimal("0.00003"),     # 0.003%
}


@dataclass(frozen=True, slots=True)
class IndiaChargeBreakdown:
    segment: str
    side: str
    notional: Decimal
    brokerage: Decimal
    stt: Decimal
    exchange_txn: Decimal
    sebi_fee: Decimal
    stamp_duty: Decimal
    gst: Decimal
    total_charges: Decimal


def _round_rupee(amount: Decimal) -> Decimal:
    return amount.quantize(_ONE_RUPEE, rounding=ROUND_HALF_UP)


def _round_paisa(amount: Decimal) -> Decimal:
    return amount.quantize(_ONE_PAISA, rounding=ROUND_HALF_UP)


def _default_brokerage(segment: str, notional: Decimal) -> Decimal:
    if notional <= _ZERO:
        return _ZERO
    if segment == "NSE_EQ_CNC":
        return _ZERO
    if segment == "NSE_EQ_MIS":
        pct_cap = _round_paisa(notional * Decimal("0.0003"))
        return min(Decimal("20.00"), pct_cap)
    return Decimal("20.00")


def calculate_india_charges(
    *,
    segment: str,
    side: str,
    notional: Decimal | str | int,
    brokerage: Decimal | str | int | None = None,
    exercised_itm: bool = False,
) -> IndiaChargeBreakdown:
    """Compute exact April 2026 Indian brokerage and statutory taxes strictly in Decimal."""
    clean_seg = segment.strip().upper()
    if clean_seg not in SUPPORTED_INDIA_SEGMENTS:
        raise ValueError(
            f"Unsupported India segment '{segment}'. "
            f"Expected one of {sorted(SUPPORTED_INDIA_SEGMENTS)}."
        )
    clean_side = side.strip().upper()
    if clean_side not in {"BUY", "SELL"}:
        raise ValueError(f"side must be 'BUY' or 'SELL', got '{side}'.")

    gross = notional if isinstance(notional, Decimal) else Decimal(str(notional))
    if gross <= _ZERO:
        return IndiaChargeBreakdown(
            segment=clean_seg,
            side=clean_side,
            notional=_ZERO,
            brokerage=_ZERO,
            stt=_ZERO,
            exchange_txn=_ZERO,
            sebi_fee=_ZERO,
            stamp_duty=_ZERO,
            gst=_ZERO,
            total_charges=_ZERO,
        )

    brok_d = (
        (brokerage if isinstance(brokerage, Decimal) else Decimal(str(brokerage)))
        if brokerage is not None
        else _default_brokerage(clean_seg, gross)
    )
    brok_d = max(_ZERO, _round_paisa(brok_d))

    buy_stt_rate, sell_stt_rate = _STT_RATES[clean_seg]
    if clean_seg == "NFO_OPT" and clean_side == "BUY" and exercised_itm:
        raw_stt = gross * _ITM_EXERCISE_STT_RATE
    elif clean_side == "BUY":
        raw_stt = gross * buy_stt_rate
    else:
        raw_stt = gross * sell_stt_rate
    stt_d = _round_rupee(raw_stt)

    exch_d = _round_paisa(gross * _EXCHANGE_TXN_RATES[clean_seg])
    sebi_d = _round_paisa(gross * _SEBI_RATE)
    stamp_d = (
        _round_rupee(gross * _STAMP_BUY_RATES[clean_seg])
        if clean_side == "BUY"
        else _ZERO
    )
    gst_d = _round_paisa((brok_d + exch_d + sebi_d) * _GST_RATE)
    total_d = brok_d + stt_d + exch_d + sebi_d + stamp_d + gst_d

    return IndiaChargeBreakdown(
        segment=clean_seg,
        side=clean_side,
        notional=gross,
        brokerage=brok_d,
        stt=stt_d,
        exchange_txn=exch_d,
        sebi_fee=sebi_d,
        stamp_duty=stamp_d,
        gst=gst_d,
        total_charges=total_d,
    )
