"""Exchange-aware ScheduledEvents backed by market-hours.json & holiday calendars."""

from __future__ import annotations

import json
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from functools import lru_cache
from pathlib import Path
from typing import Any, Literal
from zoneinfo import ZoneInfo

_CONFIG_DIR = Path(__file__).resolve().parent.parent / "config"
_MARKET_HOURS_PATH = _CONFIG_DIR / "market-hours.json"

ScheduleRuleKind = Literal["market_open", "market_close", "mis_square_off", "daily"]


@lru_cache(maxsize=1)
def load_market_hours_config() -> dict[str, dict[str, Any]]:
    """Load cached exchange schedule metadata & holiday dates."""
    if not _MARKET_HOURS_PATH.is_file():
        return {}
    raw = json.loads(_MARKET_HOURS_PATH.read_text(encoding="utf-8"))
    exchanges = dict(raw.get("exchanges") or {})
    out: dict[str, dict[str, Any]] = {}
    for code, spec in exchanges.items():
        merged = dict(spec)
        holidays: set[str] = {str(d) for d in (spec.get("holidays") or [])}
        hfile = spec.get("holidays_file")
        if hfile:
            hpath = _CONFIG_DIR / str(hfile)
            if hpath.is_file():
                hdata = json.loads(hpath.read_text(encoding="utf-8"))
                for item in hdata.get("holidays") or []:
                    if isinstance(item, dict) and item.get("date"):
                        holidays.add(str(item["date"]))
        merged["holiday_dates"] = frozenset(holidays)
        out[code.upper()] = merged
    return out


def resolve_exchange_for_symbol(symbol: str, india_segment: str | None = None) -> str:
    """Resolve canonical exchange schedule code from symbol & optional segment."""
    if india_segment:
        seg = india_segment.strip().upper()
        if seg.startswith("NFO"):
            return "NFO"
        if seg.startswith("NSE") or seg.startswith("BSE"):
            return "NSE"
    sym = symbol.strip().upper()
    if sym.endswith(".NS") or sym.endswith(".BO") or sym.startswith("^NSE"):
        return "NSE"
    if any(tok in sym for tok in ("FUT", "CE", "PE")) and any(
        root in sym for root in ("NIFTY", "BANKNIFTY", "FINNIFTY", "RELIANCE", "TCS")
    ):
        return "NFO"
    if any(sym.endswith(suf) for suf in ("USDT", "USDC", "BUSD", "FDUSD")):
        return "CRYPTO_24X7"
    if "/" in sym and ("BTC" in sym or "ETH" in sym):
        return "CRYPTO_24X7"
    return "NYSE"


def _parse_hhmm(hhmm: str) -> tuple[int, int]:
    parts = hhmm.strip().split(":")
    return int(parts[0]), int(parts[1])


def is_trading_day(exchange: str, local_day: date) -> bool:
    """Return True when the exchange is open on local_day (non-weekend & non-holiday)."""
    cfg = load_market_hours_config().get(exchange.upper())
    if cfg is None:
        return True
    if cfg.get("continuous"):
        return True
    if local_day.weekday() not in (cfg.get("weekdays") or [0, 1, 2, 3, 4]):
        return False
    return local_day.isoformat() not in (cfg.get("holiday_dates") or frozenset())


def get_session_times(
    exchange: str,
    local_day: date,
) -> dict[str, datetime | None] | None:
    """Return timezone-aware open, close, and MIS square-off datetimes for local_day."""
    cfg = load_market_hours_config().get(exchange.upper())
    if cfg is None or not is_trading_day(exchange, local_day):
        return None
    tz = ZoneInfo(str(cfg.get("timezone", "UTC")))
    oh, om = _parse_hhmm(str(cfg.get("open", "00:00")))
    ch, cm = _parse_hhmm(str(cfg.get("close", "23:59")))
    open_dt = datetime(local_day.year, local_day.month, local_day.day, oh, om, tzinfo=tz)
    close_dt = datetime(local_day.year, local_day.month, local_day.day, ch, cm, tzinfo=tz)
    mis_raw = cfg.get("mis_square_off")
    mis_dt: datetime | None = None
    if mis_raw:
        mh, mm = _parse_hhmm(str(mis_raw))
        mis_dt = datetime(local_day.year, local_day.month, local_day.day, mh, mm, tzinfo=tz)
    return {"open": open_dt, "close": close_dt, "mis_square_off": mis_dt}


@dataclass
class ScheduledHook:
    hook_id: str
    rule: ScheduleRuleKind
    callback: Callable[[Any, Any], None]
    exchange: str
    offset_minutes: int = 0
    time_hhmm: str | None = None
    label: str = ""


class ScheduleRegistry:
    """Exchange-aware cron/session hook registry exposed as `context.schedule`."""

    def __init__(self, default_exchange: str = "CRYPTO_24X7") -> None:
        self.default_exchange = default_exchange.upper()
        self._hooks: list[ScheduledHook] = []
        self._fired_sessions: set[tuple[str, str]] = set()
        self._seq = 0

    @property
    def hooks(self) -> list[ScheduledHook]:
        return list(self._hooks)

    def on(
        self,
        rule: ScheduleRuleKind,
        callback: Callable[..., None],
        *,
        offset_minutes: int = 0,
        time_hhmm: str | None = None,
        exchange: str | None = None,
        label: str = "",
    ) -> str:
        """Register an exchange-aware session hook (e.g. market_open + 15m, 15:10 MIS)."""
        if rule == "daily" and not time_hhmm:
            raise ValueError("time_hhmm ('HH:MM') is required when rule='daily'.")
        self._seq += 1
        hook_id = f"sched_{self._seq}"
        target_ex = (exchange or self.default_exchange).upper()
        self._hooks.append(
            ScheduledHook(
                hook_id=hook_id,
                rule=rule,
                callback=callback,
                exchange=target_ex,
                offset_minutes=int(offset_minutes),
                time_hhmm=time_hhmm,
                label=label or f"{target_ex}:{rule}",
            )
        )
        return hook_id

    def on_market_open(
        self,
        callback: Callable[..., None],
        *,
        offset_minutes: int = 0,
        exchange: str | None = None,
    ) -> str:
        return self.on("market_open", callback, offset_minutes=offset_minutes, exchange=exchange)

    def on_market_close(
        self,
        callback: Callable[..., None],
        *,
        offset_minutes: int = 0,
        exchange: str | None = None,
    ) -> str:
        return self.on("market_close", callback, offset_minutes=offset_minutes, exchange=exchange)

    def on_mis_square_off(
        self,
        callback: Callable[..., None],
        *,
        exchange: str = "NFO",
    ) -> str:
        return self.on("mis_square_off", callback, exchange=exchange, label=f"{exchange}:MIS_1510")

    def _trigger_datetime_for(self, hook: ScheduledHook, local_day: date) -> datetime | None:
        cfg = load_market_hours_config().get(hook.exchange)
        if cfg is None or not is_trading_day(hook.exchange, local_day):
            return None
        tz = ZoneInfo(str(cfg.get("timezone", "UTC")))
        if hook.rule == "daily" and hook.time_hhmm:
            hh, mm = _parse_hhmm(hook.time_hhmm)
            base_dt = datetime(local_day.year, local_day.month, local_day.day, hh, mm, tzinfo=tz)
            return base_dt + timedelta(minutes=hook.offset_minutes)

        sessions = get_session_times(hook.exchange, local_day)
        if sessions is None:
            return None
        if hook.rule == "market_open":
            base = sessions["open"]
        elif hook.rule == "market_close":
            base = sessions["close"]
        else:
            base = sessions["mis_square_off"] or sessions["close"]
        if base is None:
            return None
        return base + timedelta(minutes=hook.offset_minutes)

    def evaluate_bar(self, utc_ts: int, context: Any, bar: Any) -> list[str]:
        """Fire eligible hooks once per exchange trading day when bar crosses trigger time."""
        if not self._hooks:
            return []
        fired: list[str] = []
        bar_utc = datetime.fromtimestamp(int(utc_ts), tz=UTC)
        configs = load_market_hours_config()
        for hook in self._hooks:
            cfg = configs.get(hook.exchange)
            tz_name = str(cfg.get("timezone", "UTC")) if cfg else "UTC"
            local_dt = bar_utc.astimezone(ZoneInfo(tz_name))
            local_day = local_dt.date()
            session_key = (hook.hook_id, local_day.isoformat())
            if session_key in self._fired_sessions:
                continue
            trig_dt = self._trigger_datetime_for(hook, local_day)
            if trig_dt is None:
                continue
            if local_dt >= trig_dt:
                self._fired_sessions.add(session_key)
                hook.callback(context, bar)
                fired.append(hook.label)
        return fired
