"""Yahoo Finance (yfinance 1.8+) statement + ownership provider.

Calls ``yf.Ticker(sym)`` properties inside ``asyncio.to_thread`` with NO custom
``requests.Session``. Statement row labels vary between filings, so each line
item is resolved through a flexible label fallback list and every missing/NaN
cell is stored as ``None`` (never ``0.0``).
"""

from __future__ import annotations

import asyncio
import math
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

import pandas as pd
import yfinance as yf

from core.registry import InstrumentRegistry, get_default_registry
from modules.fundamentals.normalize import FinancialPeriod

REVENUE_LABELS = ("Total Revenue", "Operating Revenue", "Revenue")
EBIT_LABELS = ("Operating Income", "EBIT", "Operating Income Or Loss")
EBITDA_LABELS = ("EBITDA", "Normalized EBITDA")
NET_INCOME_LABELS = (
    "Net Income",
    "Net Income Common Stockholders",
    "Net Income From Continuing Operation Net Minority Interest",
    "Net Income Including Noncontrolling Interests",
)
EPS_LABELS = ("Diluted EPS", "Basic EPS")
INTEREST_EXPENSE_LABELS = (
    "Interest Expense",
    "Interest Expense Non Operating",
    "Interest Expense Debt",
)
ASSETS_LABELS = ("Total Assets",)
CURRENT_LIABILITIES_LABELS = ("Current Liabilities", "Total Current Liabilities")
TOTAL_DEBT_LABELS = ("Total Debt",)
CASH_LABELS = (
    "Cash And Cash Equivalents",
    "Cash Cash Equivalents And Short Term Investments",
    "Cash And Short Term Investments",
)
EQUITY_LABELS = (
    "Stockholders Equity",
    "Common Stock Equity",
    "Total Equity Gross Minority Interest",
)
RECEIVABLES_LABELS = (
    "Accounts Receivable",
    "Receivables",
    "Gross Accounts Receivable",
)
SHARES_LABELS = ("Ordinary Shares Number", "Share Issued")
OCF_LABELS = (
    "Operating Cash Flow",
    "Cash Flow From Continuing Operating Activities",
    "Total Cash From Operating Activities",
)
CAPEX_LABELS = (
    "Capital Expenditure",
    "Capital Expenditures",
    "Purchase Of Property Plant And Equipment",
)
FCF_LABELS = ("Free Cash Flow",)


@dataclass(frozen=True)
class YFinanceFundamentalsResult:
    """Normalized Yahoo Finance statements + metadata for one equity."""

    canonical_id: str
    symbol: str = ""
    annual: list[FinancialPeriod] = field(default_factory=list)
    quarterly: list[FinancialPeriod] = field(default_factory=list)
    currency: str | None = None
    sector: str | None = None
    info: dict[str, Any] = field(default_factory=dict)
    latest_price: float | None = None
    shares_outstanding: float | None = None
    promoter_or_insider_pct: float | None = None
    institutional_pct: float | None = None
    price_history: list[dict[str, Any]] = field(default_factory=list)
    ok: bool = False
    warnings: list[str] = field(default_factory=list)


def _to_float(value: Any) -> float | None:
    if value is None or isinstance(value, bool):
        return None
    try:
        result = float(value)
    except (TypeError, ValueError):
        return None
    if math.isnan(result) or math.isinf(result):
        return None
    return result


def _column_date(column: Any) -> str | None:
    if hasattr(column, "date") and callable(column.date):
        try:
            return column.date().isoformat()
        except (AttributeError, TypeError, ValueError):
            pass
    text = str(column).strip()
    if len(text) >= 10:
        candidate = text[:10]
        if len(candidate) == 10 and candidate[4] == "-" and candidate[7] == "-":
            return candidate
    return None


def _price_history_from_frame(frame: Any) -> list[dict[str, Any]]:
    """Normalize a yfinance history frame into sorted ``{date, close}`` rows."""
    if not isinstance(frame, pd.DataFrame) or frame.empty:
        return []
    close_column: Any = None
    if "Close" in frame.columns:
        close_column = frame["Close"]
    else:
        for column in frame.columns:
            if str(column).casefold() == "close":
                close_column = frame[column]
                break
    if close_column is None:
        return []
    rows: list[tuple[str, float]] = []
    for index, raw in close_column.items():
        close = _to_float(raw)
        if close is None or close <= 0:
            continue
        day: str | None = None
        if hasattr(index, "date") and callable(index.date):
            try:
                day = index.date().isoformat()
            except (AttributeError, TypeError, ValueError):
                day = None
        if day is None:
            text = str(index).strip()
            if len(text) >= 10:
                day = text[:10]
        if day is not None:
            rows.append((day, close))
    rows.sort(key=lambda item: item[0])
    return [{"date": day, "close": close} for day, close in rows]


def _normalize_frame(frame: Any) -> tuple[dict[str, Any], dict[str, Any]]:
    """Return ``({casefolded row name: Series}, {iso period_end: column})``."""
    if not isinstance(frame, pd.DataFrame) or frame.empty:
        return {}, {}
    rows: dict[str, Any] = {}
    for label in frame.index:
        key = str(label).strip().casefold()
        if key and key not in rows:
            rows[key] = frame.loc[label]
    columns: dict[str, Any] = {}
    for column in frame.columns:
        iso = _column_date(column)
        if iso is not None and iso not in columns:
            columns[iso] = column
    return rows, columns


def _cell(
    rows: dict[str, Any],
    columns: dict[str, Any],
    period_end: str,
    candidates: tuple[str, ...],
) -> float | None:
    column = columns.get(period_end)
    if column is None:
        return None
    for candidate in candidates:
        series = rows.get(candidate.strip().casefold())
        if series is None:
            continue
        try:
            raw = series.get(column)
        except (KeyError, TypeError):
            continue
        value = _to_float(raw)
        if value is not None:
            return value
    return None


def _periods_from_frames(
    income_frame: Any,
    balance_frame: Any,
    cash_frame: Any,
    *,
    period_type: str,
    currency: str,
    limit: int,
) -> list[FinancialPeriod]:
    income_rows, income_cols = _normalize_frame(income_frame)
    balance_rows, balance_cols = _normalize_frame(balance_frame)
    cash_rows, cash_cols = _normalize_frame(cash_frame)

    ends: set[str] = set(income_cols) | set(balance_cols) | set(cash_cols)
    periods: list[FinancialPeriod] = []
    for end in sorted(ends):
        revenue = _cell(income_rows, income_cols, end, REVENUE_LABELS)
        ebit = _cell(income_rows, income_cols, end, EBIT_LABELS)
        ebitda = _cell(income_rows, income_cols, end, EBITDA_LABELS)
        net_income = _cell(income_rows, income_cols, end, NET_INCOME_LABELS)
        eps = _cell(income_rows, income_cols, end, EPS_LABELS)
        interest_expense = _cell(income_rows, income_cols, end, INTEREST_EXPENSE_LABELS)

        ocf = _cell(cash_rows, cash_cols, end, OCF_LABELS)
        raw_capex = _cell(cash_rows, cash_cols, end, CAPEX_LABELS)
        capex = abs(raw_capex) if raw_capex is not None else None
        fcf = _cell(cash_rows, cash_cols, end, FCF_LABELS)
        if fcf is None and ocf is not None and capex is not None:
            fcf = ocf - capex

        shares_outstanding = _cell(balance_rows, balance_cols, end, SHARES_LABELS)
        # Some markets (e.g. NSE) omit the EPS row from Yahoo statements; derive
        # it from net income and share count instead of leaving the table blank.
        if eps is None and net_income is not None and shares_outstanding is not None:
            if shares_outstanding > 0:
                eps = round(net_income / shares_outstanding, 4)

        # Skip balance-sheet-only columns that carry no income/cash statement
        # data (Yahoo sometimes exposes an extra stale period column).
        if all(
            value is None
            for value in (revenue, ebit, ebitda, net_income, ocf, fcf)
        ):
            continue

        period = FinancialPeriod(
            period_end=end,
            period_type=period_type,  # type: ignore[arg-type]
            currency=currency,
            revenue=revenue,
            ebit=ebit,
            ebitda=ebitda,
            net_income=net_income,
            eps=eps,
            operating_cash_flow=ocf,
            capex=capex,
            free_cash_flow=fcf,
            total_assets=_cell(balance_rows, balance_cols, end, ASSETS_LABELS),
            current_liabilities=_cell(
                balance_rows, balance_cols, end, CURRENT_LIABILITIES_LABELS
            ),
            total_debt=_cell(balance_rows, balance_cols, end, TOTAL_DEBT_LABELS),
            cash_and_equivalents=_cell(balance_rows, balance_cols, end, CASH_LABELS),
            shareholders_equity=_cell(balance_rows, balance_cols, end, EQUITY_LABELS),
            accounts_receivable=_cell(
                balance_rows, balance_cols, end, RECEIVABLES_LABELS
            ),
            interest_expense=interest_expense,
            shares_outstanding=shares_outstanding,
        )
        periods.append(period)
    if limit > 0:
        periods = periods[-limit:]
    return periods


def _percent_from_fraction(value: Any) -> float | None:
    raw = _to_float(value)
    if raw is None:
        return None
    # Yahoo info reports heldPercent* as a fraction (0.25 == 25%).
    pct = raw * 100.0 if abs(raw) <= 1.0 else raw
    return round(pct, 2)


def _safe_dict(value: Any) -> dict[str, Any]:
    return dict(value) if isinstance(value, dict) else {}


class YFinanceFundamentalsProvider:
    """Fetch annual/quarterly statements and ownership metadata via yfinance."""

    def __init__(
        self,
        registry: InstrumentRegistry | None = None,
        *,
        ticker_factory: Callable[[str], Any] | None = None,
    ) -> None:
        self.registry = registry or get_default_registry()
        self._ticker_factory = ticker_factory or yf.Ticker

    def _fetch_sync(self, canonical_id: str, symbol: str) -> YFinanceFundamentalsResult:
        ticker = self._ticker_factory(symbol)

        def capture(getter: Callable[[], Any]) -> Any:
            try:
                return getter()
            except Exception:
                return None

        income_stmt = capture(lambda: ticker.income_stmt)
        quarterly_income = capture(lambda: ticker.quarterly_income_stmt)
        balance_sheet = capture(lambda: ticker.balance_sheet)
        quarterly_balance = capture(lambda: ticker.quarterly_balance_sheet)
        cashflow = capture(lambda: ticker.cashflow)
        quarterly_cashflow = capture(lambda: ticker.quarterly_cashflow)
        info = _safe_dict(capture(lambda: ticker.info))
        price_history = _price_history_from_frame(
            capture(
                lambda: ticker.history(period="5y", interval="1d", auto_adjust=False)
            )
        )

        instrument = self.registry.get(canonical_id)
        currency = (
            str(info.get("financialCurrency") or info.get("currency") or "")
            or (instrument.currency if instrument is not None else None)
            or "USD"
        )

        annual = _periods_from_frames(
            income_stmt,
            balance_sheet,
            cashflow,
            period_type="annual",
            currency=currency,
            limit=5,
        )
        quarterly = _periods_from_frames(
            quarterly_income,
            quarterly_balance,
            quarterly_cashflow,
            period_type="quarterly",
            currency=currency,
            limit=8,
        )

        latest_price = None
        for key in ("currentPrice", "regularMarketPrice", "previousClose"):
            latest_price = _to_float(info.get(key))
            if latest_price is not None:
                break
        shares = _to_float(info.get("sharesOutstanding")) or _to_float(
            info.get("impliedSharesOutstanding")
        )
        if shares is None and annual:
            shares = annual[-1].shares_outstanding

        promoter_pct = _percent_from_fraction(info.get("heldPercentInsiders"))
        institutional_pct = _percent_from_fraction(info.get("heldPercentInstitutions"))
        sector = info.get("sector")
        sector_text = str(sector).strip() if isinstance(sector, str) and sector.strip() else None

        warnings: list[str] = []
        if not annual and not quarterly:
            warnings.append(f"Yahoo Finance returned no statements for {symbol}.")
        return YFinanceFundamentalsResult(
            canonical_id=canonical_id,
            symbol=symbol,
            annual=annual,
            quarterly=quarterly,
            currency=currency,
            sector=sector_text,
            info=info,
            latest_price=latest_price,
            shares_outstanding=shares,
            promoter_or_insider_pct=promoter_pct,
            institutional_pct=institutional_pct,
            price_history=price_history,
            ok=bool(annual or quarterly),
            warnings=warnings,
        )

    async def fetch(self, canonical_id: str) -> YFinanceFundamentalsResult:
        """Fetch statements off the event loop via ``asyncio.to_thread``."""
        symbol = self.registry.provider_symbol(canonical_id, "yfinance")
        if not symbol:
            instrument = self.registry.get(canonical_id)
            symbol = instrument.symbol if instrument is not None else canonical_id.split(":")[-1]
        try:
            return await asyncio.to_thread(self._fetch_sync, canonical_id, symbol)
        except Exception as exc:  # pragma: no cover - defensive isolation
            return YFinanceFundamentalsResult(
                canonical_id=canonical_id,
                symbol=symbol,
                ok=False,
                warnings=[
                    f"Yahoo Finance request for {canonical_id} failed: "
                    f"{exc.__class__.__name__}."
                ],
            )


__all__ = [
    "YFinanceFundamentalsProvider",
    "YFinanceFundamentalsResult",
]
