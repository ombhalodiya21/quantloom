"""Pure, deterministic fundamental ratio, forensic, and valuation-band engine.

No I/O, no clock, no randomness: every function here is a pure transformation
of normalized :class:`FinancialPeriod` records and daily bars so unit tests can
assert exact hand-computed values.
"""

from __future__ import annotations

import statistics
from datetime import UTC, datetime
from typing import Any

from modules.fundamentals.normalize import (
    FinancialPeriod,
    ForensicFlag,
    KeyRatios,
    ValuationBand,
)

# Sector substrings that make leverage / interest-coverage checks not meaningful.
_BANKING_SECTOR_HINTS = ("bank", "financ")
_DAYS_PER_YEAR = 365.25


def _ratio_value(ratios: KeyRatios | dict[str, float | None], key: str) -> float | None:
    if isinstance(ratios, KeyRatios):
        value = getattr(ratios, key, None)
    else:
        value = ratios.get(key)
    return None if value is None else float(value)


def _clean(value: float | None, digits: int = 4) -> float | None:
    if value is None:
        return None
    if value != value or value in (float("inf"), float("-inf")):
        return None
    return round(float(value), digits)


def _ordered(periods: list[FinancialPeriod]) -> list[FinancialPeriod]:
    return sorted(periods, key=lambda item: item.period_end)


def _fcf(period: FinancialPeriod) -> float | None:
    if period.free_cash_flow is not None:
        return period.free_cash_flow
    if period.operating_cash_flow is not None and period.capex is not None:
        return period.operating_cash_flow - abs(period.capex)
    return None


def _cagr(periods: list[FinancialPeriod], field: str) -> float | None:
    """Annualized growth from the earliest available period up to ~3 years back."""
    points = [
        (item.period_end, getattr(item, field))
        for item in periods
        if getattr(item, field) is not None
    ]
    points = [(end, float(value)) for end, value in points if float(value) > 0]
    if len(points) < 2:
        return None
    latest_end, latest_val = points[-1]
    base_index = -4 if len(points) >= 4 else 0
    base_end, base_val = points[base_index]
    years = (
        datetime.fromisoformat(latest_end) - datetime.fromisoformat(base_end)
    ).days / _DAYS_PER_YEAR
    if years < 0.75 or base_val <= 0:
        return None
    try:
        growth = (latest_val / base_val) ** (1.0 / years) - 1.0
    except (OverflowError, ZeroDivisionError, ValueError):
        return None
    return _clean(growth * 100.0)


def compute_ratios(
    annual: list[FinancialPeriod],
    quarterly: list[FinancialPeriod],
) -> dict[str, float | None]:
    """Compute key quality/profitability ratios from normalized periods.

    * ``roe_pct`` = Net Income / Shareholders' Equity * 100
    * ``roce_pct`` = EBIT / (Total Assets - Current Liabilities) * 100
    * ``debt_to_equity`` = Total Debt / Shareholders' Equity
    * ``interest_coverage`` = EBIT / Interest Expense
    * ``cfo_to_pat_pct`` = 3Y cumulative CFO / 3Y cumulative PAT * 100 (PAT > 0)
    * ``fcf_conversion_pct`` = latest FCF / latest Net Income * 100
    * ``revenue_cagr_3y_pct`` / ``pat_cagr_3y_pct`` = ~3Y CAGR
    """
    ordered_annual = _ordered(annual)
    _ = quarterly  # Quarterly data is accepted for future ratio extensions.

    ratios: dict[str, float | None] = {
        "roe_pct": None,
        "roce_pct": None,
        "debt_to_equity": None,
        "interest_coverage": None,
        "fcf_conversion_pct": None,
        "cfo_to_pat_pct": None,
        "revenue_cagr_3y_pct": None,
        "pat_cagr_3y_pct": None,
    }
    if not ordered_annual:
        return ratios

    latest = ordered_annual[-1]

    # ROE
    if latest.net_income is not None and latest.shareholders_equity is not None:
        if latest.shareholders_equity > 0:
            ratios["roe_pct"] = _clean(
                latest.net_income / latest.shareholders_equity * 100.0
            )

    # ROCE (return on capital employed)
    if latest.ebit is not None and latest.total_assets is not None:
        current_liabilities = latest.current_liabilities
        if current_liabilities is not None:
            capital_employed = latest.total_assets - current_liabilities
            if capital_employed > 0:
                ratios["roce_pct"] = _clean(latest.ebit / capital_employed * 100.0)

    # Debt-to-equity (reported as a multiple, not a percentage)
    if latest.total_debt is not None and latest.shareholders_equity is not None:
        if latest.shareholders_equity > 0:
            ratios["debt_to_equity"] = _clean(
                latest.total_debt / latest.shareholders_equity
            )

    # Interest coverage
    if latest.ebit is not None and latest.interest_expense is not None:
        if latest.interest_expense > 0:
            ratios["interest_coverage"] = _clean(
                latest.ebit / latest.interest_expense
            )

    # 3-year cumulative CFO / PAT
    window = ordered_annual[-3:]
    cfo_values = [
        item.operating_cash_flow
        for item in window
        if item.operating_cash_flow is not None
    ]
    pat_values = [item.net_income for item in window if item.net_income is not None]
    if cfo_values and pat_values:
        cfo_sum = sum(cfo_values)
        pat_sum = sum(pat_values)
        if pat_sum > 0:
            ratios["cfo_to_pat_pct"] = _clean(cfo_sum / pat_sum * 100.0)

    # Latest FCF conversion
    fcf = _fcf(latest)
    if fcf is not None and latest.net_income is not None and latest.net_income > 0:
        ratios["fcf_conversion_pct"] = _clean(fcf / latest.net_income * 100.0)

    ratios["revenue_cagr_3y_pct"] = _cagr(ordered_annual, "revenue")
    ratios["pat_cagr_3y_pct"] = _cagr(ordered_annual, "net_income")
    return ratios


def is_banking_or_financial(sector: str | None) -> bool:
    """True for Banking/Financial sector labels where leverage checks do not apply."""
    if not sector:
        return False
    normalized = sector.casefold()
    return any(hint in normalized for hint in _BANKING_SECTOR_HINTS)


def _fmt_pct(value: float | None) -> str:
    return "n/a" if value is None else f"{value:,.1f}%"


def _fmt_x(value: float | None) -> str:
    return "n/a" if value is None else f"{value:,.2f}x"


def evaluate_forensic_flags(
    ratios: KeyRatios | dict[str, float | None],
    annual: list[FinancialPeriod],
    sector: str | None,
    recent_insider_count: int,
) -> list[ForensicFlag]:
    """Run the five deterministic forensic quality checks."""
    flags: list[ForensicFlag] = []

    # 1. Cash quality: CFO / PAT
    cfo_to_pat = _ratio_value(ratios, "cfo_to_pat_pct")
    if cfo_to_pat is None:
        flags.append(
            ForensicFlag(
                code="CASH_QUALITY",
                label="Cash Quality (CFO/PAT)",
                severity="na",
                value_display="n/a",
                explanation="Operating cash flow or profit is unavailable for a 3-year comparison.",
            )
        )
    elif cfo_to_pat < 70.0:
        flags.append(
            ForensicFlag(
                code="CASH_QUALITY",
                label="Cash Quality (CFO/PAT)",
                severity="red_flag",
                value_display=_fmt_pct(cfo_to_pat),
                explanation="3Y cumulative operating cash flow is below 70% of reported profit.",
            )
        )
    elif cfo_to_pat < 85.0:
        flags.append(
            ForensicFlag(
                code="CASH_QUALITY",
                label="Cash Quality (CFO/PAT)",
                severity="watch",
                value_display=_fmt_pct(cfo_to_pat),
                explanation="3Y cash conversion sits between 70% and 85% of reported profit.",
            )
        )
    else:
        flags.append(
            ForensicFlag(
                code="CASH_QUALITY",
                label="Cash Quality (CFO/PAT)",
                severity="pass",
                value_display=_fmt_pct(cfo_to_pat),
                explanation="3Y cumulative operating cash flow is at least 85% of reported profit.",
            )
        )

    # 2. Receivables divergence (YoY receivables growth vs YoY revenue growth)
    ordered_annual = _ordered(annual)
    divergence_flag: ForensicFlag
    if len(ordered_annual) >= 2:
        current, previous = ordered_annual[-1], ordered_annual[-2]
        recv_now, recv_prev = current.accounts_receivable, previous.accounts_receivable
        rev_now, rev_prev = current.revenue, previous.revenue
        if (
            recv_now is not None
            and recv_prev is not None
            and recv_prev > 0
            and rev_now is not None
            and rev_prev is not None
            and rev_prev > 0
        ):
            recv_growth = (recv_now - recv_prev) / recv_prev * 100.0
            rev_growth = (rev_now - rev_prev) / rev_prev * 100.0
            divergence = recv_growth - rev_growth
            display = (
                f"Recv {recv_growth:+.1f}% vs Rev {rev_growth:+.1f}% "
                f"(Δ {divergence:+.1f}pp)"
            )
            if divergence > 15.0:
                divergence_flag = ForensicFlag(
                    code="RECEIVABLES_DIVERGENCE",
                    label="Receivables Divergence",
                    severity="red_flag",
                    value_display=display,
                    explanation="Receivables are growing more than 15pp faster than revenue YoY.",
                )
            elif divergence > 5.0:
                divergence_flag = ForensicFlag(
                    code="RECEIVABLES_DIVERGENCE",
                    label="Receivables Divergence",
                    severity="watch",
                    value_display=display,
                    explanation=(
                        "Receivables are growing faster than revenue YoY; "
                        "monitor collections."
                    ),
                )
            else:
                divergence_flag = ForensicFlag(
                    code="RECEIVABLES_DIVERGENCE",
                    label="Receivables Divergence",
                    severity="pass",
                    value_display=display,
                    explanation="Receivables growth is in line with revenue growth YoY.",
                )
        else:
            divergence_flag = ForensicFlag(
                code="RECEIVABLES_DIVERGENCE",
                label="Receivables Divergence",
                severity="na",
                value_display="n/a",
                explanation=(
                    "Two comparable annual periods of receivables and revenue "
                    "are unavailable."
                ),
            )
    else:
        divergence_flag = ForensicFlag(
            code="RECEIVABLES_DIVERGENCE",
            label="Receivables Divergence",
            severity="na",
            value_display="n/a",
            explanation="At least two annual periods are required for a YoY comparison.",
        )
    flags.append(divergence_flag)

    # 3. Leverage / solvency (sector-aware; skipped for Banking/Financial)
    debt_to_equity = _ratio_value(ratios, "debt_to_equity")
    interest_coverage = _ratio_value(ratios, "interest_coverage")
    leverage_display = (
        f"D/E {_fmt_x(debt_to_equity)} · Coverage {_fmt_x(interest_coverage)}"
    )
    if is_banking_or_financial(sector):
        flags.append(
            ForensicFlag(
                code="LEVERAGE_SOLVENCY",
                label="Leverage & Solvency",
                severity="na",
                value_display="Banking/Financial",
                explanation=(
                    "Debt-to-equity and interest coverage are not meaningful quality "
                    "flags for Banking and Financial sector lenders."
                ),
            )
        )
    elif debt_to_equity is None and interest_coverage is None:
        flags.append(
            ForensicFlag(
                code="LEVERAGE_SOLVENCY",
                label="Leverage & Solvency",
                severity="na",
                value_display="n/a",
                explanation="Debt and interest expense data are unavailable.",
            )
        )
    elif (debt_to_equity is not None and debt_to_equity > 1.5) or (
        interest_coverage is not None and interest_coverage < 2.5
    ):
        flags.append(
            ForensicFlag(
                code="LEVERAGE_SOLVENCY",
                label="Leverage & Solvency",
                severity="red_flag",
                value_display=leverage_display,
                explanation="High leverage (D/E > 1.5x) or thin interest coverage (< 2.5x).",
            )
        )
    elif (debt_to_equity is not None and debt_to_equity > 1.0) or (
        interest_coverage is not None and interest_coverage < 4.0
    ):
        flags.append(
            ForensicFlag(
                code="LEVERAGE_SOLVENCY",
                label="Leverage & Solvency",
                severity="watch",
                value_display=leverage_display,
                explanation="Moderate leverage (D/E > 1.0x) or coverage below 4.0x.",
            )
        )
    else:
        flags.append(
            ForensicFlag(
                code="LEVERAGE_SOLVENCY",
                label="Leverage & Solvency",
                severity="pass",
                value_display=leverage_display,
                explanation="Leverage and interest coverage sit within conservative bounds.",
            )
        )

    # 4. Capital efficiency: ROCE
    roce = _ratio_value(ratios, "roce_pct")
    if roce is None:
        flags.append(
            ForensicFlag(
                code="CAPITAL_EFFICIENCY",
                label="Capital Efficiency (ROCE)",
                severity="na",
                value_display="n/a",
                explanation="EBIT, total assets, or current liabilities are unavailable.",
            )
        )
    elif roce >= 15.0:
        flags.append(
            ForensicFlag(
                code="CAPITAL_EFFICIENCY",
                label="Capital Efficiency (ROCE)",
                severity="pass",
                value_display=_fmt_pct(roce),
                explanation="ROCE of 15% or higher indicates efficient capital deployment.",
            )
        )
    elif roce >= 10.0:
        flags.append(
            ForensicFlag(
                code="CAPITAL_EFFICIENCY",
                label="Capital Efficiency (ROCE)",
                severity="watch",
                value_display=_fmt_pct(roce),
                explanation="ROCE between 10% and 15% is adequate but not high.",
            )
        )
    else:
        flags.append(
            ForensicFlag(
                code="CAPITAL_EFFICIENCY",
                label="Capital Efficiency (ROCE)",
                severity="red_flag",
                value_display=_fmt_pct(roce),
                explanation="ROCE below 10% suggests weak returns on capital employed.",
            )
        )

    # 5. Insider / ownership activity (informational)
    insider_count = max(0, int(recent_insider_count or 0))
    if insider_count > 0:
        flags.append(
            ForensicFlag(
                code="INSIDER_ACTIVITY",
                label="Insider & Ownership Filings",
                severity="watch",
                value_display=f"{insider_count} recent filing{'s' if insider_count != 1 else ''}",
                explanation=(
                    f"{insider_count} recent Form 4 / corporate ownership catalyst"
                    f"{'s' if insider_count != 1 else ''} recorded in the catalyst wire."
                ),
            )
        )
    else:
        flags.append(
            ForensicFlag(
                code="INSIDER_ACTIVITY",
                label="Insider & Ownership Filings",
                severity="pass",
                value_display="No recent filings",
                explanation=(
                    "No recent Form 4 or corporate ownership catalysts in the catalyst wire."
                ),
            )
        )
    return flags


# ---------------------------------------------------------------------------
# Historical valuation bands
# ---------------------------------------------------------------------------


def _bar_date(bar: dict[str, Any]) -> str | None:
    raw_date = bar.get("date")
    if isinstance(raw_date, str) and len(raw_date) >= 10:
        return raw_date[:10]
    raw_ts = bar.get("timestamp", bar.get("time"))
    if isinstance(raw_ts, datetime):
        if raw_ts.tzinfo:
            return raw_ts.astimezone(UTC).date().isoformat()
        return raw_ts.date().isoformat()
    if isinstance(raw_ts, str) and len(raw_ts) >= 10:
        return raw_ts[:10]
    if isinstance(raw_ts, (int, float)):
        seconds = float(raw_ts)
        if seconds > 1e12:  # milliseconds
            seconds /= 1000.0
        try:
            return datetime.fromtimestamp(seconds, tz=UTC).date().isoformat()
        except (OverflowError, OSError, ValueError):
            return None
    return None


def _bar_close(bar: dict[str, Any]) -> float | None:
    raw = bar.get("close")
    if raw is None:
        return None
    try:
        value = float(raw)
    except (TypeError, ValueError):
        return None
    if value != value:
        return None
    return value


def _ttm_value(
    periods: list[FinancialPeriod], field: str, as_of: str | None
) -> float | None:
    values = [
        float(getattr(item, field))
        for item in periods
        if (as_of is None or item.period_end <= as_of)
        and getattr(item, field) is not None
    ]
    if len(values) >= 4:
        return sum(values[-4:])
    return None


def _latest_annual_value(
    annual: list[FinancialPeriod], field: str, as_of: str | None
) -> float | None:
    for item in reversed(annual):
        if as_of is not None and item.period_end > as_of:
            continue
        value = getattr(item, field)
        if value is not None:
            return float(value)
    return None


def _eps_as_of(
    annual: list[FinancialPeriod],
    quarterly: list[FinancialPeriod],
    as_of: str | None,
) -> float | None:
    ttm_eps = _ttm_value(quarterly, "eps", as_of)
    if ttm_eps is not None:
        return ttm_eps
    return _latest_annual_value(annual, "eps", as_of)


def _ebitda_as_of(
    annual: list[FinancialPeriod],
    quarterly: list[FinancialPeriod],
    as_of: str | None,
) -> float | None:
    ttm_ebitda = _ttm_value(quarterly, "ebitda", as_of)
    if ttm_ebitda is not None:
        return ttm_ebitda
    return _latest_annual_value(annual, "ebitda", as_of)


def _distribution(
    values: list[float], current: float | None
) -> tuple[
    float | None, float | None, float | None, float | None, float | None, float | None, str
]:
    if len(values) < 2 or current is None:
        return (None, None, None, None, None, None, "na")
    minimum = min(values)
    maximum = max(values)
    median = statistics.median(values)
    mean = statistics.fmean(values)
    stdev = statistics.pstdev(values)
    minus_1sd = mean - stdev
    plus_1sd = mean + stdev
    percentile = round(
        100.0 * sum(1 for value in values if value <= current) / len(values), 1
    )
    if current < minus_1sd:
        zone = "undervalued"
    elif current > plus_1sd:
        zone = "stretched"
    else:
        zone = "fair"
    return (
        round(minimum, 4),
        round(median, 4),
        round(maximum, 4),
        round(minus_1sd, 4),
        round(plus_1sd, 4),
        percentile,
        zone,
    )


def compute_valuation_bands(
    daily_bars: list[dict[str, Any]],
    annual: list[FinancialPeriod],
    quarterly: list[FinancialPeriod],
    latest_price: float | None,
    shares: float | None,
    net_debt: float | None,
) -> list[ValuationBand]:
    """Compute historical P/E and EV/EBITDA bands over the available price history."""
    ordered_annual = _ordered(annual)
    ordered_quarterly = _ordered(quarterly)

    bars: list[tuple[str, float]] = []
    for bar in daily_bars:
        if not isinstance(bar, dict):
            continue
        day = _bar_date(bar)
        close = _bar_close(bar)
        if day is not None and close is not None and close > 0:
            bars.append((day, close))
    bars.sort(key=lambda pair: pair[0])

    debt_component = float(net_debt) if net_debt is not None else 0.0
    share_count = float(shares) if shares is not None and shares > 0 else None

    pe_history: list[float] = []
    ev_history: list[float] = []
    for day, close in bars:
        eps = _eps_as_of(ordered_annual, ordered_quarterly, day)
        if eps is not None and eps > 0:
            pe_history.append(close / eps)
        ebitda = _ebitda_as_of(ordered_annual, ordered_quarterly, day)
        if share_count is not None and ebitda is not None and ebitda > 0:
            ev_history.append((close * share_count + debt_component) / ebitda)

    latest_eps = _eps_as_of(ordered_annual, ordered_quarterly, None)
    latest_ebitda = _ebitda_as_of(ordered_annual, ordered_quarterly, None)
    price = float(latest_price) if latest_price is not None and latest_price > 0 else None

    current_pe: float | None = None
    if price is not None and latest_eps is not None and latest_eps > 0:
        current_pe = price / latest_eps

    current_ev: float | None = None
    if (
        price is not None
        and share_count is not None
        and latest_ebitda is not None
        and latest_ebitda > 0
    ):
        current_ev = (price * share_count + debt_component) / latest_ebitda

    pe_band = _distribution(pe_history, current_pe)
    ev_band = _distribution(ev_history, current_ev)

    def _band(metric: str, current: float | None, stats: tuple[Any, ...]) -> ValuationBand:
        return ValuationBand(
            metric=metric,  # type: ignore[arg-type]
            current=None if current is None else round(current, 4),
            min_val=stats[0],
            median=stats[1],
            max_val=stats[2],
            minus_1sd=stats[3],
            plus_1sd=stats[4],
            percentile_rank=stats[5],
            zone=stats[6],
        )

    return [
        _band("PE", current_pe, pe_band),
        _band("EV_EBITDA", current_ev, ev_band),
    ]


__all__ = [
    "compute_ratios",
    "compute_valuation_bands",
    "evaluate_forensic_flags",
    "is_banking_or_financial",
]
