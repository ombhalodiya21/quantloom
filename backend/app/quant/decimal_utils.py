"""Shared exact Decimal conversion and JSON-safe scalar serialization utilities."""

from __future__ import annotations

import json
import math
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation
from typing import Any

ZERO = Decimal("0")
ONE = Decimal("1")
HUNDRED = Decimal("100")
BPS_DIV = Decimal("10000")
Q2 = Decimal("0.01")
Q3 = Decimal("0.001")
Q4 = Decimal("0.0001")
Q6 = Decimal("0.000001")
Q8 = Decimal("0.00000001")
Q10 = Decimal("0.0000000001")


def dec(value: Any, *, default: Decimal = ZERO) -> Decimal:
    """Convert numeric values safely into arbitrary-precision Decimal without float drift."""
    if value is None:
        return default
    if isinstance(value, Decimal):
        return value if value.is_finite() else default
    if isinstance(value, float) and not math.isfinite(value):
        return default
    try:
        parsed = Decimal(str(value).strip())
    except (InvalidOperation, ValueError):
        return default
    return parsed if parsed.is_finite() else default


def json_num(value: Decimal, *, places: Decimal = Q4) -> int | float:
    """Convert quantized Decimal to a clean JSON scalar without calling float()."""
    if not value.is_finite():
        return 0
    return json.loads(str(value.quantize(places, rounding=ROUND_HALF_UP)))  # type: ignore[no-any-return]


def dec_sqrt(value: Decimal, *, default: Decimal = ZERO) -> Decimal:
    """Compute exact Decimal square root for non-negative finite values."""
    if not value.is_finite() or value <= ZERO:
        return default
    return value.sqrt()
