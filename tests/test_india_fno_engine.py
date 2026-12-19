"""Tests: Indian option-chain analytics, NSE resilience, and cash-market flow."""

from __future__ import annotations

import asyncio
import math
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient

from app import create_app
from core.calendar_master import ContractMaster
from core.calendar_master import MarketCalendar as CalendarMaster
from core.config import Settings
from core.contracts import OptionContractSnapshot
from core.storage import MarketStore
from modules.derivatives.analytics import (
    classify_buildup,
    compute_chain_summary,
    compute_gex_profile,
    compute_max_pain,
)
from modules.derivatives.greeks import (
    bs_greeks,
    bs_price,
    enrich_chain_greeks,
    implied_volatility,
    time_to_expiry_years,
)
from modules.derivatives.india_flow import (
    IndiaEquityFlowService,
    StaleBhavcopyDateError,
    parse_sec_bhavdata_full,
)
from modules.derivatives.nse_chain_provider import (
    BaseOptionChainProvider,
    NSEOptionChainProvider,
    NSEOptionChainUnavailable,
    OptionChainFetchResult,
)
from modules.derivatives.service import (
    IndiaDerivativesService,
    OptionChainUnavailable,
)
from modules.derivatives.snapshot_store import FnOSnapshotStore

EXPIRY = date(2026, 12, 24)
SPOT = 25_000.0


def _settings(tmp_path: Path) -> Settings:
    return Settings(_env_file=None, data_dir=tmp_path / "data")


def _contract(
    strike: float,
    option_type: str,
    *,
    ltp: float,
    oi: float,
    volume: float,
    price_change: float = 0.0,
    oi_change: float = 0.0,
    iv: float | None = 0.18,
) -> OptionContractSnapshot:
    return OptionContractSnapshot(
        canonical_id=f"NFO:NIFTY-{EXPIRY:%Y%m%d}-{int(strike)}-{option_type}",
        underlying="NFO:NIFTY",
        expiry=EXPIRY,
        strike=strike,
        option_type=option_type,  # type: ignore[arg-type]
        ltp=ltp,
        bid=max(ltp - 0.5, 0.05),
        ask=ltp + 0.5,
        volume=volume,
        open_interest=oi,
        oi_change=oi_change,
        price_change=price_change,
        iv=iv,
    )


def _sample_contracts() -> list[OptionContractSnapshot]:
    return [
        _contract(
            24_900, "CE", ltp=160.0, oi=1_000, volume=500, price_change=5.0, oi_change=100
        ),
        _contract(
            24_900, "PE", ltp=25.0, oi=900, volume=400, price_change=-1.0, oi_change=40
        ),
        _contract(
            25_000, "CE", ltp=60.0, oi=1_500, volume=900, price_change=-2.0, oi_change=80
        ),
        _contract(
            25_000, "PE", ltp=60.0, oi=1_600, volume=950, price_change=2.0, oi_change=90
        ),
        _contract(
            25_100, "CE", ltp=20.0, oi=1_200, volume=600, price_change=-3.0, oi_change=-70
        ),
        _contract(
            25_100, "PE", ltp=140.0, oi=1_100, volume=550, price_change=-4.0, oi_change=-50
        ),
    ]


class StaticProvider(BaseOptionChainProvider):
    """Deterministic offline provider used by service and API tests."""

    def __init__(
        self,
        contracts: list[OptionContractSnapshot] | None = None,
        *,
        error: Exception | None = None,
        spot: float = SPOT,
    ) -> None:
        self.contracts = contracts if contracts is not None else _sample_contracts()
        self.error = error
        self.spot = spot
        self.calls = 0

    async def fetch_chain(
        self,
        underlying: str,
        expiry: date | str | None = None,
    ) -> OptionChainFetchResult:
        self.calls += 1
        if self.error is not None:
            raise self.error
        return OptionChainFetchResult(
            underlying=underlying,
            expiry=EXPIRY,
            spot=self.spot,
            contracts=self.contracts,
            available_expiries=[EXPIRY],
            source="nse",
            delayed=True,
        )


def _service(
    tmp_path: Path,
    provider: BaseOptionChainProvider,
) -> tuple[IndiaDerivativesService, MarketStore, FnOSnapshotStore]:
    store = MarketStore(_settings(tmp_path))
    contracts = ContractMaster(store)
    snapshots = FnOSnapshotStore(store)
    service = IndiaDerivativesService(
        provider=provider,
        snapshots=snapshots,
        contracts=contracts,
        calendar=CalendarMaster(),
    )
    return service, store, snapshots


# ---------------------------------------------------------------------------
# Black-Scholes-Merton pricing and Greeks
# ---------------------------------------------------------------------------


def test_bsm_price_parity_iv_roundtrip_and_greeks_signs() -> None:
    t_years = 30.0 / 365.0
    call = bs_price(SPOT, 25_000.0, t_years, 0.065, 0.22, "CE")
    put = bs_price(SPOT, 25_000.0, t_years, 0.065, 0.22, "PE")

    # Put-call parity: C - P = S - K * exp(-rT).
    expected = SPOT - 25_000.0 * math.exp(-0.065 * t_years)
    assert call - put == pytest.approx(expected, abs=1e-6)

    solved = implied_volatility(call, SPOT, 25_000.0, t_years, 0.065, "CE")
    assert solved is not None
    assert solved == pytest.approx(0.22, abs=1e-4)

    call_greeks = bs_greeks(SPOT, 25_000.0, t_years, 0.065, 0.22, "CE")
    put_greeks = bs_greeks(SPOT, 25_000.0, t_years, 0.065, 0.22, "PE")
    assert 0.0 < call_greeks["delta"] < 1.0
    assert -1.0 < put_greeks["delta"] < 0.0
    assert call_greeks["gamma"] > 0.0
    assert call_greeks["vega"] > 0.0
    assert call_greeks["theta"] < 0.0
    assert put_greeks["theta"] < 0.0

    # Expired and worthless contracts degrade cleanly instead of raising.
    assert bs_price(SPOT, 25_000.0, 0.0, 0.065, 0.22, "CE") == 0.0
    assert implied_volatility(0.0, SPOT, 25_000.0, t_years, 0.065, "CE") is None
    with pytest.raises(ValueError):
        bs_price(SPOT, 25_000.0, t_years, 0.065, 0.22, "XX")  # type: ignore[arg-type]


def test_greek_enrichment_keeps_iv_and_handles_expiry() -> None:
    now = datetime(2026, 12, 18, 6, 0, tzinfo=UTC)
    enriched = enrich_chain_greeks(_sample_contracts(), SPOT, EXPIRY, now)
    assert len(enriched) == 6
    for contract in enriched:
        assert contract.iv == pytest.approx(0.18)
        assert contract.delta is not None
        assert contract.gamma is not None
        assert contract.vega is not None

    expired = enrich_chain_greeks(
        _sample_contracts(),
        SPOT,
        date(2026, 12, 17),
        now,
    )
    assert all(contract.gamma == 0.0 for contract in expired)
    assert time_to_expiry_years(date(2026, 12, 17), now) == 0.0


# ---------------------------------------------------------------------------
# Option-chain analytics
# ---------------------------------------------------------------------------


def test_buildup_classification_quadrants() -> None:
    assert classify_buildup(1.0, 10.0) == "Long Buildup"
    assert classify_buildup(-1.0, 10.0) == "Short Buildup"
    assert classify_buildup(-1.0, -10.0) == "Long Unwinding"
    assert classify_buildup(1.0, -10.0) == "Short Covering"
    assert classify_buildup(0.0, 10.0) == "Neutral"


def test_chain_summary_uses_expiry_lot_size_and_structural_levels() -> None:
    now = datetime(2026, 12, 18, 6, 0, tzinfo=UTC)
    enriched = enrich_chain_greeks(_sample_contracts(), SPOT, EXPIRY, now)
    summary = compute_chain_summary(enriched, SPOT, 65, EXPIRY)

    assert summary.atm_strike == 25_000.0
    assert summary.lot_size == 65
    assert summary.atm_straddle_price == pytest.approx(120.0)
    assert summary.expected_move_pct == pytest.approx(0.48)
    assert summary.pcr_oi == pytest.approx(3_600 / 3_700)
    assert summary.pcr_volume == pytest.approx(1_900 / 2_000)
    assert summary.max_pain == 25_000.0
    assert summary.call_wall_strike == 25_000.0
    assert summary.put_wall_strike == 25_000.0
    assert math.isfinite(summary.total_net_gex)
    assert summary.iv_skew_25d is not None

    atm_row = next(row for row in summary.rows if row.is_atm)
    assert atm_row.ce is not None and atm_row.pe is not None
    assert atm_row.call_buildup == "Short Buildup"
    assert atm_row.put_buildup == "Long Buildup"

    # The lot-size argument must scale GEX; never hardcode a lot size.
    unscaled = compute_gex_profile(enriched, SPOT, 1)
    scaled = compute_gex_profile(enriched, SPOT, 65)
    assert float(scaled["total_net_gex"]) == pytest.approx(
        float(unscaled["total_net_gex"]) * 65
    )

    with pytest.raises(ValueError):
        compute_gex_profile(enriched, SPOT, 0)


def test_max_pain_falls_back_when_open_interest_is_missing() -> None:
    contracts = [
        _contract(24_900, "CE", ltp=10, oi=0, volume=0),
        _contract(25_000, "PE", ltp=10, oi=0, volume=0),
    ]
    assert compute_max_pain(contracts, SPOT) == SPOT


# ---------------------------------------------------------------------------
# NSE provider (mocked HTTP, fully offline)
# ---------------------------------------------------------------------------


def _nse_payload() -> dict[str, Any]:
    return {
        "records": {
            "expiryDates": ["24-Dec-2026", "31-Dec-2026"],
            "underlyingValue": SPOT,
            "data": [
                {
                    "strikePrice": 25_000,
                    "expiryDate": "24-Dec-2026",
                    "CE": {
                        "lastPrice": 60.5,
                        "openInterest": 1_500,
                        "changeinOpenInterest": 90,
                        "totalTradedVolume": 950,
                        "impliedVolatility": 14.5,
                        "change": 2.25,
                    },
                    "PE": {
                        "lastPrice": 59.5,
                        "openInterest": 1_600,
                        "changeinOpenInterest": -40,
                        "totalTradedVolume": 900,
                        "impliedVolatility": 15.5,
                        "change": -1.5,
                    },
                },
                {
                    "strikePrice": 25_100,
                    "expiryDate": "31-Dec-2026",
                    "CE": {"lastPrice": 80.0, "openInterest": 10},
                },
            ],
        }
    }


def test_nse_provider_warms_cookies_and_normalizes_payload() -> None:
    requests: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request.url.path)
        if request.url.path in {"", "/", "/option-chain"}:
            return httpx.Response(200, text="<html>ok</html>")
        if request.url.path == "/api/option-chain-indices":
            return httpx.Response(200, json=_nse_payload())
        return httpx.Response(404)

    provider = NSEOptionChainProvider(transport=httpx.MockTransport(handler))
    result = asyncio.run(provider.fetch_chain("NFO:NIFTY"))

    assert requests[0] == "/"
    assert requests[1] == "/option-chain"
    assert result.expiry == EXPIRY
    assert result.spot == SPOT
    assert len(result.contracts) == 2
    assert result.available_expiries == [EXPIRY, date(2026, 12, 31)]

    call = next(
        contract for contract in result.contracts if contract.option_type == "CE"
    )
    assert call.ltp == 60.5
    assert call.iv == pytest.approx(0.145)
    assert call.oi_change == 90.0
    assert call.price_change == 2.25
    assert call.canonical_id == "NFO:NIFTY-20261224-25000-CE"


def test_nse_provider_raises_on_403_and_invalid_payload() -> None:
    def forbidden(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/api/option-chain-indices":
            return httpx.Response(403, json={"error": "blocked"})
        return httpx.Response(200, text="ok")

    provider = NSEOptionChainProvider(transport=httpx.MockTransport(forbidden))
    with pytest.raises(NSEOptionChainUnavailable) as excinfo:
        asyncio.run(provider.fetch_chain("NFO:NIFTY"))
    assert excinfo.value.status_code == 403

    def timed_out(request: httpx.Request) -> httpx.Response:
        raise httpx.TimeoutException("simulated timeout", request=request)

    timeout_provider = NSEOptionChainProvider(
        transport=httpx.MockTransport(timed_out)
    )
    with pytest.raises(NSEOptionChainUnavailable):
        asyncio.run(timeout_provider.fetch_chain("NFO:NIFTY"))

    with pytest.raises(NSEOptionChainUnavailable):
        provider.normalize_payload({}, "NFO:NIFTY")


# ---------------------------------------------------------------------------
# Snapshot archive and service fallback
# ---------------------------------------------------------------------------


def test_snapshot_store_deduplicates_and_service_falls_back(tmp_path: Path) -> None:
    service, store, snapshots = _service(tmp_path, StaticProvider())
    try:
        moment = datetime(2026, 12, 18, 6, 0, tzinfo=UTC)
        assert snapshots.save_snapshot(
            "NFO:NIFTY", EXPIRY.isoformat(), moment, _sample_contracts(), spot=SPOT
        )
        assert not snapshots.save_snapshot(
            "NFO:NIFTY",
            EXPIRY.isoformat(),
            moment + timedelta(seconds=30),
            _sample_contracts(),
            spot=SPOT,
        )

        loaded, timestamp, spot = snapshots.load_latest_snapshot_with_meta(
            "NFO:NIFTY"
        )
        assert len(loaded) == 6
        assert timestamp == moment
        assert spot == SPOT

        stamps = snapshots.list_snapshot_timestamps(
            "NFO:NIFTY", date(2026, 12, 18)
        )
        assert stamps == ["2026-12-18T06:00:00Z"]

        fallback_service = IndiaDerivativesService(
            provider=StaticProvider(error=NSEOptionChainUnavailable("blocked", status_code=403)),
            snapshots=snapshots,
            contracts=service.contracts,
            calendar=service.calendar,
        )
        result = asyncio.run(fallback_service.get_chain("NFO:NIFTY", EXPIRY))
        assert result.freshness == "stale"
        assert result.source == "parquet-snapshot"
        assert result.warnings
        assert result.payload.lot_size == 65
        assert len(result.payload.rows) == 3
        assert result.payload.snapshot_ts == moment
    finally:
        store.close()


def test_service_uses_fresh_nse_chain_and_persists_snapshot(tmp_path: Path) -> None:
    provider = StaticProvider()
    service, store, snapshots = _service(tmp_path, provider)
    try:
        result = asyncio.run(service.get_chain("NIFTY", EXPIRY))
        assert provider.calls == 1
        assert result.freshness == "delayed"
        assert result.source == "nse"
        assert result.payload.underlying == "NFO:NIFTY"
        assert result.payload.spot == SPOT
        assert result.payload.available_expiries == [EXPIRY]
        assert result.payload.rows[0].strike == 24_900.0

        archived, _, archived_spot = snapshots.load_latest_snapshot_with_meta(
            "NFO:NIFTY", EXPIRY.isoformat()
        )
        assert archived
        assert archived_spot == SPOT
    finally:
        store.close()


def test_service_raises_when_nse_and_archive_are_empty(tmp_path: Path) -> None:
    service, store, _ = _service(
        tmp_path, StaticProvider(error=NSEOptionChainUnavailable("timeout"))
    )
    try:
        with pytest.raises(OptionChainUnavailable):
            asyncio.run(service.get_chain("NFO:NIFTY", EXPIRY))
    finally:
        store.close()


# ---------------------------------------------------------------------------
# Delivery bhavcopy + FII/DII flow
# ---------------------------------------------------------------------------


BHAVCOPY = (
    " DATE1 , SYMBOL , SERIES , CLOSE_PRICE , TTL_TRD_QNTY , "
    "DELIV_QTY , DELIV_PER , TURNOVER_LACS \n"
    " 18-Dec-2026 , RELIANCE , EQ , 2900.5 , 100000 , 60000 , 60.0 , 12345.6 \n"
    " 18-Dec-2026 , NIFTY , BE , 25000.0 , 500 , 100 , 20.0 , 10.0 \n"
)


def test_delivery_bhavcopy_trims_headers_cells_and_rejects_stale_dates() -> None:
    records = parse_sec_bhavdata_full(BHAVCOPY, expected_date=date(2026, 12, 18))
    assert len(records) == 1
    record = records[0]
    assert record["symbol"] == "RELIANCE"
    assert record["canonical_id"] == "NSE:RELIANCE"
    assert record["close"] == pytest.approx(2900.5)
    assert record["traded_qty"] == pytest.approx(100_000.0)
    assert record["deliverable_qty"] == pytest.approx(60_000.0)
    assert record["delivery_pct"] == pytest.approx(60.0)
    assert record["turnover_cr"] == pytest.approx(123.456)

    with pytest.raises(StaleBhavcopyDateError):
        parse_sec_bhavdata_full(BHAVCOPY, expected_date=date(2026, 12, 17))

    assert parse_sec_bhavdata_full("", expected_date=date(2026, 12, 18)) == []


def test_delivery_spike_detection_and_fii_dii_history(tmp_path: Path) -> None:
    flow = IndiaEquityFlowService(data_dir=tmp_path / "flow")
    base = date(2026, 1, 1)
    records = [
        {
            "canonical_id": "NSE:RELIANCE",
            "symbol": "RELIANCE",
            "trade_date": base + timedelta(days=offset),
            "close": 2900.0,
            "traded_qty": 100_000.0,
            "deliverable_qty": 20_000.0,
            "delivery_pct": 20.0,
            "turnover_cr": 100.0,
        }
        for offset in range(20)
    ]
    records.append(
        {
            "canonical_id": "NSE:RELIANCE",
            "symbol": "RELIANCE",
            "trade_date": base + timedelta(days=20),
            "close": 2950.0,
            "traded_qty": 150_000.0,
            "deliverable_qty": 90_000.0,
            "delivery_pct": 60.0,
            "turnover_cr": 150.0,
        }
    )
    assert flow.upsert_delivery_records(records) == 21

    spikes = flow.get_delivery_spikes(min_spike=1.5, limit=10)
    assert len(spikes) == 1
    assert spikes[0]["symbol"] == "RELIANCE"
    assert spikes[0]["spike_ratio"] == pytest.approx(3.0)
    assert spikes[0]["is_spike"] is True
    assert spikes[0]["avg_20d_delivery_pct"] == pytest.approx(20.0)
    assert flow.get_delivery_spikes(min_spike=5.0, limit=10) == []

    payload = [
        {
            "category": "FII/FPI",
            "date": "18-Dec-2026",
            "buyValue": "1,000",
            "sellValue": "800",
            "netValue": "200",
        },
        {
            "category": "DII",
            "date": "18-Dec-2026",
            "buyValue": "500",
            "sellValue": "650",
            "netValue": "-150",
        },
    ]
    parsed = flow._parse_fii_dii_payload(payload)
    assert parsed == [
        {
            "trade_date": date(2026, 12, 18),
            "fii_net_cr": 200.0,
            "dii_net_cr": -150.0,
            "fii_buy_cr": 1000.0,
            "fii_sell_cr": 800.0,
            "dii_buy_cr": 500.0,
            "dii_sell_cr": 650.0,
            "source": "nse",
        }
    ]
    assert flow.upsert_fii_dii(parsed) == 1
    history = flow.get_fii_dii_history(days=20)
    assert history == [
        {
            "trade_date": "2026-12-18",
            "fii_net_cr": 200.0,
            "dii_net_cr": -150.0,
            "fii_buy_cr": 1000.0,
            "fii_sell_cr": 800.0,
            "dii_buy_cr": 500.0,
            "dii_sell_cr": 650.0,
            "source": "nse",
        }
    ]


# ---------------------------------------------------------------------------
# REST endpoints (offline state injection)
# ---------------------------------------------------------------------------


class StubFlowService:
    """Minimal flow service double for API-envelope tests."""

    def __init__(self, rows: list[dict[str, Any]], *, source: str = "cache") -> None:
        self.rows = rows
        self.last_fii_dii_source = source

    def get_delivery_spikes(self, min_spike: float = 1.5, limit: int = 30) -> list[dict[str, Any]]:
        return self.rows[:limit]

    async def refresh_fii_dii(self, days: int = 20) -> list[dict[str, Any]]:
        return self.rows[:days]


def test_fno_rest_endpoints_return_envelopes(tmp_path: Path) -> None:
    settings = _settings(tmp_path)
    service, store, _ = _service(tmp_path, StaticProvider())
    flow = IndiaEquityFlowService(data_dir=tmp_path / "flow-api")
    today = date(2026, 12, 18)
    flow.upsert_delivery_records(
        [
            {
                "canonical_id": "NSE:RELIANCE",
                "symbol": "RELIANCE",
                "trade_date": today - timedelta(days=offset),
                "close": 2900.0,
                "traded_qty": 100_000.0,
                "deliverable_qty": 20_000.0,
                "delivery_pct": 20.0,
                "turnover_cr": 100.0,
            }
            for offset in range(20, 0, -1)
        ]
        + [
            {
                "canonical_id": "NSE:RELIANCE",
                "symbol": "RELIANCE",
                "trade_date": today,
                "close": 2950.0,
                "traded_qty": 150_000.0,
                "deliverable_qty": 90_000.0,
                "delivery_pct": 60.0,
                "turnover_cr": 150.0,
            }
        ]
    )

    with TestClient(create_app(settings)) as client:
        client.app.state.derivatives_service = service
        client.app.state.india_flow_service = flow

        service.snapshots.save_snapshot(
            "NFO:NIFTY",
            EXPIRY.isoformat(),
            datetime(2026, 12, 18, 6, 0, tzinfo=UTC),
            _sample_contracts(),
            spot=SPOT,
        )

        chain = client.get(
            "/api/fno/chain",
            params={"underlying": "NFO:NIFTY", "expiry": EXPIRY.isoformat()},
        )
        assert chain.status_code == 200
        chain_payload = chain.json()
        assert chain_payload["data"]["lot_size"] == 65
        assert len(chain_payload["data"]["rows"]) == 3
        assert chain_payload["provenance"]["freshness"] == "delayed"
        assert chain_payload["provenance"]["source"] == "nse"
        assert chain_payload["warnings"] == []

        snapshot_response = client.get(
            "/api/fno/snapshots",
            params={"underlying": "NFO:NIFTY", "trade_date": "2026-12-18"},
        )
        assert snapshot_response.status_code == 200
        assert snapshot_response.json()["data"]
        assert snapshot_response.json()["provenance"]["freshness"] == "cached"

        delivery = client.get(
            "/api/india/flow/delivery", params={"min_spike": 1.5, "limit": 10}
        )
        assert delivery.status_code == 200
        assert delivery.json()["data"][0]["symbol"] == "RELIANCE"
        assert delivery.json()["data"][0]["spike_ratio"] == pytest.approx(3.0)

        client.app.state.india_flow_service = StubFlowService(
            [
                {
                    "trade_date": "2026-12-18",
                    "fii_net_cr": 200.0,
                    "dii_net_cr": -150.0,
                    "fii_buy_cr": 1000.0,
                    "fii_sell_cr": 800.0,
                    "dii_buy_cr": 500.0,
                    "dii_sell_cr": 650.0,
                    "source": "nse",
                }
            ]
        )
        fii_dii = client.get("/api/india/flow/fii-dii", params={"days": 20})
        assert fii_dii.status_code == 200
        assert fii_dii.json()["data"][0]["fii_net_cr"] == 200.0
        assert fii_dii.json()["provenance"]["freshness"] == "stale"
        assert fii_dii.json()["warnings"]

        for path, params in [
            ("/api/fno/chain", {"underlying": "bad id!"}),
            ("/api/fno/snapshots", {"underlying": "bad id!"}),
            ("/api/india/flow/delivery", {"min_spike": 0}),
            ("/api/india/flow/fii-dii", {"days": 0}),
        ]:
            response = client.get(path, params=params)
            assert response.status_code == 422
            assert response.json()["error"]["code"] == "VALIDATION_ERROR"

    store.close()


def test_chain_endpoint_returns_503_never_500_when_unavailable(tmp_path: Path) -> None:
    settings = _settings(tmp_path)
    failing = StaticProvider(error=NSEOptionChainUnavailable("blocked", status_code=403))
    service, store, _ = _service(tmp_path, failing)
    with TestClient(create_app(settings)) as client:
        client.app.state.derivatives_service = service
        response = client.get(
            "/api/fno/chain", params={"underlying": "NFO:NIFTY"}
        )
        assert response.status_code == 503
        assert response.json()["error"]["code"] == "OPTION_CHAIN_UNAVAILABLE"
        assert response.json()["error"]["retryable"] is True
    store.close()
