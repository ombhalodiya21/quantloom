"""Pure-Decimal Multi-Currency FX & Multi-Asset Margin Engine."""

from __future__ import annotations

from dataclasses import dataclass, field
from decimal import ROUND_HALF_UP, Decimal
from typing import Literal

from ..quant.decimal_utils import ONE, Q4, Q8, ZERO, dec

MarginMode = Literal["CASH", "MIS_INTRADAY", "NFO_SPAN", "BINANCE_PERP"]
SupportedCurrency = Literal["USD", "USDT", "INR"]

# Spot reference conversion factors to USD in pure Decimal (overridable per run).
DEFAULT_FX_USD_RATES: dict[str, Decimal] = {
    "USD": Decimal("1"),
    "USDT": Decimal("1"),
    "USDC": Decimal("1"),
    "INR": Decimal("1") / Decimal("84.0"),
}


def infer_symbol_currency(symbol: str, india_segment: str | None = None) -> str:
    """Infer settlement quote currency for a symbol or Indian exchange segment."""
    if india_segment and (
        india_segment.upper().startswith("NSE") or india_segment.upper().startswith("NFO")
    ):
        return "INR"
    sym = symbol.strip().upper()
    if sym.endswith((".NS", ".BO")) or sym.startswith("^NSE"):
        return "INR"
    if sym.endswith("USDT"):
        return "USDT"
    return "USD"


def convert_currency_dec(
    amount: Decimal | float | str,
    from_currency: str,
    to_currency: str,
    fx_usd_rates: dict[str, Decimal] | None = None,
) -> Decimal:
    """Convert an exact Decimal amount between INR, USD, and USDT via USD pivot."""
    amt = dec(amount)
    src = from_currency.strip().upper()
    dst = to_currency.strip().upper()
    if src == dst or amt == ZERO:
        return amt
    rates = {**DEFAULT_FX_USD_RATES, **(fx_usd_rates or {})}
    if src not in rates:
        raise ValueError(f"Unsupported source currency '{src}'.")
    if dst not in rates:
        raise ValueError(f"Unsupported target currency '{dst}'.")
    usd_val = amt * rates[src]
    converted = usd_val / rates[dst]
    return converted.quantize(Q8, rounding=ROUND_HALF_UP)


@dataclass(frozen=True)
class MarginRequirement:
    mode: MarginMode
    asset_currency: str
    base_currency: str
    leverage: Decimal
    notional_base: Decimal
    initial_margin_base: Decimal
    maintenance_margin_base: Decimal


def estimate_margin_requirement(
    *,
    notional: Decimal | float | str,
    margin_mode: MarginMode,
    asset_currency: str,
    base_currency: str,
    leverage: Decimal | float | str = ONE,
    span_pct: Decimal | float | str = Decimal("0.16"),
    exposure_pct: Decimal | float | str = Decimal("0.03"),
    mis_leverage: Decimal | float | str = Decimal("5"),
    fx_usd_rates: dict[str, Decimal] | None = None,
) -> MarginRequirement:
    """Compute exact Decimal initial & maintenance margin converted into base_currency."""
    notional_d = max(ZERO, dec(notional))
    notional_base = convert_currency_dec(
        notional_d,
        asset_currency,
        base_currency,
        fx_usd_rates=fx_usd_rates,
    )

    if margin_mode == "CASH":
        return MarginRequirement(
            mode="CASH",
            asset_currency=asset_currency,
            base_currency=base_currency,
            leverage=ONE,
            notional_base=notional_base,
            initial_margin_base=notional_base,
            maintenance_margin_base=ZERO,
        )

    if margin_mode == "MIS_INTRADAY":
        lev = max(ONE, min(Decimal("10"), dec(mis_leverage)))
        init_m = (notional_base / lev).quantize(Q4, rounding=ROUND_HALF_UP)
        maint_m = (init_m * Decimal("0.5")).quantize(Q4, rounding=ROUND_HALF_UP)
        return MarginRequirement(
            mode="MIS_INTRADAY",
            asset_currency=asset_currency,
            base_currency=base_currency,
            leverage=lev,
            notional_base=notional_base,
            initial_margin_base=init_m,
            maintenance_margin_base=maint_m,
        )

    if margin_mode == "NFO_SPAN":
        span_d = max(Decimal("0.05"), dec(span_pct))
        exp_d = max(ZERO, dec(exposure_pct))
        total_pct = span_d + exp_d
        lev = (ONE / total_pct).quantize(Q4, rounding=ROUND_HALF_UP)
        init_m = (notional_base * total_pct).quantize(Q4, rounding=ROUND_HALF_UP)
        maint_m = (notional_base * span_d).quantize(Q4, rounding=ROUND_HALF_UP)
        return MarginRequirement(
            mode="NFO_SPAN",
            asset_currency=asset_currency,
            base_currency=base_currency,
            leverage=lev,
            notional_base=notional_base,
            initial_margin_base=init_m,
            maintenance_margin_base=maint_m,
        )

    # BINANCE_PERP
    lev = max(ONE, min(Decimal("20"), dec(leverage)))
    init_m = (notional_base / lev).quantize(Q4, rounding=ROUND_HALF_UP)
    maint_m = (init_m * Decimal("0.5")).quantize(Q4, rounding=ROUND_HALF_UP)
    return MarginRequirement(
        mode="BINANCE_PERP",
        asset_currency=asset_currency,
        base_currency=base_currency,
        leverage=lev,
        notional_base=notional_base,
        initial_margin_base=init_m,
        maintenance_margin_base=maint_m,
    )


@dataclass
class MultiCurrencyLedger:
    """Decimal portfolio ledger supporting multi-currency balances and base consolidation."""

    base_currency: str = "USD"
    cash_by_currency: dict[str, Decimal] = field(default_factory=dict)
    margin_used_by_symbol: dict[str, Decimal] = field(default_factory=dict)
    fx_usd_rates: dict[str, Decimal] = field(default_factory=lambda: dict(DEFAULT_FX_USD_RATES))

    def __post_init__(self) -> None:
        self.base_currency = self.base_currency.strip().upper()
        self.cash_by_currency = {
            k.strip().upper(): dec(v) for k, v in self.cash_by_currency.items()
        }
        merged_rates = dict(DEFAULT_FX_USD_RATES)
        for k, v in (self.fx_usd_rates or {}).items():
            merged_rates[k.strip().upper()] = dec(v)
        self.fx_usd_rates = merged_rates

    def deposit(self, currency: str, amount: Decimal | float | str) -> Decimal:
        ccy = currency.strip().upper()
        nxt = self.cash_by_currency.get(ccy, ZERO) + dec(amount)
        self.cash_by_currency[ccy] = nxt
        return nxt

    def total_cash_base(self) -> Decimal:
        total = ZERO
        for ccy, bal in self.cash_by_currency.items():
            total += convert_currency_dec(
                bal,
                ccy,
                self.base_currency,
                fx_usd_rates=self.fx_usd_rates,
            )
        return total.quantize(Q4, rounding=ROUND_HALF_UP)

    def total_margin_used_base(self) -> Decimal:
        return sum(self.margin_used_by_symbol.values(), ZERO).quantize(Q4, rounding=ROUND_HALF_UP)

    def free_margin_base(self, unrealized_base: Decimal = ZERO) -> Decimal:
        equity = self.total_cash_base() + unrealized_base
        return max(ZERO, equity - self.total_margin_used_base()).quantize(
            Q4, rounding=ROUND_HALF_UP
        )

    def reserve_margin(self, symbol: str, margin_base: Decimal) -> None:
        sym = symbol.strip().upper()
        self.margin_used_by_symbol[sym] = (
            self.margin_used_by_symbol.get(sym, ZERO) + max(ZERO, margin_base)
        )

    def release_margin(self, symbol: str, ratio_closed: Decimal = ONE) -> None:
        sym = symbol.strip().upper()
        cur = self.margin_used_by_symbol.get(sym, ZERO)
        if cur <= ZERO or ratio_closed >= ONE:
            self.margin_used_by_symbol.pop(sym, None)
            return
        rem = (cur * max(ZERO, ONE - ratio_closed)).quantize(Q4, rounding=ROUND_HALF_UP)
        if rem <= ZERO:
            self.margin_used_by_symbol.pop(sym, None)
        else:
            self.margin_used_by_symbol[sym] = rem
