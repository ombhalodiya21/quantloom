"""Quantitative realism modules including India statutory charges (April 2026)."""

from .india_charges import (
    SUPPORTED_INDIA_SEGMENTS,
    IndiaChargeBreakdown,
    calculate_india_charges,
)

__all__ = [
    "IndiaChargeBreakdown",
    "SUPPORTED_INDIA_SEGMENTS",
    "calculate_india_charges",
]
