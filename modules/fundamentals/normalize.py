"""Normalized fundamental statement, ratio, forensic, and valuation models.

Contracts shared by the SEC XBRL provider, the Yahoo Finance provider,
the pure forensic engine, and the ``/api/fundamentals`` REST routes. Every
numeric field is ``float | None``: missing data is ALWAYS represented as
``None`` and is never coerced to ``0.0``.
"""

from __future__ import annotations

from datetime import date, datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

PeriodType = Literal["annual", "quarterly"]
ForensicSeverity = Literal["pass", "watch", "red_flag", "na"]
ValuationMetric = Literal["PE", "EV_EBITDA"]
ValuationZone = Literal["undervalued", "fair", "stretched", "na"]


def _coerce_period_end(value: Any) -> str:
    if isinstance(value, datetime):
        return value.date().isoformat()
    if isinstance(value, date):
        return value.isoformat()
    text = str(value).strip()
    if not text:
        raise ValueError("period_end must be a non-empty YYYY-MM-DD date")
    return date.fromisoformat(text[:10]).isoformat()


class FinancialPeriod(BaseModel):
    """One normalized annual or quarterly statement period (values in currency)."""

    model_config = ConfigDict(extra="forbid")

    period_end: str
    period_type: PeriodType
    currency: str = "USD"
    revenue: float | None = None
    ebit: float | None = None
    ebitda: float | None = None
    net_income: float | None = None
    eps: float | None = None
    operating_cash_flow: float | None = None
    capex: float | None = None
    free_cash_flow: float | None = None
    total_assets: float | None = None
    current_liabilities: float | None = None
    total_debt: float | None = None
    cash_and_equivalents: float | None = None
    shareholders_equity: float | None = None
    accounts_receivable: float | None = None
    interest_expense: float | None = None
    shares_outstanding: float | None = None

    @field_validator("period_end")
    @classmethod
    def _validate_period_end(cls, value: Any) -> str:
        return _coerce_period_end(value)


class KeyRatios(BaseModel):
    """Derived quality/profitability ratios (percentages except D/E and coverage)."""

    model_config = ConfigDict(extra="forbid")

    roe_pct: float | None = None
    roce_pct: float | None = None
    debt_to_equity: float | None = None
    interest_coverage: float | None = None
    fcf_conversion_pct: float | None = None
    cfo_to_pat_pct: float | None = None
    revenue_cagr_3y_pct: float | None = None
    pat_cagr_3y_pct: float | None = None


class ForensicFlag(BaseModel):
    """One deterministic forensic-accounting quality check."""

    model_config = ConfigDict(extra="forbid")

    code: str = Field(min_length=1)
    label: str = Field(min_length=1)
    severity: ForensicSeverity
    value_display: str = ""
    explanation: str = ""


class ValuationBand(BaseModel):
    """Historical valuation distribution for the latest P/E or EV/EBITDA."""

    model_config = ConfigDict(extra="forbid")

    metric: ValuationMetric
    current: float | None = None
    min_val: float | None = None
    median: float | None = None
    max_val: float | None = None
    minus_1sd: float | None = None
    plus_1sd: float | None = None
    percentile_rank: float | None = None
    zone: ValuationZone = "na"


class OwnershipSummary(BaseModel):
    """Insider/promoter and institutional ownership summary with provenance note."""

    model_config = ConfigDict(extra="forbid")

    promoter_or_insider_pct: float | None = None
    institutional_pct: float | None = None
    recent_insider_filings_count: int = 0
    note: str = ""


class FundamentalsPayload(BaseModel):
    """Full fundamentals + forensic quality payload returned by the REST API."""

    model_config = ConfigDict(extra="forbid")

    canonical_id: str = Field(min_length=1)
    sector: str | None = None
    currency: str | None = None
    supported: bool = True
    note: str | None = None
    annual_periods: list[FinancialPeriod] = Field(default_factory=list)
    quarterly_periods: list[FinancialPeriod] = Field(default_factory=list)
    key_ratios: KeyRatios = Field(default_factory=KeyRatios)
    forensic_flags: list[ForensicFlag] = Field(default_factory=list)
    valuation_bands: list[ValuationBand] = Field(default_factory=list)
    ownership_summary: OwnershipSummary = Field(default_factory=OwnershipSummary)


class PeerRow(BaseModel):
    """One row of the same-sector peer comparison table."""

    model_config = ConfigDict(extra="forbid")

    canonical_id: str
    symbol: str
    name: str
    sector: str | None = None
    currency: str | None = None
    is_active: bool = False
    supported: bool = True
    as_of: str | None = None
    cached: bool = False
    roe_pct: float | None = None
    roce_pct: float | None = None
    debt_to_equity: float | None = None
    cfo_to_pat_pct: float | None = None
    revenue_cagr_3y_pct: float | None = None
    pat_cagr_3y_pct: float | None = None
    pe: float | None = None
    ev_ebitda: float | None = None
    pe_zone: ValuationZone = "na"
    ev_ebitda_zone: ValuationZone = "na"


def band_for(
    bands: list[ValuationBand], metric: ValuationMetric
) -> ValuationBand | None:
    """Return the band matching ``metric`` from a list, if present."""
    for band in bands:
        if band.metric == metric:
            return band
    return None


__all__ = [
    "FinancialPeriod",
    "ForensicFlag",
    "ForensicSeverity",
    "FundamentalsPayload",
    "KeyRatios",
    "OwnershipSummary",
    "PeerRow",
    "PeriodType",
    "ValuationBand",
    "ValuationMetric",
    "ValuationZone",
    "band_for",
]
