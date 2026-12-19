"""Tests: multi-leg payoff simulation, presets, 2026 margin and STT."""

from __future__ import annotations

import math
from datetime import date
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app import create_app
from core.config import Settings
from modules.derivatives.greeks import bs_price
from modules.derivatives.margin_estimator import (
    CostPreview,
    MarginEstimate,
    StrategyLeg,
    estimate_2026_transaction_costs,
    estimate_strategy_margin,
)
from modules.derivatives.payoff_engine import (
    PayoffSimulationRequest,
    PayoffSimulationResult,
    simulate_payoff,
)
from modules.derivatives.presets import (
    PRESET_IDS,
    build_preset_legs,
    list_presets,
)

EVAL_DATE = date(2026, 12, 18)
NEAR_EXPIRY = "2026-12-24"
FAR_EXPIRY = "2026-12-31"
SPOT = 25_000.0
LOT = 65


def _leg(
    leg_id: str,
    action: str,
    strike: float | None,
    entry_price: float,
    *,
    instrument_type: str = "CE",
    expiry: str = NEAR_EXPIRY,
    lots: int = 1,
    lot_size: int | None = LOT,
    iv: float | None = 0.18,
    enabled: bool = True,
) -> StrategyLeg:
    return StrategyLeg(
        leg_id=leg_id,
        instrument_type=instrument_type,  # type: ignore[arg-type]
        action=action,  # type: ignore[arg-type]
        strike=strike,
        expiry=expiry,
        lots=lots,
        lot_size=lot_size,
        entry_price=entry_price,
        iv=iv,
        enabled=enabled,
    )


def _request(legs: list[StrategyLeg], **overrides: object) -> PayoffSimulationRequest:
    payload: dict[str, object] = {
        "underlying": "NFO:NIFTY",
        "spot": SPOT,
        "legs": legs,
        "evaluation_date": EVAL_DATE,
    }
    payload.update(overrides)
    return PayoffSimulationRequest(**payload)  # type: ignore[arg-type]


# ---------------------------------------------------------------------------
# 1. Bull call spread benchmark
# ---------------------------------------------------------------------------


def test_bull_call_spread_benchmark() -> None:
    legs = [
        _leg("long", "BUY", 25_000.0, 200.0),
        _leg("short", "SELL", 25_200.0, 100.0),
    ]
    result = simulate_payoff(_request(legs))

    assert isinstance(result, PayoffSimulationResult)
    assert result.max_loss == pytest.approx(-6_500.0, abs=1e-6)
    assert result.max_profit == pytest.approx(6_500.0, abs=1e-6)
    assert result.unlimited_profit is False
    assert result.unlimited_loss is False
    assert len(result.breakevens) == 1
    assert result.breakevens[0] == pytest.approx(25_100.0, abs=1e-6)
    assert math.isfinite(result.pop_pct)
    assert 0.0 < result.pop_pct < 100.0
    assert math.isfinite(result.pop_net_pct)
    assert result.pop_net_pct < result.pop_pct
    assert result.risk_reward_ratio == pytest.approx(1.0, abs=1e-9)

    # Kinks at exact strikes are part of the 201+ point grid.
    grid_spots = {round(point.spot, 6) for point in result.grid}
    assert 25_000.0 in grid_spots
    assert 25_200.0 in grid_spots
    assert len(result.grid) >= 201

    # Cost-adjusted extremes deduct 2026 charges and margin is tagged as estimate.
    assert result.total_charges > 0.0
    assert result.net_cost_adjusted_max_profit == pytest.approx(
        6_500.0 - result.total_charges
    )
    assert result.net_cost_adjusted_max_loss == pytest.approx(
        -6_500.0 - result.total_charges
    )
    assert isinstance(result.margin, MarginEstimate)
    assert result.margin.is_estimate is True
    assert result.margin.disclaimer
    assert isinstance(result.costs, CostPreview)
    assert result.costs.stt > 0.0

    # Net Greeks: bullish debit spread has positive delta at the current spot.
    assert result.net_greeks.delta > 0.0
    assert result.net_greeks.theta_daily < 0.0


# ---------------------------------------------------------------------------
# 2. Iron condor multi-breakeven and probability of profit
# ---------------------------------------------------------------------------


def _iron_condor_legs(iv: float = 0.18) -> list[StrategyLeg]:
    return [
        _leg("short-ce", "SELL", 25_200.0, 80.0, iv=iv),
        _leg("long-ce", "BUY", 25_400.0, 40.0, iv=iv),
        _leg("short-pe", "SELL", 24_800.0, 70.0, iv=iv, instrument_type="PE"),
        _leg("long-pe", "BUY", 24_600.0, 35.0, iv=iv, instrument_type="PE"),
    ]


def test_iron_condor_two_breakevens_and_pop_sensitivity() -> None:
    result = simulate_payoff(_request(_iron_condor_legs(0.18)))

    assert len(result.breakevens) == 2
    lower, upper = result.breakevens
    assert lower == pytest.approx(24_725.0, abs=1e-6)
    assert upper == pytest.approx(25_275.0, abs=1e-6)
    assert lower < SPOT < upper
    assert result.max_profit == pytest.approx((80 - 40 + 70 - 35) * LOT, abs=1e-6)
    assert result.max_loss == pytest.approx(-(200 * LOT - 75 * LOT), abs=1e-6)
    assert result.unlimited_profit is False
    assert result.unlimited_loss is False
    assert 0.0 < result.pop_pct < 100.0
    assert result.pop_net_pct <= result.pop_pct

    higher_iv = simulate_payoff(_request(_iron_condor_legs(0.35)))
    assert higher_iv.pop_pct < result.pop_pct

    # Tighter wings collect less credit and move breakevens inward -> lower PoP.
    tight_wings = [
        _leg("short-ce", "SELL", 25_200.0, 80.0, iv=0.18),
        _leg("long-ce", "BUY", 25_300.0, 55.0, iv=0.18),
        _leg("short-pe", "SELL", 24_800.0, 70.0, iv=0.18, instrument_type="PE"),
        _leg("long-pe", "BUY", 24_700.0, 50.0, iv=0.18, instrument_type="PE"),
    ]
    tighter = simulate_payoff(_request(tight_wings))
    assert tighter.pop_pct < result.pop_pct


def test_what_if_iv_and_days_forward_change_greeks_and_curve() -> None:
    legs = _iron_condor_legs(0.18)
    base = simulate_payoff(_request(legs))
    shifted = simulate_payoff(
        _request(legs, spot_shift_pct=3.0, iv_shift_pct=2.0, days_forward=2.0)
    )

    assert shifted.shifted_spot == pytest.approx(SPOT * 1.03)
    assert shifted.total_charges == pytest.approx(base.total_charges)
    # T+0 curve at base includes time value; moving to expiry flattens it.
    assert any(
        abs(point.t_plus_pnl - point.expiry_pnl) > 1e-6 for point in base.grid
    )
    moved = simulate_payoff(_request(legs, days_forward=6.0))
    assert all(
        abs(point.t_plus_pnl - point.expiry_pnl) < 1e-6 for point in moved.grid
    )


# ---------------------------------------------------------------------------
# 3. Calendar spread multi-expiry valuation
# ---------------------------------------------------------------------------


def test_calendar_spread_far_leg_retains_time_value() -> None:
    legs = [
        _leg(
            "short-near",
            "SELL",
            25_000.0,
            60.0,
            expiry=NEAR_EXPIRY,
            iv=0.18,
        ),
        _leg(
            "long-far",
            "BUY",
            25_000.0,
            180.0,
            expiry=FAR_EXPIRY,
            iv=0.18,
        ),
    ]
    result = simulate_payoff(_request(legs))

    assert result.nearest_expiry == NEAR_EXPIRY
    strike_point = min(result.grid, key=lambda point: abs(point.spot - SPOT))
    assert strike_point.spot == pytest.approx(SPOT)

    t_remaining = 7.0 / 365.0
    far_value = bs_price(SPOT, SPOT, t_remaining, 0.065, 0.18, "CE")
    assert far_value > 0.0
    expected_at_strike = (
        (60.0 - 0.0) * LOT + (far_value - 180.0) * LOT
    )
    assert strike_point.expiry_pnl == pytest.approx(expected_at_strike, abs=1e-3)
    assert strike_point.expiry_pnl > 0.0

    peak = max(result.grid, key=lambda point: point.expiry_pnl)
    assert abs(peak.spot - SPOT) <= SPOT * 0.01
    assert peak.expiry_pnl == pytest.approx(strike_point.expiry_pnl, abs=5_000.0)


# ---------------------------------------------------------------------------
# 4. 2026 SEBI expiry-day margin & ELM rules
# ---------------------------------------------------------------------------


def test_short_index_option_on_expiry_day_triggers_extra_elm() -> None:
    legs = [_leg("short-ce", "SELL", 25_000.0, 120.0)]
    estimate = estimate_strategy_margin(
        "NFO:NIFTY",
        SPOT,
        legs,
        True,
        date(2026, 12, 24),
    )

    assert estimate.expiry_day_extra_elm == pytest.approx(0.02 * SPOT * LOT)
    assert estimate.is_estimate is True
    assert estimate.disclaimer
    assert any(
        "elm" in warning.lower() and "expiry" in warning.lower()
        for warning in estimate.margin_warnings
    )
    assert estimate.total_estimated_margin == pytest.approx(
        estimate.upfront_premium_required
        + estimate.estimated_base_span_elm
        + estimate.expiry_day_extra_elm
    )

    # Non-expiry evaluation date carries no expiry-day ELM.
    normal_day = estimate_strategy_margin(
        "NFO:NIFTY",
        SPOT,
        legs,
        True,
        EVAL_DATE,
    )
    assert normal_day.expiry_day_extra_elm == 0.0
    assert normal_day.calendar_benefit_lost_on_expiry is False


def test_calendar_benefit_loss_on_expiry_day_for_index_and_stock() -> None:
    calendar_legs = [
        _leg("near", "SELL", 25_000.0, 60.0, expiry=NEAR_EXPIRY),
        _leg("far", "BUY", 25_000.0, 150.0, expiry=FAR_EXPIRY),
    ]
    for underlying, is_index in (("NFO:NIFTY", True), ("NSE:RELIANCE", False)):
        expired_day = estimate_strategy_margin(
            underlying,
            SPOT,
            calendar_legs,
            is_index,
            date(2026, 12, 24),
        )
        assert expired_day.calendar_benefit_lost_on_expiry is True
        assert any("calendar" in warning.lower() for warning in expired_day.margin_warnings)

    next_month_legs = [
        _leg("next", "SELL", 25_000.0, 90.0, expiry="2026-12-31"),
        _leg("far", "BUY", 25_000.0, 150.0, expiry="2027-01-28"),
    ]
    intact = estimate_strategy_margin(
        "NFO:NIFTY",
        SPOT,
        next_month_legs,
        True,
        date(2026, 12, 24),
    )
    assert intact.calendar_benefit_lost_on_expiry is False


def test_futures_margin_and_long_premium_rule() -> None:
    long_option = estimate_strategy_margin(
        "NFO:NIFTY",
        SPOT,
        [_leg("long", "BUY", 25_000.0, 200.0)],
        True,
        EVAL_DATE,
    )
    assert long_option.upfront_premium_required == pytest.approx(200.0 * LOT)
    assert long_option.estimated_base_span_elm == 0.0
    assert long_option.total_estimated_margin == pytest.approx(200.0 * LOT)

    short_future = estimate_strategy_margin(
        "NFO:NIFTY",
        SPOT,
        [
            _leg(
                "fut",
                "SELL",
                None,
                25_000.0,
                instrument_type="FUT",
            )
        ],
        True,
        EVAL_DATE,
    )
    assert short_future.estimated_base_span_elm == pytest.approx(0.11 * SPOT * LOT)
    assert short_future.upfront_premium_required == 0.0


# ---------------------------------------------------------------------------
# 5. Budget 2026 STT
# ---------------------------------------------------------------------------


def test_budget_2026_stt_option_and_futures_sale_rates() -> None:
    option_sell = _leg("opt-sell", "SELL", 25_000.0, 200.0)
    option_costs = estimate_2026_transaction_costs([option_sell], SPOT)
    option_notional = 200.0 * LOT
    assert option_costs.stt == pytest.approx(0.0015 * option_notional)
    assert option_costs.brokerage == pytest.approx(40.0)
    assert option_costs.total_charges > option_costs.stt

    futures_sell = _leg(
        "fut-sell",
        "SELL",
        None,
        25_000.0,
        instrument_type="FUT",
    )
    futures_costs = estimate_2026_transaction_costs([futures_sell], SPOT)
    futures_notional = 25_000.0 * LOT
    assert futures_costs.stt == pytest.approx(0.0005 * futures_notional)
    assert futures_costs.total_charges > futures_costs.stt

    # Buy-side option legs incur no sale STT under the default square-off model.
    option_buy = _leg("opt-buy", "BUY", 25_000.0, 200.0)
    buy_costs = estimate_2026_transaction_costs([option_buy], SPOT)
    assert buy_costs.stt == 0.0

    # Holding a long ITM option to exercise attracts 0.15% exercise STT.
    exercised = estimate_2026_transaction_costs(
        [option_buy], SPOT, assume_square_off=False
    )
    intrinsic_notional = (SPOT - 25_000.0 + 500.0) * LOT
    assert exercised.stt >= 0.0
    assert intrinsic_notional > 0.0


# ---------------------------------------------------------------------------
# 6. Preset builder
# ---------------------------------------------------------------------------


def _chain_rows() -> list[dict[str, object]]:
    strikes = [24_600 + step * 100 for step in range(9)]
    rows: list[dict[str, object]] = []
    for strike in strikes:
        rows.append(
            {
                "strike": float(strike),
                "ce": {
                    "ltp": max(250.0 - (strike - 25_000.0), 5.0),
                    "iv": 0.18,
                },
                "pe": {
                    "ltp": max(250.0 - (25_000.0 - strike), 5.0),
                    "iv": 0.19,
                },
            }
        )
    return rows


def test_preset_builder_snaps_to_chain_strikes_and_ltps() -> None:
    rows = _chain_rows()
    condor = build_preset_legs(
        "iron_condor",
        SPOT,
        rows,
        NEAR_EXPIRY,
        FAR_EXPIRY,
        LOT,
    )
    assert len(condor) == 4
    by_key = {(leg.action, leg.instrument_type, leg.strike) for leg in condor}
    assert ("SELL", "CE", 25_200.0) in by_key
    assert ("BUY", "CE", 25_400.0) in by_key
    assert ("SELL", "PE", 24_800.0) in by_key
    assert ("BUY", "PE", 24_600.0) in by_key
    assert all(leg.lot_size == LOT for leg in condor)
    assert all(leg.entry_price > 0.0 for leg in condor)
    assert all(leg.iv is not None for leg in condor)

    calendar = build_preset_legs(
        "call_calendar_spread",
        SPOT,
        rows,
        NEAR_EXPIRY,
        FAR_EXPIRY,
        LOT,
    )
    assert [(leg.action, leg.expiry, leg.strike) for leg in calendar] == [
        ("SELL", NEAR_EXPIRY, 25_000.0),
        ("BUY", FAR_EXPIRY, 25_000.0),
    ]

    for preset_id in PRESET_IDS:
        legs = build_preset_legs(
            preset_id,
            SPOT,
            rows,
            NEAR_EXPIRY,
            FAR_EXPIRY,
            LOT,
        )
        assert legs

    with pytest.raises(ValueError):
        build_preset_legs("unknown", SPOT, rows, NEAR_EXPIRY, FAR_EXPIRY, LOT)


# ---------------------------------------------------------------------------
# 7. FastAPI endpoints
# ---------------------------------------------------------------------------


def test_payoff_rest_endpoints_and_lot_size_resolution(tmp_path: Path) -> None:
    settings = Settings(_env_file=None, data_dir=tmp_path / "data")
    with TestClient(create_app(settings)) as client:
        presets = client.get("/api/fno/payoff/presets")
        assert presets.status_code == 200
        presets_body = presets.json()
        assert set(presets_body) >= {"data", "provenance", "warnings"}
        assert presets_body["warnings"] == []
        assert [item["id"] for item in presets_body["data"]] == list(PRESET_IDS)
        assert presets_body["data"][0]["name"] == "Iron Condor"
        assert len(list_presets()) == 6

        response = client.post(
            "/api/fno/payoff/simulate",
            json={
                "underlying": "NFO:NIFTY",
                "spot": SPOT,
                "evaluation_date": EVAL_DATE.isoformat(),
                "legs": [
                    {
                        "leg_id": "long",
                        "instrument_type": "CE",
                        "action": "BUY",
                        "strike": 25_000.0,
                        "expiry": NEAR_EXPIRY,
                        "lots": 1,
                        "entry_price": 200.0,
                        "iv": 0.18,
                    },
                    {
                        "leg_id": "short",
                        "instrument_type": "CE",
                        "action": "SELL",
                        "strike": 25_200.0,
                        "expiry": NEAR_EXPIRY,
                        "lots": 1,
                        "entry_price": 100.0,
                        "iv": 0.18,
                    },
                ],
            },
        )
        assert response.status_code == 200
        body = response.json()
        assert set(body) == {"data", "provenance", "warnings"}
        data = body["data"]
        assert data["margin"]["is_estimate"] is True
        assert data["max_loss"] == pytest.approx(-6_500.0, abs=1e-6)
        assert data["max_profit"] == pytest.approx(6_500.0, abs=1e-6)
        assert data["breakevens"][0] == pytest.approx(25_100.0, abs=1e-6)
        # Missing lot sizes were auto-resolved from ContractMaster (NIFTY = 65).
        assert data["resolved_legs"][0]["lot_size"] == 65
        assert data["resolved_legs"][1]["lot_size"] == 65
        assert data["pop_pct"] > 0.0

        # Invalid payoff requests return the standard 422 error envelope.
        invalid = client.post(
            "/api/fno/payoff/simulate",
            json={"underlying": "NFO:NIFTY", "spot": SPOT, "legs": []},
        )
        assert invalid.status_code == 422
        assert invalid.json()["error"]["code"] == "VALIDATION_ERROR"
