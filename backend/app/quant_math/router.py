"""FastAPI endpoints for SciPy Deflated Sharpe Ratio & Black-Scholes options analytics."""

from __future__ import annotations

from typing import Literal

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from .black_scholes import (
    BlackScholesResult,
    ImpliedVolatilityResult,
    compute_black_scholes_greeks,
    solve_implied_volatility,
)
from .dsr import DeflatedSharpeResult, compute_deflated_sharpe_ratio

router = APIRouter(prefix="/api/v1/quant", tags=["quant-math"])


class DsrCalculateRequest(BaseModel):
    returns: list[float] = Field(min_length=2, max_length=200_000)
    n_trials: int = Field(default=1, ge=1, le=100_000)
    trial_sharpe_variance: float | None = Field(default=None, ge=0.0)
    periods_per_year: float = Field(default=252.0, gt=0.0, le=1_000_000.0)


class OptionsGreeksRequest(BaseModel):
    option_type: Literal["call", "put"] = "call"
    spot: float = Field(gt=0.0)
    strike: float = Field(gt=0.0)
    rate: float = Field(default=0.05, ge=-0.5, le=2.0)
    dividend_yield: float = Field(default=0.0, ge=0.0, le=1.0)
    volatility: float = Field(gt=0.0, le=10.0)
    days_to_expiry: float | None = Field(default=None, ge=0.0, le=36500.0)
    time_to_expiry_years: float | None = Field(default=None, ge=0.0, le=100.0)


class OptionsIvRequest(BaseModel):
    option_type: Literal["call", "put"] = "call"
    market_price: float = Field(ge=0.0)
    spot: float = Field(gt=0.0)
    strike: float = Field(gt=0.0)
    rate: float = Field(default=0.05, ge=-0.5, le=2.0)
    dividend_yield: float = Field(default=0.0, ge=0.0, le=1.0)
    days_to_expiry: float | None = Field(default=None, ge=0.0, le=36500.0)
    time_to_expiry_years: float | None = Field(default=None, ge=0.0, le=100.0)


@router.post("/dsr", response_model=DeflatedSharpeResult)
def calculate_dsr(payload: DsrCalculateRequest) -> DeflatedSharpeResult:
    try:
        return compute_deflated_sharpe_ratio(
            payload.returns,
            n_trials=payload.n_trials,
            trial_sharpe_variance=payload.trial_sharpe_variance,
            periods_per_year=payload.periods_per_year,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/options/greeks", response_model=BlackScholesResult)
def calculate_options_greeks(payload: OptionsGreeksRequest) -> BlackScholesResult:
    try:
        return compute_black_scholes_greeks(
            spot=payload.spot,
            strike=payload.strike,
            rate=payload.rate,
            volatility=payload.volatility,
            days_to_expiry=payload.days_to_expiry,
            time_to_expiry_years=payload.time_to_expiry_years,
            option_type=payload.option_type,
            dividend_yield=payload.dividend_yield,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/options/iv", response_model=ImpliedVolatilityResult)
def calculate_options_iv(payload: OptionsIvRequest) -> ImpliedVolatilityResult:
    try:
        return solve_implied_volatility(
            market_price=payload.market_price,
            spot=payload.spot,
            strike=payload.strike,
            rate=payload.rate,
            days_to_expiry=payload.days_to_expiry,
            time_to_expiry_years=payload.time_to_expiry_years,
            option_type=payload.option_type,
            dividend_yield=payload.dividend_yield,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
