"""Offline tests: XBRL normalization, forensic math, bands, cache, routes."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from app import create_app
from core.config import Settings
from core.contracts import OHLCVBar
from core.storage import MarketStore
from modules.fundamentals.forensic_engine import (
    compute_ratios,
    compute_valuation_bands,
    evaluate_forensic_flags,
    is_banking_or_financial,
)
from modules.fundamentals.normalize import FinancialPeriod, KeyRatios
from modules.fundamentals.sec_xbrl_provider import parse_companyfacts
from modules.fundamentals.service import FundamentalsService
from modules.fundamentals.yf_provider import (
    YFinanceFundamentalsProvider,
    YFinanceFundamentalsResult,
)


def _settings(tmp_path: Path, **overrides: Any) -> Settings:
    return Settings(_env_file=None, data_dir=tmp_path, **overrides)


def _period(
    period_end: str,
    *,
    revenue: float | None = None,
    ebit: float | None = None,
    ebitda: float | None = None,
    net_income: float | None = None,
    eps: float | None = None,
    operating_cash_flow: float | None = None,
    capex: float | None = None,
    free_cash_flow: float | None = None,
    total_assets: float | None = None,
    current_liabilities: float | None = None,
    total_debt: float | None = None,
    cash_and_equivalents: float | None = None,
    shareholders_equity: float | None = None,
    accounts_receivable: float | None = None,
    interest_expense: float | None = None,
    shares_outstanding: float | None = None,
    period_type: str = "annual",
) -> FinancialPeriod:
    return FinancialPeriod(
        period_end=period_end,
        period_type=period_type,  # type: ignore[arg-type]
        currency="INR",
        revenue=revenue,
        ebit=ebit,
        ebitda=ebitda,
        net_income=net_income,
        eps=eps,
        operating_cash_flow=operating_cash_flow,
        capex=capex,
        free_cash_flow=free_cash_flow,
        total_assets=total_assets,
        current_liabilities=current_liabilities,
        total_debt=total_debt,
        cash_and_equivalents=cash_and_equivalents,
        shareholders_equity=shareholders_equity,
        accounts_receivable=accounts_receivable,
        interest_expense=interest_expense,
        shares_outstanding=shares_outstanding,
    )


def _annual_series() -> list[FinancialPeriod]:
    return [
        _period(
            "2021-03-31",
            revenue=900.0,
            ebit=120.0,
            ebitda=150.0,
            net_income=80.0,
            eps=8.0,
            operating_cash_flow=40.0,
            capex=20.0,
            total_assets=1800.0,
            current_liabilities=450.0,
            total_debt=500.0,
            cash_and_equivalents=100.0,
            shareholders_equity=950.0,
            accounts_receivable=90.0,
            interest_expense=40.0,
            shares_outstanding=100.0,
        ),
        _period(
            "2022-03-31",
            revenue=1000.0,
            ebit=140.0,
            ebitda=180.0,
            net_income=100.0,
            eps=10.0,
            operating_cash_flow=50.0,
            capex=25.0,
            total_assets=1900.0,
            current_liabilities=480.0,
            total_debt=550.0,
            cash_and_equivalents=120.0,
            shareholders_equity=980.0,
            accounts_receivable=100.0,
            interest_expense=45.0,
            shares_outstanding=100.0,
        ),
        _period(
            "2023-03-31",
            revenue=1100.0,
            ebit=145.0,
            ebitda=190.0,
            net_income=110.0,
            eps=11.0,
            operating_cash_flow=60.0,
            capex=28.0,
            total_assets=1950.0,
            current_liabilities=490.0,
            total_debt=580.0,
            cash_and_equivalents=130.0,
            shareholders_equity=990.0,
            accounts_receivable=130.0,
            interest_expense=48.0,
            shares_outstanding=100.0,
        ),
        _period(
            "2024-03-31",
            revenue=1210.0,
            ebit=150.0,
            ebitda=200.0,
            net_income=120.0,
            eps=12.0,
            operating_cash_flow=70.0,
            capex=30.0,
            total_assets=2000.0,
            current_liabilities=500.0,
            total_debt=600.0,
            cash_and_equivalents=100.0,
            shareholders_equity=1000.0,
            accounts_receivable=200.0,
            interest_expense=50.0,
            shares_outstanding=100.0,
        ),
    ]


# ---------------------------------------------------------------------------
# 1. SEC XBRL normalization (fallback map + restated-filing dedup)
# ---------------------------------------------------------------------------


def _fact(
    *,
    start: str | None,
    end: str,
    val: float,
    filed: str,
    form: str,
    accn: str,
    fp: str = "FY",
) -> dict[str, Any]:
    entry: dict[str, Any] = {
        "end": end,
        "val": val,
        "filed": filed,
        "form": form,
        "accn": accn,
        "fy": int(end[:4]),
        "fp": fp,
    }
    if start is not None:
        entry["start"] = start
    return entry


def _companyfacts_payload() -> dict[str, Any]:
    gaap: dict[str, Any] = {
        # Deliberately ONLY SalesRevenueNet (not Revenues / RevenueFromContract...)
        "SalesRevenueNet": {
            "units": {
                "USD": [
                    _fact(
                        start="2022-01-01",
                        end="2022-12-31",
                        val=1000.0,
                        filed="2023-02-01",
                        form="10-K",
                        accn="0001-23-000001",
                    ),
                    _fact(
                        start="2023-01-01",
                        end="2023-12-31",
                        val=1100.0,
                        filed="2024-02-01",
                        form="10-K",
                        accn="0001-24-000001",
                    ),
                    # Restatement of FY2023 filed with the FY2024 10-K.
                    _fact(
                        start="2023-01-01",
                        end="2023-12-31",
                        val=1150.0,
                        filed="2025-02-01",
                        form="10-K",
                        accn="0001-25-000001",
                    ),
                    _fact(
                        start="2024-01-01",
                        end="2024-12-31",
                        val=1300.0,
                        filed="2025-02-01",
                        form="10-K",
                        accn="0001-25-000001",
                    ),
                    # Q4 2024 10-Q single quarter + YTD 6-month period.
                    _fact(
                        start="2024-10-01",
                        end="2024-12-31",
                        val=350.0,
                        filed="2025-01-20",
                        form="10-Q",
                        accn="0001-25-000002",
                        fp="Q4",
                    ),
                    _fact(
                        start="2024-07-01",
                        end="2024-12-31",
                        val=680.0,
                        filed="2025-01-20",
                        form="10-Q",
                        accn="0001-25-000002",
                        fp="Q4",
                    ),
                ]
            }
        },
        "OperatingIncomeLoss": {
            "units": {
                "USD": [
                    _fact(
                        start="2023-01-01",
                        end="2023-12-31",
                        val=220.0,
                        filed="2025-02-01",
                        form="10-K",
                        accn="0001-25-000001",
                    ),
                    _fact(
                        start="2024-01-01",
                        end="2024-12-31",
                        val=250.0,
                        filed="2025-02-01",
                        form="10-K",
                        accn="0001-25-000001",
                    ),
                ]
            }
        },
        "DepreciationDepletionAndAmortization": {
            "units": {
                "USD": [
                    _fact(
                        start="2024-01-01",
                        end="2024-12-31",
                        val=50.0,
                        filed="2025-02-01",
                        form="10-K",
                        accn="0001-25-000001",
                    ),
                ]
            }
        },
        "NetIncomeLoss": {
            "units": {
                "USD": [
                    _fact(
                        start="2023-01-01",
                        end="2023-12-31",
                        val=180.0,
                        filed="2025-02-01",
                        form="10-K",
                        accn="0001-25-000001",
                    ),
                    _fact(
                        start="2024-01-01",
                        end="2024-12-31",
                        val=210.0,
                        filed="2025-02-01",
                        form="10-K",
                        accn="0001-25-000001",
                    ),
                ]
            }
        },
        "EarningsPerShareDiluted": {
            "units": {
                "USD/shares": [
                    _fact(
                        start="2024-01-01",
                        end="2024-12-31",
                        val=5.25,
                        filed="2025-02-01",
                        form="10-K",
                        accn="0001-25-000001",
                    ),
                ]
            }
        },
        "NetCashProvidedByUsedInOperatingActivities": {
            "units": {
                "USD": [
                    _fact(
                        start="2024-01-01",
                        end="2024-12-31",
                        val=300.0,
                        filed="2025-02-01",
                        form="10-K",
                        accn="0001-25-000001",
                    ),
                ]
            }
        },
        "PaymentsToAcquirePropertyPlantAndEquipment": {
            "units": {
                "USD": [
                    _fact(
                        start="2024-01-01",
                        end="2024-12-31",
                        val=80.0,
                        filed="2025-02-01",
                        form="10-K",
                        accn="0001-25-000001",
                    ),
                ]
            }
        },
        "Assets": {
            "units": {
                "USD": [
                    _fact(
                        start=None,
                        end="2024-12-31",
                        val=5000.0,
                        filed="2025-02-01",
                        form="10-K",
                        accn="0001-25-000001",
                    ),
                ]
            }
        },
        "LiabilitiesCurrent": {
            "units": {
                "USD": [
                    _fact(
                        start=None,
                        end="2024-12-31",
                        val=1200.0,
                        filed="2025-02-01",
                        form="10-K",
                        accn="0001-25-000001",
                    ),
                ]
            }
        },
        "StockholdersEquity": {
            "units": {
                "USD": [
                    _fact(
                        start=None,
                        end="2024-12-31",
                        val=2000.0,
                        filed="2025-02-01",
                        form="10-K",
                        accn="0001-25-000001",
                    ),
                ]
            }
        },
        "AccountsReceivableNetCurrent": {
            "units": {
                "USD": [
                    _fact(
                        start=None,
                        end="2024-12-31",
                        val=420.0,
                        filed="2025-02-01",
                        form="10-K",
                        accn="0001-25-000001",
                    ),
                ]
            }
        },
        "LongTermDebtNoncurrent": {
            "units": {
                "USD": [
                    _fact(
                        start=None,
                        end="2024-12-31",
                        val=700.0,
                        filed="2025-02-01",
                        form="10-K",
                        accn="0001-25-000001",
                    ),
                ]
            }
        },
        "DebtCurrent": {
            "units": {
                "USD": [
                    _fact(
                        start=None,
                        end="2024-12-31",
                        val=300.0,
                        filed="2025-02-01",
                        form="10-K",
                        accn="0001-25-000001",
                    ),
                ]
            }
        },
        "CashAndCashEquivalentsAtCarryingValue": {
            "units": {
                "USD": [
                    _fact(
                        start=None,
                        end="2024-12-31",
                        val=900.0,
                        filed="2025-02-01",
                        form="10-K",
                        accn="0001-25-000001",
                    ),
                ]
            }
        },
        "InterestExpense": {
            "units": {
                "USD": [
                    _fact(
                        start="2024-01-01",
                        end="2024-12-31",
                        val=65.0,
                        filed="2025-02-01",
                        form="10-K",
                        accn="0001-25-000001",
                    ),
                ]
            }
        },
    }
    return {
        "cik": 1,
        "entityName": "Test Corp",
        "facts": {
            "us-gaap": gaap,
            "dei": {
                "EntityCommonStockSharesOutstanding": {
                    "units": {
                        "shares": [
                            _fact(
                                start=None,
                                end="2024-12-31",
                                val=400.0,
                                filed="2025-02-01",
                                form="10-K",
                                accn="0001-25-000001",
                            ),
                        ]
                    }
                }
            },
        },
    }


def test_sec_xbrl_fallback_extraction_and_restatement_dedup() -> None:
    payload = _companyfacts_payload()
    annual, quarterly = parse_companyfacts(payload, canonical_id="US:TEST")

    # Two annual periods survive: FY2023 and FY2024.
    assert [p.period_end for p in annual] == ["2023-12-31", "2024-12-31"]
    fy2023, fy2024 = annual

    # SalesRevenueNet fallback is used; the restated FY2023 value (filed 2025) wins.
    assert fy2023.revenue == 1150.0
    assert fy2024.revenue == 1300.0

    # Derived fields for FY2024.
    assert fy2024.ebit == 250.0
    assert fy2024.ebitda == 300.0  # EBIT 250 + D&A 50
    assert fy2024.net_income == 210.0
    assert fy2024.eps == 5.25
    assert fy2024.operating_cash_flow == 300.0
    assert fy2024.capex == 80.0
    assert fy2024.free_cash_flow == 220.0  # 300 - abs(80)
    assert fy2024.total_assets == 5000.0
    assert fy2024.current_liabilities == 1200.0
    assert fy2024.total_debt == 1000.0  # LT 700 + current 300
    assert fy2024.cash_and_equivalents == 900.0
    assert fy2024.shareholders_equity == 2000.0
    assert fy2024.accounts_receivable == 420.0
    assert fy2024.interest_expense == 65.0
    assert fy2024.shares_outstanding == 400.0
    assert fy2024.period_type == "annual"

    # The 10-Q single quarter is captured, the 6-month YTD duration is ignored.
    assert [p.period_end for p in quarterly] == ["2024-12-31"]
    assert quarterly[0].period_type == "quarterly"
    assert quarterly[0].revenue == 350.0


def test_sec_xbrl_handles_malformed_payloads() -> None:
    assert parse_companyfacts(None) == ([], [])
    assert parse_companyfacts({"facts": "nope"}) == ([], [])


# ---------------------------------------------------------------------------
# 2. Forensic math + sector-aware flags
# ---------------------------------------------------------------------------


def test_compute_ratios_exact_math() -> None:
    annual = _annual_series()
    ratios = compute_ratios(annual, [])

    assert ratios["roe_pct"] == pytest.approx(12.0, abs=1e-4)  # 120 / 1000
    assert ratios["roce_pct"] == pytest.approx(10.0, abs=1e-4)  # 150 / (2000 - 500)
    assert ratios["debt_to_equity"] == pytest.approx(0.6, abs=1e-4)  # 600 / 1000
    assert ratios["interest_coverage"] == pytest.approx(3.0, abs=1e-4)  # 150 / 50
    assert ratios["cfo_to_pat_pct"] == pytest.approx(
        180.0 / 330.0 * 100.0, abs=1e-3
    )  # 3Y FY22-FY24 CFO / PAT
    assert ratios["fcf_conversion_pct"] == pytest.approx(
        40.0 / 120.0 * 100.0, abs=1e-3
    )  # (70 - 30) / 120
    assert ratios["revenue_cagr_3y_pct"] == pytest.approx(
        ((1210.0 / 900.0) ** (1.0 / 3.0) - 1.0) * 100.0, abs=0.15
    )
    assert ratios["pat_cagr_3y_pct"] == pytest.approx(
        ((120.0 / 80.0) ** (1.0 / 3.0) - 1.0) * 100.0, abs=0.15
    )


def test_missing_values_stay_none_not_zero() -> None:
    annual = [_period("2024-03-31", revenue=100.0)]
    ratios = compute_ratios(annual, [])
    assert ratios["roe_pct"] is None
    assert ratios["roce_pct"] is None
    assert ratios["debt_to_equity"] is None
    assert ratios["cfo_to_pat_pct"] is None

    flags = evaluate_forensic_flags(ratios, annual, sector="India IT", recent_insider_count=0)
    by_code = {flag.code: flag for flag in flags}
    assert by_code["LEVERAGE_SOLVENCY"].severity == "na"
    assert by_code["CASH_QUALITY"].severity == "na"
    assert by_code["RECEIVABLES_DIVERGENCE"].severity == "na"
    assert by_code["CAPITAL_EFFICIENCY"].severity == "na"
    assert by_code["INSIDER_ACTIVITY"].severity == "pass"


def test_forensic_flags_red_flags_and_banking_skip() -> None:
    annual = _annual_series()
    ratios = compute_ratios(annual, [])

    flags = evaluate_forensic_flags(
        ratios, annual, sector="India Energy", recent_insider_count=2
    )
    by_code = {flag.code: flag for flag in flags}

    # CFO/PAT ~54.5% (<70%) -> red flag.
    assert by_code["CASH_QUALITY"].severity == "red_flag"
    assert by_code["CASH_QUALITY"].value_display == "54.5%"

    # Receivables +53.8% vs revenue +10.0% -> +43.8pp divergence -> red flag.
    assert by_code["RECEIVABLES_DIVERGENCE"].severity == "red_flag"
    assert "+43.8pp" in by_code["RECEIVABLES_DIVERGENCE"].value_display

    # D/E 0.6x is fine but coverage 3.0x (<4.0x) -> watch.
    assert by_code["LEVERAGE_SOLVENCY"].severity == "watch"

    # ROCE 10.0% sits in the 10-15% watch band.
    assert by_code["CAPITAL_EFFICIENCY"].severity == "watch"

    # Two recent ownership/Form 4 catalysts -> informational watch.
    assert by_code["INSIDER_ACTIVITY"].severity == "watch"
    assert "2" in by_code["INSIDER_ACTIVITY"].value_display

    # Banking/Financial sector skips leverage red flags with a clear explanation.
    assert is_banking_or_financial("India Banking")
    assert is_banking_or_financial("Financial Services")
    banking_flags = evaluate_forensic_flags(
        ratios, annual, sector="India Banking", recent_insider_count=0
    )
    banking_leverage = next(
        flag for flag in banking_flags if flag.code == "LEVERAGE_SOLVENCY"
    )
    assert banking_leverage.severity == "na"
    assert "Banking" in banking_leverage.explanation

    # High-leverage non-bank triggers a red flag.
    stressed = dict(ratios)
    stressed["debt_to_equity"] = 2.2
    stressed["interest_coverage"] = 1.8
    stressed_flags = {
        flag.code: flag
        for flag in evaluate_forensic_flags(
            stressed, annual, sector="India IT", recent_insider_count=0
        )
    }
    assert stressed_flags["LEVERAGE_SOLVENCY"].severity == "red_flag"

    # Strong ROCE and cash conversion pass.
    strong = KeyRatios(
        roe_pct=22.0,
        roce_pct=18.0,
        debt_to_equity=0.2,
        interest_coverage=12.0,
        cfo_to_pat_pct=92.0,
        revenue_cagr_3y_pct=14.0,
    )
    strong_flags = {
        flag.code: flag
        for flag in evaluate_forensic_flags(
            strong, annual, sector="India IT", recent_insider_count=0
        )
    }
    assert strong_flags["CASH_QUALITY"].severity == "pass"
    assert strong_flags["LEVERAGE_SOLVENCY"].severity == "pass"
    assert strong_flags["CAPITAL_EFFICIENCY"].severity == "pass"
    assert strong_flags["INSIDER_ACTIVITY"].severity == "pass"


# ---------------------------------------------------------------------------
# 3. Valuation bands
# ---------------------------------------------------------------------------


def _valuation_fixture() -> tuple[list[dict[str, Any]], list[FinancialPeriod]]:
    annual = [
        _period(
            "2023-12-31",
            ebitda=200.0,
            eps=10.0,
            net_income=100.0,
            shares_outstanding=100.0,
        )
    ]
    closes = (80.0, 100.0, 120.0, 140.0, 160.0)
    bars = [
        {"date": f"2025-01-0{index + 2}", "close": close}
        for index, close in enumerate(closes)
    ]
    return bars, annual


def test_valuation_bands_match_hand_calculations() -> None:
    bars, annual = _valuation_fixture()

    stretched = compute_valuation_bands(
        bars, annual, [], latest_price=160.0, shares=100.0, net_debt=200.0
    )
    pe_band = next(band for band in stretched if band.metric == "PE")
    assert pe_band.current == pytest.approx(16.0)  # 160 / 10
    assert pe_band.min_val == pytest.approx(8.0)
    assert pe_band.median == pytest.approx(12.0)
    assert pe_band.max_val == pytest.approx(16.0)
    assert pe_band.minus_1sd == pytest.approx(12.0 - 8.0**0.5, abs=1e-3)
    assert pe_band.plus_1sd == pytest.approx(12.0 + 8.0**0.5, abs=1e-3)
    assert pe_band.percentile_rank == pytest.approx(100.0)
    assert pe_band.zone == "stretched"

    ev_band = next(band for band in stretched if band.metric == "EV_EBITDA")
    # EV/EBITDA history: (close*100 + 200) / 200 -> 41, 51, 61, 71, 81
    assert ev_band.min_val == pytest.approx(41.0)
    assert ev_band.median == pytest.approx(61.0)
    assert ev_band.max_val == pytest.approx(81.0)
    assert ev_band.current == pytest.approx(81.0)
    assert ev_band.zone == "stretched"

    # Latest price at the historical low -> undervalued zone + 20th percentile.
    undervalued = compute_valuation_bands(
        bars, annual, [], latest_price=80.0, shares=100.0, net_debt=200.0
    )
    low_band = next(band for band in undervalued if band.metric == "PE")
    assert low_band.current == pytest.approx(8.0)
    assert low_band.percentile_rank == pytest.approx(20.0)
    assert low_band.zone == "undervalued"

    # Latest price at the historical median -> fair zone + 60th percentile.
    fair = compute_valuation_bands(
        bars, annual, [], latest_price=120.0, shares=100.0, net_debt=200.0
    )
    fair_band = next(band for band in fair if band.metric == "PE")
    assert fair_band.current == pytest.approx(12.0)
    assert fair_band.percentile_rank == pytest.approx(60.0)
    assert fair_band.zone == "fair"


def test_valuation_bands_na_without_history() -> None:
    annual = [_period("2024-03-31", eps=10.0, ebitda=100.0)]
    bands = compute_valuation_bands(
        [{"date": "2025-01-02", "close": 100.0}],
        annual,
        [],
        latest_price=100.0,
        shares=10.0,
        net_debt=0.0,
    )
    assert {band.metric for band in bands} == {"PE", "EV_EBITDA"}
    assert all(band.zone == "na" for band in bands)


# ---------------------------------------------------------------------------
# 4. DuckDB VARIANT cache + FastAPI routes
# ---------------------------------------------------------------------------


class _FakeYfProvider:
    def __init__(self, result: YFinanceFundamentalsResult) -> None:
        self.result = result
        self.calls: list[str] = []

    async def fetch(self, canonical_id: str) -> YFinanceFundamentalsResult:
        self.calls.append(canonical_id)
        return self.result


def _fake_yf_result(canonical_id: str) -> YFinanceFundamentalsResult:
    annual = _annual_series()
    quarterly = [
        _period(
            "2024-06-30",
            revenue=320.0,
            ebitda=55.0,
            net_income=32.0,
            eps=3.2,
            operating_cash_flow=20.0,
            capex=8.0,
            period_type="quarterly",
            accounts_receivable=195.0,
            total_assets=2000.0,
            current_liabilities=500.0,
            total_debt=600.0,
            shareholders_equity=1000.0,
            interest_expense=12.0,
            shares_outstanding=100.0,
        ),
        _period(
            "2024-09-30",
            revenue=330.0,
            ebitda=58.0,
            net_income=34.0,
            eps=3.4,
            operating_cash_flow=22.0,
            capex=9.0,
            period_type="quarterly",
            accounts_receivable=200.0,
            total_assets=2010.0,
            current_liabilities=505.0,
            total_debt=600.0,
            shareholders_equity=1010.0,
            interest_expense=12.5,
            shares_outstanding=100.0,
        ),
    ]
    return YFinanceFundamentalsResult(
        canonical_id=canonical_id,
        symbol="RELIANCE.NS",
        annual=annual,
        quarterly=quarterly,
        currency="INR",
        sector="Energy",
        info={"currentPrice": 2900.0},
        latest_price=2900.0,
        shares_outstanding=100.0,
        promoter_or_insider_pct=50.3,
        institutional_pct=18.4,
        ok=True,
        warnings=[],
    )


def _seed_bars(store: MarketStore, canonical_id: str) -> None:
    start = datetime(2026, 12, 1, 0, 0, tzinfo=UTC)
    bars = []
    for offset, close in enumerate((2800.0, 2850.0, 2900.0)):
        bars.append(
            OHLCVBar(
                canonical_id=canonical_id,
                timeframe="1d",
                timestamp=start + timedelta(days=offset),
                open=close - 10.0,
                high=close + 15.0,
                low=close - 15.0,
                close=close,
                volume=1000.0,
                source="test",
            )
        )
    store.upsert_bars(bars)


def test_duckdb_variant_cache_and_fundamentals_routes(tmp_path: Path) -> None:
    settings = _settings(tmp_path)
    application = create_app(settings)
    with TestClient(application) as client:
        store: MarketStore = application.state.market_store
        _seed_bars(store, "NSE:RELIANCE")

        service: FundamentalsService = application.state.fundamentals_service
        fake_yf = _FakeYfProvider(_fake_yf_result("NSE:RELIANCE"))
        service.yf_provider = fake_yf

        # First call hits the mocked provider and persists a VARIANT snapshot.
        first = client.get("/api/fundamentals/NSE:RELIANCE")
        assert first.status_code == 200
        first_body = first.json()
        assert set(first_body) == {"data", "provenance", "warnings"}
        assert first_body["provenance"]["source"] == "Yahoo Finance"
        assert first_body["provenance"]["freshness"] == "delayed"
        data = first_body["data"]
        assert data["canonical_id"] == "NSE:RELIANCE"
        assert data["supported"] is True
        assert len(data["annual_periods"]) == 4
        assert len(data["quarterly_periods"]) == 2
        assert data["key_ratios"]["roe_pct"] == pytest.approx(12.0, abs=1e-2)
        assert {flag["code"] for flag in data["forensic_flags"]} == {
            "CASH_QUALITY",
            "RECEIVABLES_DIVERGENCE",
            "LEVERAGE_SOLVENCY",
            "CAPITAL_EFFICIENCY",
            "INSIDER_ACTIVITY",
        }
        assert {band["metric"] for band in data["valuation_bands"]} == {
            "PE",
            "EV_EBITDA",
        }
        assert data["ownership_summary"]["promoter_or_insider_pct"] == 50.3
        assert fake_yf.calls == ["NSE:RELIANCE"]

        # DuckDB fundamentals table holds the VARIANT metrics payload.
        rows = store.get_fundamentals("NSE:RELIANCE")
        assert len(rows) == 1
        assert rows[0]["source"] == "Yahoo Finance"
        stored_metrics = rows[0]["metrics"]
        assert isinstance(stored_metrics, dict)
        assert stored_metrics["payload"]["canonical_id"] == "NSE:RELIANCE"

        # Second call is served from the 24h DuckDB cache; provider is untouched.
        second = client.get("/api/fundamentals/NSE:RELIANCE")
        assert second.status_code == 200
        second_body = second.json()
        assert second_body["provenance"]["source"] == "duckdb-cache"
        assert second_body["provenance"]["tier"] == "cache"
        assert second_body["provenance"]["freshness"] == "cached"
        assert second_body["data"] == data
        assert fake_yf.calls == ["NSE:RELIANCE"]

        # Force refresh bypasses cache (local mode has no cooldown).
        refreshed = client.get(
            "/api/fundamentals/NSE:RELIANCE", params={"refresh": "true"}
        )
        assert refreshed.status_code == 200
        assert refreshed.json()["provenance"]["source"] == "Yahoo Finance"
        assert fake_yf.calls == ["NSE:RELIANCE", "NSE:RELIANCE"]

        # Same-sector peers endpoint returns a structured ApiResponse table.
        peers = client.get("/api/fundamentals/NSE:TCS/peers")
        assert peers.status_code == 200
        peers_body = peers.json()
        assert set(peers_body) == {"data", "provenance", "warnings"}
        rows_data = peers_body["data"]
        assert {row["symbol"] for row in rows_data} == {"TCS", "INFY", "WIPRO"}
        tcs_row = next(row for row in rows_data if row["symbol"] == "TCS")
        assert tcs_row["is_active"] is True
        assert tcs_row["roe_pct"] == pytest.approx(12.0, abs=1e-2)
        assert tcs_row["cached"] is True
        infy_row = next(row for row in rows_data if row["symbol"] == "INFY")
        assert infy_row["as_of"] is None  # peer has not been opened yet
        assert infy_row["is_active"] is False
        assert any("no cached fundamentals" in warning for warning in peers_body["warnings"])

        # Non-equity instruments are rejected cleanly with an informative payload.
        crypto = client.get("/api/fundamentals/CRYPTO:BTCUSDT")
        assert crypto.status_code == 200
        crypto_body = crypto.json()
        assert crypto_body["data"]["supported"] is False
        assert "Indian and US Equities" in crypto_body["data"]["note"]
        assert crypto_body["warnings"]
        assert crypto_body["data"]["annual_periods"] == []

        crypto_peers = client.get("/api/fundamentals/CRYPTO:BTCUSDT/peers")
        assert crypto_peers.status_code == 200
        assert crypto_peers.json()["data"] == []

        # Unknown instruments return the mandatory 404 error envelope.
        missing = client.get("/api/fundamentals/NSE:NOTREAL")
        assert missing.status_code == 404
        assert set(missing.json()) == {"error"}
        assert missing.json()["error"]["code"] == "INSTRUMENT_NOT_FOUND"


def test_public_mode_refresh_cooldown(tmp_path: Path) -> None:
    settings = _settings(tmp_path, mode="public")
    store = MarketStore(settings)
    fake_yf = _FakeYfProvider(_fake_yf_result("NSE:RELIANCE"))
    service = FundamentalsService(
        store=store,
        settings=settings,
        yf_provider=fake_yf,  # type: ignore[arg-type]
        monotonic=lambda: 100.0,
    )

    import asyncio

    asyncio.run(service.get_fundamentals("NSE:RELIANCE", refresh=True))
    assert len(fake_yf.calls) == 1

    with pytest.raises(Exception) as exc_info:
        asyncio.run(service.get_fundamentals("NSE:RELIANCE", refresh=True))
    assert getattr(exc_info.value, "status_code", None) == 429
    assert getattr(exc_info.value, "code", None) == "FUNDAMENTALS_REFRESH_COOLDOWN"


def test_yf_provider_maps_flexible_labels_and_nan_to_none() -> None:
    import pandas as pd

    class _FakeTicker:
        income_stmt = pd.DataFrame(
            {
                pd.Timestamp("2024-03-31"): [1200.0, 180.0, 120.0, 12.0],
                pd.Timestamp("2023-03-31"): [1000.0, 150.0, 100.0, 10.0],
            },
            index=["Total Revenue", "Operating Income", "Net Income", "Diluted EPS"],
        )
        quarterly_income_stmt = pd.DataFrame(
            {pd.Timestamp("2024-06-30"): [320.0, float("nan"), 30.0, 3.0]},
            index=["Total Revenue", "Operating Income", "Net Income", "Diluted EPS"],
        )
        balance_sheet = pd.DataFrame(
            {
                pd.Timestamp("2024-03-31"): [2000.0, 500.0, 600.0, 100.0, 1000.0, 150.0],
            },
            index=[
                "Total Assets",
                "Current Liabilities",
                "Total Debt",
                "Cash And Cash Equivalents",
                "Stockholders Equity",
                "Accounts Receivable",
            ],
        )
        quarterly_balance_sheet = pd.DataFrame()
        cashflow = pd.DataFrame(
            {
                pd.Timestamp("2024-03-31"): [90.0, -30.0],
            },
            index=["Operating Cash Flow", "Capital Expenditure"],
        )
        quarterly_cashflow = pd.DataFrame()
        info = {
            "financialCurrency": "INR",
            "heldPercentInsiders": 0.503,
            "heldPercentInstitutions": 0.184,
            "regularMarketPrice": 2900.0,
            "sharesOutstanding": 100.0,
        }

    provider = YFinanceFundamentalsProvider(ticker_factory=lambda symbol: _FakeTicker())
    import asyncio

    result = asyncio.run(provider.fetch("NSE:RELIANCE"))
    assert result.ok is True
    assert result.currency == "INR"
    assert [p.period_end for p in result.annual] == ["2023-03-31", "2024-03-31"]
    latest = result.annual[-1]
    assert latest.revenue == 1200.0
    assert latest.operating_cash_flow == 90.0
    assert latest.capex == 30.0  # normalized to positive outflow
    assert latest.free_cash_flow == 60.0
    assert latest.total_assets == 2000.0
    assert latest.current_liabilities == 500.0
    assert latest.shareholders_equity == 1000.0
    assert latest.accounts_receivable == 150.0

    # NaN Operating Income maps to None, never 0.0.
    assert len(result.quarterly) == 1
    assert result.quarterly[0].ebit is None
    assert result.quarterly[0].revenue == 320.0
    assert result.promoter_or_insider_pct == pytest.approx(50.3)
    assert result.institutional_pct == pytest.approx(18.4)
    assert result.latest_price == 2900.0


def test_yf_provider_skips_balance_only_columns_derives_eps_and_reads_history() -> None:
    import pandas as pd

    class _FakeTicker:
        income_stmt = pd.DataFrame(
            {pd.Timestamp("2024-03-31"): [1000.0, 100.0]},
            index=["Total Revenue", "Net Income"],
        )
        quarterly_income_stmt = pd.DataFrame(
            {pd.Timestamp("2024-06-30"): [250.0, 25.0]},
            index=["Total Revenue", "Net Income"],
        )
        balance_sheet = pd.DataFrame(
            {
                pd.Timestamp("2024-03-31"): [500.0, 50.0],
                # Stale balance-only column with no income/cash data.
                pd.Timestamp("2023-03-31"): [450.0, 45.0],
            },
            index=["Ordinary Shares Number", "Total Assets"],
        )
        quarterly_balance_sheet = pd.DataFrame()
        cashflow = pd.DataFrame(
            {pd.Timestamp("2024-03-31"): [80.0, -20.0]},
            index=["Operating Cash Flow", "Capital Expenditure"],
        )
        quarterly_cashflow = pd.DataFrame()
        info = {"financialCurrency": "INR"}

        def history(self, **kwargs: Any) -> pd.DataFrame:
            return pd.DataFrame(
                {"Close": [98.5, 101.25]},
                index=[pd.Timestamp("2024-01-02"), pd.Timestamp("2024-01-03")],
            )

    provider = YFinanceFundamentalsProvider(ticker_factory=lambda symbol: _FakeTicker())
    import asyncio

    result = asyncio.run(provider.fetch("NSE:RELIANCE"))
    assert [p.period_end for p in result.annual] == ["2024-03-31"]
    # No EPS row -> derived from Net Income 100 / Ordinary Shares 500.
    assert result.annual[0].eps == pytest.approx(0.2)
    assert result.annual[0].shares_outstanding == pytest.approx(500.0)
    assert [p.period_end for p in result.quarterly] == ["2024-06-30"]
    assert result.price_history == [
        {"date": "2024-01-02", "close": 98.5},
        {"date": "2024-01-03", "close": 101.25},
    ]
