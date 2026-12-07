"""Institutional Data Availability & Quality Engine with strict Decimal arithmetic."""

from __future__ import annotations

import json
from collections.abc import Sequence
from datetime import UTC, datetime
from decimal import ROUND_HALF_UP, Decimal
from typing import Any

from ..execution.reconciler import to_decimal

_ZERO = Decimal("0")
_ONE = Decimal("1")
_HUNDRED = Decimal("100")
_Q2 = Decimal("0.01")
_OUTLIER_Z_THRESHOLD = Decimal("15")

TIMEFRAME_SECONDS: dict[str, int] = {
    "1m": 60,
    "5m": 300,
    "15m": 900,
    "1h": 3600,
    "4h": 14400,
    "1d": 86400,
}


def _json_num(val: Decimal, *, places: Decimal = _Q2) -> int | float:
    return json.loads(str(val.quantize(places, rounding=ROUND_HALF_UP)))  # type: ignore[no-any-return]


def _bar_val(bar: Any, field: str, default: str = "0") -> Decimal:
    raw = bar.get(field) if isinstance(bar, dict) else getattr(bar, field, default)
    return to_decimal(raw, default=Decimal(default))


def _bar_ts(bar: Any) -> int:
    raw = bar.get("timestamp") if isinstance(bar, dict) else getattr(bar, "timestamp", 0)
    return int(to_decimal(raw, default=_ZERO))


def evaluate_bars_quality(
    *,
    bars: Sequence[Any],
    timeframe: str = "1h",
    now_utc: datetime | None = None,
    stale_multiplier: int = 6,
    is_historical: bool = False,
) -> dict[str, Any]:
    """Inspect OHLCV bars for coverage, gaps, zero-vol bars, >15sigma spikes & staleness."""
    ordered = sorted(bars, key=_bar_ts)
    if not ordered:
        return {
            "coverage_pct": 0.0,
            "missing_bars_count": 0,
            "gap_intervals": [],
            "zero_volume_bars": 0,
            "outlier_spikes_count": 0,
            "outlier_timestamps": [],
            "staleness_seconds": 0,
            "last_updated_utc": None,
            "quality_badge": "STALE",
        }

    step_sec = TIMEFRAME_SECONDS.get(timeframe, 3600)
    gap_intervals: list[dict[str, int]] = []
    missing_bars_count = 0
    zero_volume_bars = 0
    returns: list[tuple[int, Decimal]] = []

    for idx, bar in enumerate(ordered):
        ts = _bar_ts(bar)
        vol = _bar_val(bar, "volume", "0")
        if vol <= _ZERO:
            zero_volume_bars += 1
        if idx > 0:
            prev_bar = ordered[idx - 1]
            prev_ts = _bar_ts(prev_bar)
            delta_sec = ts - prev_ts
            if delta_sec > int(step_sec * 1.5):
                missed = max(1, (delta_sec // step_sec) - 1)
                missing_bars_count += missed
                gap_intervals.append({"start": prev_ts, "end": ts, "missing_bars": missed})
            prev_close = _bar_val(prev_bar, "close", "0")
            cur_close = _bar_val(bar, "close", "0")
            if prev_close > _ZERO:
                returns.append((ts, (cur_close - prev_close) / prev_close))

    observed = len(ordered)
    expected = max(observed, observed + missing_bars_count)
    coverage = (Decimal(observed) / Decimal(expected)) * _HUNDRED if expected > 0 else _HUNDRED

    # Flag >15sigma outlier spikes using median baseline so the spike itself doesn't hide in sigma
    outlier_timestamps: list[int] = []
    if len(returns) >= 4:
        abs_sorted = sorted(abs(r) for _, r in returns)
        mid = len(abs_sorted) // 2
        median_abs = abs_sorted[mid]
        baseline_devs = [
            abs(r)
            for _, r in returns
            if median_abs == _ZERO or abs(r) <= median_abs * Decimal("10")
        ]
        sample = baseline_devs if len(baseline_devs) >= 3 else [abs(r) for _, r in returns[:-1]]
        mean_abs = sum(sample, _ZERO) / Decimal(len(sample)) if sample else Decimal("0.005")
        sq = sum(((v - mean_abs) ** 2 for v in sample), _ZERO)
        sigma = (
            (sq / Decimal(max(1, len(sample) - 1))).sqrt()
            if len(sample) >= 2
            else Decimal("0.005")
        )
        effective_sigma = max(sigma, mean_abs, Decimal("0.001"))
        for ts, ret in returns:
            z = abs(ret) / effective_sigma
            if z > _OUTLIER_Z_THRESHOLD:
                outlier_timestamps.append(ts)

    last_ts = _bar_ts(ordered[-1])
    last_dt = datetime.fromtimestamp(last_ts, tz=UTC)
    ref_now = now_utc or datetime.now(UTC)
    staleness_seconds = max(0, int((ref_now - last_dt).total_seconds()))

    if not is_historical and staleness_seconds > step_sec * stale_multiplier:
        badge = "STALE"
    elif (
        coverage < Decimal("98.0")
        or missing_bars_count > 0
        or len(outlier_timestamps) > 0
    ):
        badge = "GAPS DETECTED"
    elif (
        coverage >= Decimal("99.8")
        and missing_bars_count == 0
        and len(outlier_timestamps) == 0
        and zero_volume_bars == 0
    ):
        badge = "INSTITUTIONAL A+"
    else:
        badge = "VERIFIED"

    return {
        "coverage_pct": _json_num(coverage, places=_Q2),
        "missing_bars_count": missing_bars_count,
        "gap_intervals": gap_intervals[:25],
        "zero_volume_bars": zero_volume_bars,
        "outlier_spikes_count": len(outlier_timestamps),
        "outlier_timestamps": outlier_timestamps[:25],
        "staleness_seconds": staleness_seconds,
        "last_updated_utc": last_dt.isoformat(),
        "quality_badge": badge,
    }
