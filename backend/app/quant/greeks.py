"""Black-Scholes Options Greeks & NFO Options Chain generator with strict Decimal arithmetic."""

from __future__ import annotations

import hashlib
import json
from datetime import UTC, datetime, timedelta
from decimal import ROUND_HALF_UP, Decimal
from typing import Any, Literal

from ..execution.reconciler import to_decimal
from ..quant_math.black_scholes import compute_black_scholes_greeks

_ZERO = Decimal("0")
_ONE = Decimal("1")
_HUNDRED = Decimal("100")
_Q2 = Decimal("0.01")
_Q4 = Decimal("0.0001")


def _num(val: Decimal, *, places: Decimal = _Q2) -> int | float:
    return json.loads(str(val.quantize(places, rounding=ROUND_HALF_UP)))  # type: ignore[no-any-return]


def _default_spot_and_step(symbol: str) -> tuple[Decimal, Decimal]:
    sym = symbol.strip().upper()
    if "BANKNIFTY" in sym:
        return Decimal("51840"), Decimal("100")
    if "FINNIFTY" in sym:
        return Decimal("23650"), Decimal("50")
    if "NIFTY" in sym:
        return Decimal("24350"), Decimal("50")
    if "RELIANCE" in sym:
        return Decimal("2960"), Decimal("20")
    if "TCS" in sym:
        return Decimal("4120"), Decimal("20")
    if "HDFCBANK" in sym:
        return Decimal("1740"), Decimal("10")
    if "BTC" in sym:
        return Decimal("94500"), Decimal("500")
    if "ETH" in sym:
        return Decimal("3420"), Decimal("50")
    return Decimal("225"), Decimal("5")


def compute_option_greeks_decimal(
    *,
    spot: Decimal,
    strike: Decimal,
    rate: Decimal = Decimal("0.065"),
    volatility: Decimal = Decimal("0.18"),
    days_to_expiry: Decimal = Decimal("14"),
    option_type: str = "call",
    dividend_yield: Decimal = Decimal("0.01"),
) -> dict[str, Decimal]:
    """Compute analytical BSM price and Greeks returned strictly as Decimals."""
    opt: Literal["call", "put"] = "put" if option_type.strip().lower() == "put" else "call"
    res = compute_black_scholes_greeks(
        spot=json.loads(str(spot)),
        strike=json.loads(str(strike)),
        rate=json.loads(str(rate)),
        volatility=json.loads(str(volatility)),
        days_to_expiry=json.loads(str(days_to_expiry)),
        option_type=opt,
        dividend_yield=json.loads(str(dividend_yield)),
    )
    return {
        "price": to_decimal(res.price),
        "delta": to_decimal(res.delta),
        "gamma": to_decimal(res.gamma),
        "vega": to_decimal(res.vega),
        "theta": to_decimal(res.theta),
        "rho": to_decimal(res.rho),
        "intrinsic_value": to_decimal(res.intrinsic_value),
        "time_value": to_decimal(res.time_value),
    }


def _next_thursday_iso(now_utc: datetime) -> str:
    days_ahead = (3 - now_utc.weekday()) % 7
    if days_ahead == 0:
        days_ahead = 7
    return (now_utc + timedelta(days=days_ahead)).date().isoformat()


def build_nfo_options_chain(
    *,
    symbol: str,
    spot_override: Decimal | None = None,
    days_to_expiry: int = 7,
    strikes_each_side: int = 6,
) -> dict[str, Any]:
    """Build an analytical NFO/Derivatives Options Chain with Black-Scholes Greeks & PCR."""
    clean_sym = symbol.strip().upper() or "NIFTY50"
    default_spot, step = _default_spot_and_step(clean_sym)
    spot = spot_override if (spot_override is not None and spot_override > _ZERO) else default_spot
    atm = ((spot / step).quantize(Decimal("1"), rounding=ROUND_HALF_UP)) * step

    now_utc = datetime.now(UTC)
    expiry = _next_thursday_iso(now_utc)
    rate = Decimal("0.068")
    dte = Decimal(max(1, days_to_expiry))

    seed_bytes = hashlib.sha256(clean_sym.encode("utf-8")).digest()
    base_iv = Decimal("0.145") + Decimal(seed_bytes[0] % 9) * Decimal("0.006")

    rows: list[dict[str, Any]] = []
    total_call_oi = _ZERO
    total_put_oi = _ZERO
    total_call_vol = _ZERO
    total_put_vol = _ZERO

    for offset in range(-strikes_each_side, strikes_each_side + 1):
        strike = atm + step * Decimal(offset)
        if strike <= _ZERO:
            continue
        moneyness = abs(spot - strike) / spot
        skew_adj = (Decimal("-0.008") if offset > 0 else Decimal("0.014")) * Decimal(abs(offset))
        call_iv = max(
            Decimal("0.08"),
            base_iv + moneyness * Decimal("0.22") + skew_adj * Decimal("0.3"),
        )
        put_iv = max(
            Decimal("0.08"),
            base_iv + moneyness * Decimal("0.26") + abs(skew_adj) * Decimal("0.4"),
        )

        call_g = compute_option_greeks_decimal(
            spot=spot,
            strike=strike,
            rate=rate,
            volatility=call_iv,
            days_to_expiry=dte,
            option_type="call",
        )
        put_g = compute_option_greeks_decimal(
            spot=spot,
            strike=strike,
            rate=rate,
            volatility=put_iv,
            days_to_expiry=dte,
            option_type="put",
        )

        # Deterministic institutional OI distribution peaked around ATM & OTM walls
        dist = Decimal(abs(offset))
        call_oi = (
            Decimal("125000")
            + Decimal(max(0, offset)) * Decimal("42000")
            - dist * dist * Decimal("3500")
            + Decimal(seed_bytes[(offset + 10) % 32] * 350)
        )
        put_oi = (
            Decimal("142000")
            + Decimal(max(0, -offset)) * Decimal("48000")
            - dist * dist * Decimal("3200")
            + Decimal(seed_bytes[(offset + 21) % 32] * 380)
        )
        call_oi = max(Decimal("12000"), call_oi)
        put_oi = max(Decimal("15000"), put_oi)

        call_chg = Decimal(int(seed_bytes[(offset + 5) % 32]) - 110) * Decimal("210")
        put_chg = Decimal(int(seed_bytes[(offset + 15) % 32]) - 95) * Decimal("230")
        call_vol = (call_oi * Decimal("1.45")).quantize(Decimal("1"), rounding=ROUND_HALF_UP)
        put_vol = (put_oi * Decimal("1.52")).quantize(Decimal("1"), rounding=ROUND_HALF_UP)

        total_call_oi += call_oi
        total_put_oi += put_oi
        total_call_vol += call_vol
        total_put_vol += put_vol

        rows.append(
            {
                "strike": _num(strike, places=_Q2),
                "expiry": expiry,
                "spot": _num(spot, places=_Q2),
                "call_ltp": _num(max(Decimal("0.05"), call_g["price"]), places=_Q2),
                "call_oi": int(call_oi),
                "call_change_oi": int(call_chg),
                "call_iv": _num(call_iv * _HUNDRED, places=_Q2),
                "call_delta": _num(call_g["delta"], places=_Q4),
                "call_gamma": _num(call_g["gamma"], places=_Q4),
                "call_theta": _num(call_g["theta"], places=_Q2),
                "call_vega": _num(call_g["vega"], places=_Q2),
                "put_ltp": _num(max(Decimal("0.05"), put_g["price"]), places=_Q2),
                "put_oi": int(put_oi),
                "put_change_oi": int(put_chg),
                "put_iv": _num(put_iv * _HUNDRED, places=_Q2),
                "put_delta": _num(put_g["delta"], places=_Q4),
                "put_gamma": _num(put_g["gamma"], places=_Q4),
                "put_theta": _num(put_g["theta"], places=_Q2),
                "put_vega": _num(put_g["vega"], places=_Q2),
            }
        )

    pcr_oi = (total_put_oi / total_call_oi) if total_call_oi > _ZERO else _ONE
    pcr_vol = (total_put_vol / total_call_vol) if total_call_vol > _ZERO else _ONE

    return {
        "symbol": clean_sym,
        "spot": _num(spot, places=_Q2),
        "atm_strike": _num(atm, places=_Q2),
        "expiry": expiry,
        "pcr_oi": _num(pcr_oi, places=_Q4),
        "pcr_volume": _num(pcr_vol, places=_Q4),
        "total_call_oi": int(total_call_oi),
        "total_put_oi": int(total_put_oi),
        "rows": rows,
    }
