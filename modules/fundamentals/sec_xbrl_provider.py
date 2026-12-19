"""SEC EDGAR ``companyfacts`` XBRL provider (US equities, authoritative).

Fetches ``https://data.sec.gov/api/xbrl/companyfacts/CIK{cik10}.json`` with the
configured SEC User-Agent and the shared <=8 req/s limiter. US-GAAP concept
fragmentation is handled with ordered fallback maps (for example revenue may be
tagged as ``Revenues``, ``RevenueFromContractWithCustomerExcludingAssessedTax``,
or ``SalesRevenueNet``), and restated filings are deduplicated per period by
keeping the entry with the most recent ``filed`` date.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
from typing import Any

import httpx

from core.config import Settings, get_settings
from core.registry import InstrumentRegistry, get_default_registry
from modules.fundamentals.normalize import FinancialPeriod
from modules.macro.sec_edgar import SEC_TICKER_CIKS, SecRateLimiter

SEC_COMPANYFACTS_URL = "https://data.sec.gov/api/xbrl/companyfacts/CIK{cik10}.json"

# Additional US registry tickers mapped to their 10-digit SEC CIKs so sector
# peer comparisons can use authoritative XBRL facts for every US equity.
SEC_EXTRA_TICKER_CIKS: dict[str, str] = {
    "US:AMD": "0000002488",
    "US:AVGO": "0001730168",
    "US:GOOGL": "0001652044",
}

# Ordered US-GAAP fallback maps. Higher-priority tags are tried first per period.
REVENUE_TAGS = (
    "Revenues",
    "RevenueFromContractWithCustomerExcludingAssessedTax",
    "SalesRevenueNet",
    "RevenueFromContractWithCustomerIncludingAssessedTax",
)
EBIT_TAGS = ("OperatingIncomeLoss",)
EBITDA_TAGS = ("EarningsBeforeInterestTaxesDepreciationAndAmortization",)
DEPRECIATION_TAGS = (
    "DepreciationDepletionAndAmortization",
    "DepreciationAmortizationAndAccretionNet",
    "DepreciationAndAmortization",
)
NET_INCOME_TAGS = ("NetIncomeLoss", "ProfitLoss")
EPS_TAGS = ("EarningsPerShareDiluted", "EarningsPerShareBasic")
OCF_TAGS = (
    "NetCashProvidedByUsedInOperatingActivities",
    "NetCashProvidedByUsedInOperatingActivitiesContinuingOperations",
)
CAPEX_TAGS = ("PaymentsToAcquirePropertyPlantAndEquipment", "PaymentsToAcquireProductiveAssets")
ASSETS_TAGS = ("Assets",)
CURRENT_LIABILITIES_TAGS = ("LiabilitiesCurrent",)
CASH_TAGS = (
    "CashAndCashEquivalentsAtCarryingValue",
    "CashCashEquivalentsRestrictedCashAndRestrictedCashEquivalents",
)
EQUITY_TAGS = (
    "StockholdersEquity",
    "StockholdersEquityIncludingPortionAttributableToNoncontrollingInterest",
)
RECEIVABLES_TAGS = (
    "AccountsReceivableNetCurrent",
    "ReceivablesNetCurrent",
    "AccountsNotesAndLoansReceivableNetCurrent",
)
INTEREST_EXPENSE_TAGS = (
    "InterestExpense",
    "InterestExpenseDebt",
    "InterestExpenseNonoperating",
)
LONG_TERM_DEBT_TAGS = ("LongTermDebtNoncurrent", "LongTermDebt")
CURRENT_DEBT_TAGS = ("DebtCurrent", "LongTermDebtCurrent")
SHARES_TAGS = (
    "CommonStockSharesOutstanding",
    "EntityCommonStockSharesOutstanding",
)

ANNUAL_DURATION_DAYS = (300, 400)
QUARTERLY_DURATION_DAYS = (75, 105)


@dataclass(frozen=True)
class SecXbrlResult:
    """XBRL statement result for one US equity."""

    canonical_id: str
    cik10: str | None = None
    annual: list[FinancialPeriod] = field(default_factory=list)
    quarterly: list[FinancialPeriod] = field(default_factory=list)
    currency: str = "USD"
    ok: bool = False
    warnings: list[str] = field(default_factory=list)


def companyfacts_url(cik10: str) -> str:
    """Build the official SEC XBRL companyfacts URL for a 10-digit CIK."""
    return SEC_COMPANYFACTS_URL.format(cik10=cik10)


def _days_between(start: str | None, end: str | None) -> int | None:
    if not start or not end:
        return None
    try:
        start_day = date.fromisoformat(start[:10])
        end_day = date.fromisoformat(end[:10])
    except ValueError:
        return None
    return (end_day - start_day).days


def _unit_entries(
    facts: dict[str, Any],
    namespace: str,
    tag: str,
    preferred_units: tuple[str, ...],
) -> list[dict[str, Any]]:
    block = facts.get(namespace)
    if not isinstance(block, dict):
        return []
    concept = block.get(tag)
    if not isinstance(concept, dict):
        return []
    units = concept.get("units")
    if not isinstance(units, dict):
        return []
    entries: list[dict[str, Any]] = []
    chosen = [unit for unit in preferred_units if isinstance(units.get(unit), list)]
    if not chosen:
        chosen = [unit for unit in sorted(units) if isinstance(units.get(unit), list)]
    for unit in chosen:
        for raw in units.get(unit, []):
            if isinstance(raw, dict):
                item = dict(raw)
                item.setdefault("_unit", unit)
                entries.append(item)
    return entries


def _select_period_values(
    entries: list[dict[str, Any]],
    *,
    is_flow: bool,
    form_prefix: str,
    duration_bounds: tuple[int, int],
) -> dict[str, float]:
    """Extract ``{period_end: value}`` keeping the latest-filed entry per period."""
    chosen: dict[str, tuple[tuple[str, str], float]] = {}
    min_days, max_days = duration_bounds
    for entry in entries:
        form = str(entry.get("form") or "").strip().upper()
        if not form.startswith(form_prefix):
            continue
        end = str(entry.get("end") or "").strip()
        if len(end) < 10:
            continue
        end = end[:10]
        if is_flow:
            days = _days_between(
                str(entry.get("start")) if entry.get("start") else None, end
            )
            if days is None or not (min_days <= days <= max_days):
                continue
        value = entry.get("val")
        if not isinstance(value, (int, float)) or isinstance(value, bool):
            continue
        filed = str(entry.get("filed") or "")
        accn = str(entry.get("accn") or "")
        previous = chosen.get(end)
        if previous is None or (filed, accn) >= previous[0]:
            chosen[end] = ((filed, accn), float(value))
    return {end: value for end, (_, value) in chosen.items()}


def _fallback_values(
    facts: dict[str, Any],
    *,
    namespace: str,
    tags: tuple[str, ...],
    preferred_units: tuple[str, ...],
    is_flow: bool,
    form_prefix: str,
    duration_bounds: tuple[int, int],
) -> dict[str, float]:
    """Merge facts across an ordered tag list with per-period priority."""
    merged: dict[str, float] = {}
    for tag in tags:
        if tag == "EntityCommonStockSharesOutstanding":
            tag_namespace = "dei"
        else:
            tag_namespace = namespace
        entries = _unit_entries(facts, tag_namespace, tag, preferred_units)
        if not entries:
            continue
        values = _select_period_values(
            entries,
            is_flow=is_flow,
            form_prefix=form_prefix,
            duration_bounds=duration_bounds,
        )
        for end, value in values.items():
            merged.setdefault(end, value)
    return merged


def _sum_optional(*values: float | None) -> float | None:
    present = [value for value in values if value is not None]
    if not present:
        return None
    return sum(present)


def _first_for_period(series: list[dict[str, float]], end: str) -> float | None:
    for values in series:
        if end in values:
            return values[end]
    return None


def _build_periods(
    facts: dict[str, Any],
    *,
    period_type: str,
    currency: str,
    limit: int,
) -> list[FinancialPeriod]:
    is_annual = period_type == "annual"
    form_prefix = "10-K" if is_annual else "10-Q"
    bounds = ANNUAL_DURATION_DAYS if is_annual else QUARTERLY_DURATION_DAYS
    flow = {"is_flow": True, "form_prefix": form_prefix, "duration_bounds": bounds}
    instant = {
        "is_flow": False,
        "form_prefix": form_prefix,
        "duration_bounds": bounds,
    }

    def flow_values(tags: tuple[str, ...], units: tuple[str, ...] = ("USD",)) -> dict[str, float]:
        return _fallback_values(
            facts, namespace="us-gaap", tags=tags, preferred_units=units, **flow
        )

    def instant_values(
        tags: tuple[str, ...], units: tuple[str, ...] = ("USD",)
    ) -> dict[str, float]:
        return _fallback_values(
            facts, namespace="us-gaap", tags=tags, preferred_units=units, **instant
        )

    revenue = flow_values(REVENUE_TAGS)
    ebit = flow_values(EBIT_TAGS)
    reported_ebitda = flow_values(EBITDA_TAGS)
    depreciation = flow_values(DEPRECIATION_TAGS)
    net_income = flow_values(NET_INCOME_TAGS)
    eps = flow_values(EPS_TAGS, ("USD/shares",))
    operating_cash_flow = flow_values(OCF_TAGS)
    capex = flow_values(CAPEX_TAGS)
    interest_expense = flow_values(INTEREST_EXPENSE_TAGS)

    total_assets = instant_values(ASSETS_TAGS)
    current_liabilities = instant_values(CURRENT_LIABILITIES_TAGS)
    cash = instant_values(CASH_TAGS)
    equity = instant_values(EQUITY_TAGS)
    receivables = instant_values(RECEIVABLES_TAGS)
    shares = instant_values(SHARES_TAGS, ("shares",))

    long_term_debt = instant_values(LONG_TERM_DEBT_TAGS)
    current_debt = instant_values(CURRENT_DEBT_TAGS)

    all_ends: set[str] = set()
    for series in (
        revenue,
        ebit,
        reported_ebitda,
        net_income,
        eps,
        operating_cash_flow,
        capex,
        interest_expense,
        total_assets,
        current_liabilities,
        cash,
        equity,
        receivables,
        shares,
        long_term_debt,
        current_debt,
    ):
        all_ends.update(series)

    periods: list[FinancialPeriod] = []
    for end in sorted(all_ends):
        period_ebit = ebit.get(end)
        period_ebitda = reported_ebitda.get(end)
        if period_ebitda is None and period_ebit is not None and depreciation.get(end) is not None:
            period_ebitda = period_ebit + depreciation[end]
        period_ocf = operating_cash_flow.get(end)
        period_capex = capex.get(end)
        period_fcf: float | None = None
        if period_ocf is not None and period_capex is not None:
            period_fcf = period_ocf - abs(period_capex)
        period_debt = _sum_optional(long_term_debt.get(end), current_debt.get(end))

        period = FinancialPeriod(
            period_end=end,
            period_type="annual" if is_annual else "quarterly",
            currency=currency,
            revenue=revenue.get(end),
            ebit=period_ebit,
            ebitda=period_ebitda,
            net_income=net_income.get(end),
            eps=eps.get(end),
            operating_cash_flow=period_ocf,
            capex=period_capex,
            free_cash_flow=period_fcf,
            total_assets=total_assets.get(end),
            current_liabilities=current_liabilities.get(end),
            total_debt=period_debt,
            cash_and_equivalents=cash.get(end),
            shareholders_equity=equity.get(end),
            accounts_receivable=receivables.get(end),
            interest_expense=interest_expense.get(end),
            shares_outstanding=shares.get(end),
        )
        if is_annual:
            # Drop stub annual periods that only contain a top-line revenue tag
            # (often an older concept transition) with no earnings/balance-sheet
            # data.
            substantive = (
                period.ebit,
                period.ebitda,
                period.net_income,
                period.eps,
                period.operating_cash_flow,
                period.total_assets,
                period.shareholders_equity,
            )
        else:
            # Drop 10-Q cover-page/balance-only dates (share count snapshots or
            # stub balance rows) that carry no income or cash-flow activity.
            substantive = (
                period.revenue,
                period.ebit,
                period.ebitda,
                period.net_income,
                period.eps,
                period.operating_cash_flow,
                period.free_cash_flow,
            )
        if not any(value is not None for value in substantive):
            continue
        periods.append(period)
    if limit > 0:
        periods = periods[-limit:]
    return periods


def parse_companyfacts(
    payload: Any,
    *,
    canonical_id: str = "",
    currency: str = "USD",
    annual_limit: int = 5,
    quarterly_limit: int = 8,
) -> tuple[list[FinancialPeriod], list[FinancialPeriod]]:
    """Normalize an SEC ``companyfacts`` JSON payload into annual/quarterly periods."""
    if not isinstance(payload, dict):
        return [], []
    facts = payload.get("facts")
    if not isinstance(facts, dict):
        return [], []
    annual = _build_periods(
        facts, period_type="annual", currency=currency, limit=annual_limit
    )
    quarterly = _build_periods(
        facts, period_type="quarterly", currency=currency, limit=quarterly_limit
    )
    _ = canonical_id
    return annual, quarterly


class SecXbrlProvider:
    """Fetch and normalize SEC EDGAR XBRL company facts for US equities."""

    def __init__(
        self,
        settings: Settings | None = None,
        registry: InstrumentRegistry | None = None,
        *,
        transport: httpx.AsyncBaseTransport | None = None,
        timeout: float = 10.0,
        rate_limiter: SecRateLimiter | None = None,
        ticker_ciks: dict[str, str] | None = None,
    ) -> None:
        self.settings = settings or get_settings()
        self.registry = registry or get_default_registry()
        self.transport = transport
        self.timeout = float(timeout)
        self.rate_limiter = rate_limiter or SecRateLimiter()
        if ticker_ciks is not None:
            self.ticker_ciks = dict(ticker_ciks)
        else:
            self.ticker_ciks = {**SEC_TICKER_CIKS, **SEC_EXTRA_TICKER_CIKS}

    async def fetch(self, canonical_id: str) -> SecXbrlResult:
        """Fetch XBRL facts for one canonical US equity id, isolating failures."""
        cik10 = self.ticker_ciks.get(canonical_id)
        if not cik10:
            return SecXbrlResult(
                canonical_id=canonical_id,
                ok=False,
                warnings=[
                    f"No SEC CIK mapping for {canonical_id}; skipping XBRL companyfacts."
                ],
            )

        url = companyfacts_url(cik10)
        headers = {
            "User-Agent": self.settings.sec_user_agent,
            "Accept": "application/json",
            "Accept-Encoding": "gzip, deflate",
        }
        try:
            async with httpx.AsyncClient(
                timeout=httpx.Timeout(self.timeout),
                follow_redirects=True,
                headers=headers,
                transport=self.transport,
            ) as client:
                await self.rate_limiter.acquire()
                response = await client.get(url)
                response.raise_for_status()
                payload = response.json()
        except httpx.TimeoutException:
            return SecXbrlResult(
                canonical_id=canonical_id,
                cik10=cik10,
                ok=False,
                warnings=[f"SEC companyfacts request for {canonical_id} timed out."],
            )
        except httpx.HTTPError as exc:
            return SecXbrlResult(
                canonical_id=canonical_id,
                cik10=cik10,
                ok=False,
                warnings=[
                    f"SEC companyfacts request for {canonical_id} failed: "
                    f"{exc.__class__.__name__}."
                ],
            )
        except ValueError:
            return SecXbrlResult(
                canonical_id=canonical_id,
                cik10=cik10,
                ok=False,
                warnings=[f"SEC companyfacts returned invalid JSON for {canonical_id}."],
            )

        annual, quarterly = parse_companyfacts(payload, canonical_id=canonical_id)
        ok = bool(annual or quarterly)
        warnings: list[str] = []
        if not ok:
            warnings.append(
                f"SEC companyfacts for {canonical_id} contained no 10-K/10-Q periods."
            )
        return SecXbrlResult(
            canonical_id=canonical_id,
            cik10=cik10,
            annual=annual,
            quarterly=quarterly,
            ok=ok,
            warnings=warnings,
        )


__all__ = [
    "ANNUAL_DURATION_DAYS",
    "QUARTERLY_DURATION_DAYS",
    "SEC_COMPANYFACTS_URL",
    "SEC_EXTRA_TICKER_CIKS",
    "SecXbrlProvider",
    "SecXbrlResult",
    "companyfacts_url",
    "parse_companyfacts",
]
