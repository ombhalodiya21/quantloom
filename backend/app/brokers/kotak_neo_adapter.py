"""Kotak Neo adapter with SEBI April 2026 compliance, Scrip Master, and freeze-qty slicing."""

from __future__ import annotations

import asyncio
import contextlib
import json
import logging
import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from decimal import ROUND_FLOOR, Decimal
from pathlib import Path
from typing import Any, Literal
from zoneinfo import ZoneInfo

import httpx
import pyotp

from ..schemas import OrderBookLevel, OrderBookSnapshot
from .base import (
    BaseBroker,
    BrokerAuthError,
    BrokerBalance,
    BrokerError,
    BrokerHealth,
    BrokerOrderModifyRequest,
    BrokerOrderRequest,
    BrokerOrderResult,
    BrokerPosition,
    RateLimitExceededError,
    StaticIpMismatchError,
)

logger = logging.getLogger("quantloom.brokers.kotak_neo")

IST_ZONE = ZoneInfo("Asia/Kolkata")
SUPPORTED_KOTAK_PRODUCTS = {"CNC", "MIS", "NRML"}
SUPPORTED_KOTAK_ORDER_TYPES = {"L", "MKT", "SL", "SL-M"}
SUPPORTED_SCRIP_SEGMENTS = {"NSE_CM", "BSE_CM", "NSE_FO", "BSE_FO"}

_ORDER_TYPE_ALIAS = {
    "LIMIT": "L",
    "L": "L",
    "MARKET": "MKT",
    "MKT": "MKT",
    "STOP_LOSS": "SL",
    "SL": "SL",
    "SL-M": "SL-M",
    "STOP_LOSS_MARKET": "SL-M",
}


@dataclass(frozen=True, slots=True)
class ScripMasterEntry:
    """Daily Kotak Neo Scrip Master contract specification in exact Decimal precision."""

    segment: str
    p_symbol: str
    p_trd_symbol: str
    lot_size: Decimal
    tick_size: Decimal
    expiry: str | None = None
    freeze_qty: Decimal = Decimal("0")


def load_nse_holidays_2026(path: Path | None = None) -> set[str]:
    """Load 2026 NSE holiday ISO dates (YYYY-MM-DD)."""
    target = path or (Path(__file__).resolve().parents[1] / "config" / "nse_holidays_2026.json")
    if not target.exists():
        return set()
    try:
        data = json.loads(target.read_text(encoding="utf-8"))
        return {
            str(item.get("date", "")).strip()
            for item in data.get("holidays", [])
            if isinstance(item, dict) and item.get("date")
        }
    except Exception as exc:
        logger.warning("Failed loading NSE holidays file %s: %s", target, exc)
        return set()


def _normalize_segment_key(segment: str) -> str:
    clean = segment.strip().upper().replace("-", "_")
    aliases = {
        "NSE_EQ": "NSE_CM",
        "BSE_EQ": "BSE_CM",
        "NFO": "NSE_FO",
        "BFO": "BSE_FO",
    }
    return aliases.get(clean, clean)


def _quantize_floor(value: Decimal, step: Decimal) -> Decimal:
    if step <= 0:
        return value
    return (value / step).to_integral_value(rounding=ROUND_FLOOR) * step


class TokenBucketRateLimiter:
    """Async token-bucket rate limiter keeping order traffic strictly below 10 orders/sec."""

    def __init__(self, rate_per_sec: float = 8.0, capacity: int = 8) -> None:
        if rate_per_sec >= 10.0:
            raise ValueError("SEBI/Kotak rate limiter must remain strictly below 10 orders/second.")
        self.rate_per_sec = float(rate_per_sec)
        self.capacity = float(capacity)
        self._tokens = float(capacity)
        self._last_refill = time.monotonic()
        self._lock = asyncio.Lock()

    async def acquire(self, *, fail_fast: bool = False) -> None:
        while True:
            async with self._lock:
                now = time.monotonic()
                elapsed = max(0.0, now - self._last_refill)
                self._tokens = min(self.capacity, self._tokens + elapsed * self.rate_per_sec)
                self._last_refill = now
                if self._tokens >= 1.0:
                    self._tokens -= 1.0
                    return
                wait_seconds = (1.0 - self._tokens) / self.rate_per_sec

            if fail_fast:
                raise RateLimitExceededError(
                    f"Kotak Neo order rate limit exceeded (>= {self.rate_per_sec:.1f}/s cap)."
                )
            await asyncio.sleep(wait_seconds)


class KotakNeoBroker(BaseBroker):
    """Kotak Neo Trade API v3+ adapter with daily IST TOTP lifecycle & SEBI Apr 2026 rules."""

    broker_id = "kotak_neo"
    display_name = "Kotak Neo (India NSE / BSE / NFO)"
    supported_asset_classes = ("IN_EQUITY", "IN_FNO")

    def __init__(
        self,
        *,
        consumer_key: str = "",
        access_token: str = "",
        mobile_number: str = "",
        ucc: str = "",
        totp_secret: str = "",
        totp_code: str = "",
        mpin: str = "",
        whitelisted_static_ip: str = "",
        public_ip_lookup_url: str = "https://api.ipify.org?format=json",
        environment: str = "prod",
        rate_limit_per_sec: float = 8.0,
        fail_fast_rate_limit: bool = False,
        algo_id: str = "QL-ALGO-01",
        mpp_pct: float = 1.5,
        allow_unprotected_market: bool = False,
        enforce_market_hours: bool = False,
        mis_square_off_hhmm: str = "15:10",
        static_ip_recheck_seconds: float = 300.0,
        sdk_client: Any | None = None,
    ) -> None:
        self.consumer_key = consumer_key.strip()
        self.access_token = access_token.strip()
        self.mobile_number = mobile_number.strip()
        self.ucc = ucc.strip()
        self.totp_secret = totp_secret.strip()
        self.totp_code = totp_code.strip()
        self.mpin = mpin.strip()
        self.whitelisted_static_ip = whitelisted_static_ip.strip()
        self.public_ip_lookup_url = public_ip_lookup_url
        self.environment = environment
        self.fail_fast_rate_limit = fail_fast_rate_limit
        self.rate_limit_per_sec = float(rate_limit_per_sec)
        self.algo_id = algo_id.strip() or "QL-ALGO-01"
        self.mpp_pct = Decimal(str(mpp_pct))
        self.allow_unprotected_market = allow_unprotected_market
        self.enforce_market_hours = enforce_market_hours
        self.mis_square_off_hhmm = mis_square_off_hhmm.strip() or "15:10"
        self.static_ip_recheck_seconds = float(static_ip_recheck_seconds)
        self._rate_limiter = TokenBucketRateLimiter(
            rate_per_sec=rate_limit_per_sec,
            capacity=max(1, int(rate_limit_per_sec)),
        )
        self._segment_limiters: dict[str, TokenBucketRateLimiter] = {}
        self._client = sdk_client
        self._connected = False
        self.session_state: str = "UNAUTHENTICATED"
        self.session_ist_date: str | None = None
        self.last_auth_at: datetime | None = None
        self._verified_public_ip: str | None = None
        self._verified_ip_mono: float = 0.0
        self._sfeed_stop: asyncio.Event | None = None
        self._sfeed_task: asyncio.Task[None] | None = None
        self._scrip_master: dict[tuple[str, str], ScripMasterEntry] = {}
        self._scrip_master_ist_date: str | None = None
        self._nse_holidays = load_nse_holidays_2026()
        self._session_expired_callbacks: list[Callable[[str], Awaitable[Any]]] = []

    def register_session_expired_callback(self, cb: Callable[[str], Awaitable[Any]]) -> None:
        if cb not in self._session_expired_callbacks:
            self._session_expired_callbacks.append(cb)

    def _get_segment_limiter(self, segment: str) -> TokenBucketRateLimiter:
        seg = _normalize_segment_key(segment)
        limiter = self._segment_limiters.get(seg)
        if limiter is None:
            limiter = TokenBucketRateLimiter(
                rate_per_sec=self.rate_limit_per_sec,
                capacity=max(1, int(self.rate_limit_per_sec)),
            )
            self._segment_limiters[seg] = limiter
        return limiter

    def _today_ist_str(self, now_ist: datetime | None = None) -> str:
        dt = (now_ist or datetime.now(IST_ZONE)).astimezone(IST_ZONE)
        return dt.date().isoformat()

    def _build_sdk_client(self) -> Any:
        if self._client is not None:
            return self._client
        try:
            from neo_api_client import NeoAPI
        except ImportError as exc:
            raise BrokerError(
                "kotakneoapi (neo_api_client) is not installed in this environment."
            ) from exc

        if not self.consumer_key:
            raise BrokerAuthError("Kotak Neo consumer_key is required.")
        self._client = NeoAPI(
            consumer_key=self.consumer_key,
            environment=self.environment,
            access_token=self.access_token or None,
        )
        return self._client

    async def fetch_outbound_public_ip(self) -> str:
        """Detect the server's outbound public IPv4 address for SEBI static IP compliance."""
        async with httpx.AsyncClient(timeout=8.0) as client:
            resp = await client.get(self.public_ip_lookup_url)
        if resp.status_code >= 400:
            raise BrokerError(
                f"Unable to verify outbound static IP ({resp.status_code}): {resp.text}"
            )
        ip_addr = str(resp.json().get("ip", "")).strip()
        if not ip_addr:
            raise BrokerError("Public IP lookup returned an empty IPv4 address.")
        return ip_addr

    async def verify_static_ip(self, *, force: bool = False) -> str:
        """Enforce SEBI 2026 retail algo static IP whitelisting before live execution."""
        if not self.whitelisted_static_ip:
            raise StaticIpMismatchError(
                "SEBI 2026 static IP pre-flight check failed: whitelisted_static_ip is not set."
            )
        now_mono = time.monotonic()
        if (
            not force
            and self._verified_public_ip == self.whitelisted_static_ip
            and (now_mono - self._verified_ip_mono) < self.static_ip_recheck_seconds
        ):
            return self._verified_public_ip

        outbound_ip = await self.fetch_outbound_public_ip()
        if outbound_ip != self.whitelisted_static_ip:
            self.session_state = "ERROR"
            raise StaticIpMismatchError(
                f"Static IP mismatch: server outbound IP {outbound_ip} "
                f"does not match whitelisted IP {self.whitelisted_static_ip}."
            )
        self._verified_public_ip = outbound_ip
        self._verified_ip_mono = now_mono
        return outbound_ip

    def resolve_totp_code(self, override_totp: str = "") -> str:
        code = (override_totp or self.totp_code).strip()
        if code:
            return code
        if self.totp_secret:
            return pyotp.TOTP(self.totp_secret).now()
        raise BrokerAuthError("Provide either totp_secret or a 6-digit totp_code.")

    async def _trigger_session_expired(self, reason: str) -> None:
        self.session_state = "EXPIRED_NEEDS_TOTP"
        self._connected = False
        for cb in self._session_expired_callbacks:
            try:
                await cb(reason)
            except Exception as exc:
                logger.warning("Kotak session expiry callback failed: %s", exc)

    async def ensure_active_session(self, *, now_ist: datetime | None = None) -> None:
        today = self._today_ist_str(now_ist)
        if self.session_state != "ACTIVE" or self.session_ist_date != today:
            reason = (
                f"Kotak Neo IST daily session invalid (state={self.session_state}, "
                f"session_date={self.session_ist_date}, today_ist={today}). "
                "Re-authenticate with TOTP+MPIN."
            )
            await self._trigger_session_expired(reason)
            raise BrokerAuthError(f"[SESSION_EXPIRED] {reason}")

    def _looks_like_session_error(self, payload_or_exc: Any) -> bool:
        txt = str(payload_or_exc).lower()
        return any(
            marker in txt
            for marker in ("401", "invalid jwt", "session expired", "token expired", "unauthorized")
        )

    async def connect(self, *, totp_code: str = "", mpin: str = "") -> BrokerHealth:
        start = time.perf_counter()
        outbound_ip = await self.verify_static_ip(force=True)
        client = self._build_sdk_client()

        use_mpin = (mpin or self.mpin).strip()
        if not use_mpin:
            self.session_state = "ERROR"
            raise BrokerAuthError("Kotak Neo MPIN is required for daily session activation.")
        if not self.mobile_number and not self.ucc:
            self.session_state = "ERROR"
            raise BrokerAuthError("Kotak Neo mobile_number or ucc is required for TOTP login.")

        resolved_totp = self.resolve_totp_code(totp_code)
        login_resp = await asyncio.to_thread(
            client.totp_login,
            mobile_number=self.mobile_number or None,
            ucc=self.ucc or None,
            totp=resolved_totp,
        )
        if isinstance(login_resp, dict) and login_resp.get("error"):
            self.session_state = "EXPIRED_NEEDS_TOTP"
            raise BrokerAuthError(f"Kotak Neo TOTP login failed: {login_resp['error']}")

        validate_resp = await asyncio.to_thread(client.totp_validate, mpin=use_mpin)
        if isinstance(validate_resp, dict) and validate_resp.get("error"):
            self.session_state = "EXPIRED_NEEDS_TOTP"
            raise BrokerAuthError(f"Kotak Neo MPIN validation failed: {validate_resp['error']}")

        now_utc = datetime.now(UTC)
        self._connected = True
        self.session_state = "ACTIVE"
        self.session_ist_date = self._today_ist_str()
        self.last_auth_at = now_utc
        latency = round((time.perf_counter() - start) * 1000.0, 2)
        return BrokerHealth(
            broker=self.broker_id,
            connected=True,
            environment=self.environment,
            latency_ms=latency,
            static_ip_verified=True,
            public_ip=outbound_ip,
            message=(
                f"Kotak Neo ACTIVE ({self.session_ist_date} IST, "
                f"algo={self.algo_id}, IP={outbound_ip})."
            ),
            checked_at=now_utc,
        )

    async def reauth(self, *, totp_code: str = "", mpin: str = "") -> BrokerHealth:
        """Daily operator re-authentication entrypoint without container restart."""
        return await self.connect(totp_code=totp_code, mpin=mpin)

    def register_scrip_master_entries(self, entries: list[ScripMasterEntry]) -> int:
        """Populate daily Scrip Master contract entries (NSE_CM, BSE_CM, NSE_FO, BSE_FO)."""
        for item in entries:
            seg = _normalize_segment_key(item.segment)
            self._scrip_master[(seg, item.p_trd_symbol.strip().upper())] = item
            self._scrip_master[(seg, item.p_symbol.strip().upper())] = item
        self._scrip_master_ist_date = self._today_ist_str()
        return len(entries)

    async def load_scrip_master(self, segment: str = "nse_cm") -> int:
        """Fetch daily Scrip Master metadata from Kotak Neo SDK for a segment."""
        norm_seg = _normalize_segment_key(segment)
        if norm_seg not in SUPPORTED_SCRIP_SEGMENTS:
            raise BrokerError(f"Unsupported Kotak Scrip Master segment '{segment}'.")
        client = self._build_sdk_client()
        scrip_fn = getattr(client, "scrip_master", None)
        if not callable(scrip_fn):
            return 0
        raw = await asyncio.to_thread(scrip_fn, exchange_segment=norm_seg.lower())
        if not isinstance(raw, list):
            return 0
        parsed: list[ScripMasterEntry] = []
        for row in raw:
            if not isinstance(row, dict):
                continue
            p_sym = str(row.get("pSymbol", "")).strip()
            p_trd = str(row.get("pTrdSymbol", p_sym)).strip()
            if not p_sym and not p_trd:
                continue
            parsed.append(
                ScripMasterEntry(
                    segment=norm_seg,
                    p_symbol=p_sym or p_trd,
                    p_trd_symbol=p_trd or p_sym,
                    lot_size=Decimal(str(row.get("lLotSize") or row.get("lot_size") or "1")),
                    tick_size=Decimal(str(row.get("dTickSize") or row.get("tick_size") or "0.05")),
                    expiry=str(row.get("pExpiryDate") or "") or None,
                    freeze_qty=Decimal(str(row.get("lFreezeQty") or row.get("freeze_qty") or "0")),
                )
            )
        return self.register_scrip_master_entries(parsed)

    def lookup_scrip(self, symbol: str, segment: str) -> ScripMasterEntry | None:
        seg = _normalize_segment_key(segment)
        return self._scrip_master.get((seg, symbol.strip().upper()))

    def check_market_schedule(
        self,
        *,
        product: str,
        now_ist: datetime | None = None,
    ) -> None:
        """Enforce IST 09:15-15:25 hours, 2026 NSE holidays, and MIS square-off cutoff."""
        if not self.enforce_market_hours:
            return
        current = (now_ist or datetime.now(IST_ZONE)).astimezone(IST_ZONE)
        iso_day = current.date().isoformat()
        if iso_day in self._nse_holidays:
            raise BrokerError(f"[MARKET_HOLIDAY] NSE trading closed on {iso_day} (2026 holiday).")
        if current.weekday() >= 5:
            raise BrokerError("[MARKET_CLOSED] NSE/BSE closed on weekend.")
        hhmm = current.hour * 100 + current.minute
        if hhmm < 915 or hhmm > 1525:
            raise BrokerError(
                "[MARKET_HOURS] Order rejected outside 09:15-15:25 IST "
                f"(now {current.strftime('%H:%M')} IST)."
            )
        if product.strip().upper() == "MIS":
            sq_parts = self.mis_square_off_hhmm.split(":")
            sq_hhmm = int(sq_parts[0]) * 100 + int(sq_parts[1])
            if hhmm >= sq_hhmm:
                raise BrokerError(
                    f"[MIS_CUTOFF] New MIS orders blocked after {self.mis_square_off_hhmm} IST."
                )

    def apply_market_price_protection(
        self,
        *,
        order: BrokerOrderRequest,
        kotak_type: str,
        tick_size: Decimal,
        reference_price: Decimal | None = None,
    ) -> tuple[str, Decimal | None]:
        """SEBI Apr 2026 Market Price Protection: convert MKT -> collared L when ref is known."""
        if kotak_type != "MKT":
            if order.price is None:
                return kotak_type, None
            q_px = _quantize_floor(Decimal(str(order.price)), tick_size)
            return kotak_type, q_px

        mpp = Decimal(str(order.mpp_pct)) if order.mpp_pct is not None else self.mpp_pct
        if mpp <= 0:
            if self.allow_unprotected_market:
                return "MKT", None
            raise BrokerError(
                "[MPP_REQUIRED] SEBI April 2026 requires Market Price Protection "
                "(mpp_pct > 0) for market orders."
            )
        ref = reference_price or (
            Decimal(str(order.reference_price)) if order.reference_price is not None else None
        )
        if ref is None or ref <= 0:
            if self.allow_unprotected_market:
                return "MKT", None
            raise BrokerError(
                "[MPP_REQUIRED] Cannot compute Market Price Protection collar "
                "without reference price."
            )
        multiplier = (
            Decimal("1") + (mpp / Decimal("100"))
            if order.side == "BUY"
            else Decimal("1") - (mpp / Decimal("100"))
        )
        collar_px = _quantize_floor(max(tick_size, ref * multiplier), tick_size)
        return "L", collar_px

    def slice_order_by_freeze_qty(
        self,
        *,
        qty: Decimal,
        lot_size: Decimal,
        freeze_qty: Decimal,
        base_client_order_id: str,
    ) -> list[tuple[Decimal, str]]:
        """Validate lot multiples and split F&O orders exceeding exchange freeze_qty."""
        if lot_size > 0 and (qty % lot_size) != 0:
            raise BrokerError(
                f"[LOT_SIZE] Order qty {qty} is not an exact multiple of lot_size {lot_size}."
            )
        if freeze_qty <= 0 or qty <= freeze_qty:
            return [(qty, base_client_order_id)]

        max_slice = _quantize_floor(freeze_qty, lot_size) if lot_size > 0 else freeze_qty
        if max_slice <= 0:
            return [(qty, base_client_order_id)]

        slices: list[tuple[Decimal, str]] = []
        remaining = qty
        idx = 1
        while remaining > 0:
            chunk = max_slice if remaining > max_slice else remaining
            slice_cid = f"{base_client_order_id[:28]}_{idx}"
            slices.append((chunk, slice_cid))
            remaining -= chunk
            idx += 1
        return slices

    async def disconnect(self) -> None:
        if self._sfeed_stop is not None:
            self._sfeed_stop.set()
        if self._sfeed_task is not None and not self._sfeed_task.done():
            self._sfeed_task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await self._sfeed_task
        self._sfeed_task = None
        if self._client is not None:
            logout_fn = getattr(self._client, "logout", None)
            if callable(logout_fn):
                await asyncio.to_thread(logout_fn)
        self._connected = False
        if self.session_state == "ACTIVE":
            self.session_state = "UNAUTHENTICATED"

    async def get_balances(self) -> list[BrokerBalance]:
        client = self._build_sdk_client()
        raw = await asyncio.to_thread(client.limits)
        if self._looks_like_session_error(raw):
            await self._trigger_session_expired(
                "Kotak Neo limits returned unauthorized/expired session."
            )
            raise BrokerAuthError("[SESSION_EXPIRED] Kotak Neo session expired.")
        data = raw.get("data", raw) if isinstance(raw, dict) else {}
        net_cash = float(
            data.get("Net", data.get("cash", data.get("AvailableMargin", 0.0))) or 0.0
        )
        utilized = float(data.get("MarginUsed", data.get("collateral", 0.0)) or 0.0)
        return [
            BrokerBalance(
                asset="INR",
                free=net_cash,
                locked=utilized,
                total=net_cash + utilized,
            )
        ]

    async def get_positions(self) -> list[BrokerPosition]:
        client = self._build_sdk_client()
        raw = await asyncio.to_thread(client.positions)
        if self._looks_like_session_error(raw):
            await self._trigger_session_expired(
                "Kotak Neo positions returned unauthorized/expired session."
            )
            raise BrokerAuthError("[SESSION_EXPIRED] Kotak Neo session expired.")
        rows = raw.get("data", []) if isinstance(raw, dict) else []
        positions: list[BrokerPosition] = []
        for row in rows:
            buy_qty = float(row.get("flBuyQty", row.get("buyQty", 0.0)) or 0.0)
            sell_qty = float(row.get("flSellQty", row.get("sellQty", 0.0)) or 0.0)
            net_qty = buy_qty - sell_qty
            if abs(net_qty) <= 1e-8:
                continue
            side: Literal["LONG", "SHORT"] = "LONG" if net_qty > 0 else "SHORT"
            if net_qty > 0 and buy_qty > 0:
                avg_px = float(row.get("buyAmt", 0.0) or 0.0) / buy_qty
            elif sell_qty > 0:
                avg_px = float(row.get("sellAmt", 0.0) or 0.0) / sell_qty
            else:
                avg_px = 0.0
            positions.append(
                BrokerPosition(
                    symbol=str(row.get("trdSym", row.get("sym", ""))),
                    side=side,
                    qty=abs(net_qty),
                    avg_entry_price=round(avg_px, 4),
                    unrealized_pnl=float(row.get("urPnl", 0.0) or 0.0),
                    product=str(row.get("prod", "MIS")),
                    exchange_segment=str(row.get("exSeg", "nse_cm")),
                )
            )
        return positions

    async def get_open_orders(self) -> list[BrokerOrderResult]:
        if self._client is None:
            return []
        report_fn = getattr(self._client, "order_report", None)
        if not callable(report_fn):
            return []
        raw = await asyncio.to_thread(report_fn)
        rows = raw.get("data", []) if isinstance(raw, dict) else []
        results: list[BrokerOrderResult] = []
        for row in rows:
            if not isinstance(row, dict):
                continue
            raw_status = str(row.get("ordSt", "")).lower()
            if raw_status not in {"open", "pending", "partially filled", "trigger pending"}:
                continue
            results.append(
                BrokerOrderResult(
                    broker=self.broker_id,
                    order_id=str(row.get("nOrdNo", "")),
                    client_order_id=row.get("guiOrdId") or row.get("tag"),
                    symbol=str(row.get("trdSym", "")),
                    side="BUY" if str(row.get("trnsTp", "B")).upper() == "B" else "SELL",
                    order_type=str(row.get("ordTp", "L")),
                    status="OPEN",
                    qty=float(row.get("qty", 0.0) or 0.0),
                    filled_qty=float(row.get("fldQty", 0.0) or 0.0),
                    raw=row,
                )
            )
        return results

    def _normalize_order_type(self, order_type: str) -> str:
        mapped = _ORDER_TYPE_ALIAS.get(order_type.strip().upper())
        if mapped is None or mapped not in SUPPORTED_KOTAK_ORDER_TYPES:
            raise BrokerError(
                f"Unsupported Kotak Neo order_type '{order_type}'. "
                f"Allowed: {sorted(SUPPORTED_KOTAK_ORDER_TYPES)}"
            )
        return mapped

    def _normalize_product(self, product: str) -> str:
        clean = product.strip().upper()
        if clean not in SUPPORTED_KOTAK_PRODUCTS:
            raise BrokerError(
                f"Unsupported Kotak Neo product '{product}'. "
                f"Allowed: {sorted(SUPPORTED_KOTAK_PRODUCTS)}"
            )
        return clean

    async def place_order(
        self,
        order: BrokerOrderRequest,
        *,
        now_ist: datetime | None = None,
    ) -> BrokerOrderResult:
        await self.verify_static_ip()
        await self.ensure_active_session(now_ist=now_ist)
        kotak_product = self._normalize_product(order.product)
        self.check_market_schedule(product=kotak_product, now_ist=now_ist)

        client = self._build_sdk_client()
        kotak_type = self._normalize_order_type(order.order_type)
        tx_type = "B" if order.side == "BUY" else "S"

        if kotak_type in {"L", "SL"} and order.price is None:
            raise BrokerError(f"Kotak Neo '{kotak_type}' order requires price.")
        if kotak_type in {"SL", "SL-M"} and order.trigger_price is None:
            raise BrokerError(f"Kotak Neo '{kotak_type}' order requires trigger_price.")

        scrip = self.lookup_scrip(order.symbol, order.exchange_segment)
        lot_size = scrip.lot_size if scrip is not None else Decimal("1")
        tick_size = scrip.tick_size if scrip is not None else Decimal("0.05")
        freeze_qty = scrip.freeze_qty if scrip is not None else Decimal("0")

        if kotak_type == "MKT" and (
            not self.allow_unprotected_market or order.reference_price is not None
        ):
            kotak_type, q_price_dec = self.apply_market_price_protection(
                order=order,
                kotak_type=kotak_type,
                tick_size=tick_size,
            )
        elif kotak_type in {"L", "SL"} and order.price is not None:
            q_price_dec = _quantize_floor(Decimal(str(order.price)), tick_size)
        else:
            q_price_dec = None

        qty_dec = Decimal(str(order.qty))
        base_cid = order.client_order_id or f"KN_{int(time.time() * 1000)}"
        slices = self.slice_order_by_freeze_qty(
            qty=qty_dec,
            lot_size=lot_size,
            freeze_qty=freeze_qty,
            base_client_order_id=base_cid,
        )

        # Preserve decimal price precision cleanly ("100.0" when input was 100.0)
        if kotak_type in {"MKT", "SL-M"} or q_price_dec is None:
            price_str = "0"
        elif order.price is not None and q_price_dec == Decimal(str(order.price)):
            price_str = str(order.price)
        else:
            norm_px = q_price_dec.normalize()
            price_str = f"{norm_px:f}".rstrip("0").rstrip(".") or "0"
        trigger_str = str(order.trigger_price or 0)
        algo_tag = (order.algo_id or self.algo_id).strip() or self.algo_id
        seg_limiter = self._get_segment_limiter(order.exchange_segment)

        last_resp: Any = {}
        child_order_ids: list[str] = []
        trading_symbol = scrip.p_trd_symbol if scrip is not None else order.symbol.strip().upper()

        for slice_qty, slice_cid in slices:
            await seg_limiter.acquire(fail_fast=self.fail_fast_rate_limit)
            qty_str = (
                str(int(slice_qty))
                if slice_qty == slice_qty.to_integral_value()
                else str(slice_qty)
            )
            resp = await asyncio.to_thread(
                client.place_order,
                exchange_segment=order.exchange_segment,
                product=kotak_product,
                price=price_str,
                order_type=kotak_type,
                quantity=qty_str,
                validity=order.validity,
                trading_symbol=trading_symbol,
                transaction_type=tx_type,
                amo=order.amo,
                disclosed_quantity=str(int(order.disclosed_qty)),
                trigger_price=trigger_str,
                tag=slice_cid or algo_tag,
            )
            if self._looks_like_session_error(resp):
                await self._trigger_session_expired(
                    "Kotak Neo place_order rejected with session expiry."
                )
                raise BrokerAuthError(
                    "[SESSION_EXPIRED] Kotak Neo session expired during order placement."
                )
            if isinstance(resp, dict) and str(resp.get("stat", "")).lower() == "not_ok":
                raise BrokerError(f"Kotak Neo order rejected: {resp.get('errMsg', resp)}")
            last_resp = resp
            oid = str(resp.get("nOrdNo", resp.get("orderId", ""))) if isinstance(resp, dict) else ""
            if oid:
                child_order_ids.append(oid)

        raw_payload = dict(last_resp) if isinstance(last_resp, dict) else {"raw": last_resp}
        raw_payload["algo_id"] = algo_tag
        raw_payload["child_order_ids"] = child_order_ids
        raw_payload["sliced"] = len(slices) > 1

        return BrokerOrderResult(
            broker=self.broker_id,
            order_id=child_order_ids[-1] if child_order_ids else "",
            client_order_id=order.client_order_id,
            symbol=trading_symbol,
            side=order.side,
            order_type=kotak_type,
            status="OPEN",
            qty=float(qty_dec),
            message=(
                f"Kotak Neo order accepted ({len(slices)} slice(s), algo={algo_tag})."
            ),
            raw=raw_payload,
        )

    async def modify_order(
        self,
        order_id: str,
        changes: BrokerOrderModifyRequest,
    ) -> BrokerOrderResult:
        await self.ensure_active_session()
        seg_limiter = self._get_segment_limiter("nse_cm")
        await seg_limiter.acquire(fail_fast=self.fail_fast_rate_limit)
        client = self._build_sdk_client()
        kotak_type = self._normalize_order_type(changes.order_type or "L")
        qty_str = str(int(changes.qty or 1))
        price_str = str(changes.price or 0)
        trigger_str = str(changes.trigger_price or 0)

        resp = await asyncio.to_thread(
            client.modify_order,
            order_id=order_id,
            price=price_str,
            order_type=kotak_type,
            quantity=qty_str,
            validity=changes.validity,
            trigger_price=trigger_str,
        )
        return BrokerOrderResult(
            broker=self.broker_id,
            order_id=str(resp.get("nOrdNo", order_id)) if isinstance(resp, dict) else order_id,
            symbol=(changes.symbol or "").upper(),
            side="BUY",
            order_type=kotak_type,
            status="OPEN",
            qty=float(changes.qty or 0.0),
            message="Kotak Neo order modified.",
            raw=resp if isinstance(resp, dict) else {},
        )

    async def cancel_order(
        self,
        order_id: str,
        symbol: str | None = None,
    ) -> BrokerOrderResult:
        seg_limiter = self._get_segment_limiter("nse_cm")
        await seg_limiter.acquire(fail_fast=self.fail_fast_rate_limit)
        client = self._build_sdk_client()
        resp = await asyncio.to_thread(client.cancel_order, order_id=order_id)
        return BrokerOrderResult(
            broker=self.broker_id,
            order_id=order_id,
            symbol=(symbol or "").upper(),
            side="SELL",
            order_type="MKT",
            status="CANCELLED",
            qty=0.0,
            message="Kotak Neo order cancelled.",
            raw=resp if isinstance(resp, dict) else {},
        )

    async def get_order_book(self, symbol: str, depth: int = 10) -> OrderBookSnapshot:
        client = self._build_sdk_client()
        raw = await asyncio.to_thread(
            client.quotes,
            instrument_tokens=[{"instrument_token": symbol, "exchange_segment": "nse_cm"}],
            quote_type="depth",
        )
        data = raw[0] if isinstance(raw, list) and raw else (raw if isinstance(raw, dict) else {})
        depth_block = data.get("depth", {})
        bids: list[OrderBookLevel] = []
        asks: list[OrderBookLevel] = []
        bid_cum = 0.0
        ask_cum = 0.0

        for item in depth_block.get("buy", [])[:depth]:
            px = float(item.get("price", 0.0) or 0.0)
            sz = float(item.get("quantity", 0.0) or 0.0)
            bid_cum += sz
            bids.append(OrderBookLevel(price=px, size=sz, total=bid_cum))
        for item in depth_block.get("sell", [])[:depth]:
            px = float(item.get("price", 0.0) or 0.0)
            sz = float(item.get("quantity", 0.0) or 0.0)
            ask_cum += sz
            asks.append(OrderBookLevel(price=px, size=sz, total=ask_cum))

        spread = round(asks[0].price - bids[0].price, 4) if bids and asks else 0.0
        return OrderBookSnapshot(symbol=symbol.upper(), spread=spread, bids=bids, asks=asks)

    async def start_sfeed_stream(
        self,
        *,
        instrument_tokens: list[dict[str, str]],
        on_message: Callable[[dict[str, Any]], Awaitable[None]],
        on_reconnect: Callable[[], Awaitable[Any]] | None = None,
        include_order_feed: bool = True,
        stop_event: asyncio.Event | None = None,
        heartbeat_timeout: float = 30.0,
    ) -> asyncio.Task[None]:
        """Bridge Kotak Neo SFeed/OrderFeed callbacks with backoff reconnect & reconciler hook."""
        client = self._build_sdk_client()
        loop = asyncio.get_running_loop()
        queue: asyncio.Queue[dict[str, Any]] = asyncio.Queue(maxsize=500)
        stop_signal = stop_event or asyncio.Event()
        self._sfeed_stop = stop_signal

        def _sync_on_message(msg: Any) -> None:
            payload = msg if isinstance(msg, dict) else {"data": msg}

            def _enqueue() -> None:
                if queue.full():
                    with contextlib.suppress(asyncio.QueueEmpty):
                        queue.get_nowait()
                with contextlib.suppress(asyncio.QueueFull):
                    queue.put_nowait(payload)

            if not loop.is_closed():
                loop.call_soon_threadsafe(_enqueue)

        async def _subscribe_all() -> None:
            client.on_message = _sync_on_message
            await asyncio.to_thread(client.subscribe, instrument_tokens=instrument_tokens)
            if include_order_feed:
                await asyncio.to_thread(client.subscribe_to_orderfeed)

        async def _pump() -> None:
            backoff = 1.0
            await _subscribe_all()
            while not stop_signal.is_set():
                try:
                    item = await asyncio.wait_for(queue.get(), timeout=heartbeat_timeout)
                    backoff = 1.0
                    await on_message(item)
                except TimeoutError:
                    if stop_signal.is_set():
                        break
                    await _subscribe_all()
                    if on_reconnect is not None:
                        await on_reconnect()
                    await asyncio.sleep(backoff)
                    backoff = min(backoff * 2.0, 30.0)
                except asyncio.CancelledError:
                    raise
                except Exception as exc:
                    logger.warning("Kotak SFeed error; reconnecting: %s", exc)
                    if stop_signal.is_set():
                        break
                    await asyncio.sleep(backoff)
                    backoff = min(backoff * 2.0, 30.0)
                    await _subscribe_all()
                    if on_reconnect is not None:
                        await on_reconnect()

        self._sfeed_task = asyncio.create_task(_pump())
        return self._sfeed_task

    async def health_check(self) -> BrokerHealth:
        start = time.perf_counter()
        try:
            ip = await self.verify_static_ip()
            latency = round((time.perf_counter() - start) * 1000.0, 2)
            today = self._today_ist_str()
            active_today = (
                self._connected
                and self.session_state == "ACTIVE"
                and self.session_ist_date == today
            )
            return BrokerHealth(
                broker=self.broker_id,
                connected=active_today,
                environment=self.environment,
                latency_ms=latency,
                static_ip_verified=True,
                public_ip=ip,
                message=(
                    f"Session={self.session_state} ({self.session_ist_date or 'none'} IST), "
                    f"algo={self.algo_id}, Static IP {ip} verified."
                ),
                checked_at=datetime.now(UTC),
            )
        except Exception as exc:
            return BrokerHealth(
                broker=self.broker_id,
                connected=False,
                environment=self.environment,
                static_ip_verified=False,
                message=str(exc),
                checked_at=datetime.now(UTC),
            )
