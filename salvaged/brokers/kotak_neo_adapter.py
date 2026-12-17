"""Kotak Neo adapter with SEBI April 2026 compliance, Scrip Master, and freeze-qty slicing."""

from __future__ import annotations

import asyncio
import contextlib
import ipaddress
import json
import logging
import socket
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

from ..quant.decimal_utils import Q4, Q8, ZERO, dec, json_num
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
MAX_KOTAK_DAILY_ORDERS = 10_000

_ORDER_TYPE_ALIAS = {
    "": "L",
    "LIMIT": "L",
    "L": "L",
    "MARKET": "MKT",
    "MKT": "MKT",
    "STOP_LOSS": "SL",
    "SL": "SL",
    "SL-M": "SL-M",
    "STOP_LOSS_MARKET": "SL-M",
}


def resolve_ipv4_addresses(host: str, port: int = 443) -> list[str]:
    """Resolve host strictly using socket.AF_INET (IPv4-only, never IPv6)."""
    records = socket.getaddrinfo(host, port, family=socket.AF_INET, type=socket.SOCK_STREAM)
    ips: list[str] = []
    for _, _, _, _, sockaddr in records:
        ip_str = str(sockaddr[0]).strip()
        if ip_str and ip_str not in ips:
            ips.append(ip_str)
    return ips


def _build_ipv4_async_client(timeout: float = 8.0) -> httpx.AsyncClient:
    """Create an httpx AsyncClient bound to 0.0.0.0 so OS sockets strictly use AF_INET IPv4."""
    transport = httpx.AsyncHTTPTransport(local_address="0.0.0.0")
    return httpx.AsyncClient(timeout=timeout, transport=transport)


def _normalize_ipv4_address(raw_ip: str) -> str:
    candidate = raw_ip.strip()
    if not candidate:
        return ""
    try:
        parsed = ipaddress.ip_address(candidate)
    except ValueError as exc:
        raise BrokerError(f"Invalid IP address '{candidate}': must be an IPv4 address.") from exc
    if parsed.version != 4:
        raise StaticIpMismatchError(
            f"Dual-stack/IPv6 egress '{candidate}' rejected: Kotak Neo requires IPv4."
        )
    return str(parsed)


def _normalize_indian_mobile(mobile: str) -> str:
    clean = mobile.strip()
    if not clean:
        return ""
    if clean.startswith("+"):
        return clean
    digits = "".join(ch for ch in clean if ch.isdigit())
    if len(digits) == 10:
        return f"+91{digits}"
    if len(digits) == 12 and digits.startswith("91"):
        return f"+{digits}"
    return clean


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
        secondary_static_ip: str = "",
        public_ip_lookup_url: str = "https://api.ipify.org?format=json",
        environment: str = "prod",
        rate_limit_per_sec: float = 8.0,
        max_orders_per_day: int = MAX_KOTAK_DAILY_ORDERS,
        fail_fast_rate_limit: bool = False,
        algo_id: str = "",
        mpp_pct: float = 1.5,
        allow_unprotected_market: bool = False,
        enforce_market_hours: bool = False,
        mis_square_off_hhmm: str = "15:10",
        static_ip_recheck_seconds: float = 300.0,
        sdk_client: Any | None = None,
    ) -> None:
        if max_orders_per_day < 1 or max_orders_per_day > MAX_KOTAK_DAILY_ORDERS:
            raise ValueError(
                f"Kotak Neo daily order cap must be between 1 and {MAX_KOTAK_DAILY_ORDERS}/day."
            )
        self.consumer_key = consumer_key.strip()
        self.access_token = access_token.strip()
        self.mobile_number = _normalize_indian_mobile(mobile_number)
        self.ucc = ucc.strip()
        self.totp_secret = totp_secret.strip()
        self.totp_code = totp_code.strip()
        self.mpin = mpin.strip()
        self.whitelisted_static_ip = _normalize_ipv4_address(whitelisted_static_ip)
        self.secondary_static_ip = _normalize_ipv4_address(secondary_static_ip)
        self.public_ip_lookup_url = public_ip_lookup_url
        self.environment = environment
        self.fail_fast_rate_limit = fail_fast_rate_limit
        self.rate_limit_per_sec = float(rate_limit_per_sec)
        self.max_orders_per_day = int(max_orders_per_day)
        # Optional internal audit label; never mandatory for Kotak API order placement.
        self.algo_id = algo_id.strip()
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
        self.session_base_url: str = ""
        self.session_sid: str = ""
        self.session_token: str = ""
        self.session_ip: str = ""
        self.last_auth_at: datetime | None = None
        self._verified_public_ip: str | None = None
        self._verified_ip_mono: float = 0.0
        self._daily_orders_date: str = self._today_ist_str()
        self._daily_orders_count: int = 0
        self._sfeed_stop: asyncio.Event | None = None
        self._sfeed_task: asyncio.Task[None] | None = None
        self._scrip_master: dict[tuple[str, str], ScripMasterEntry] = {}
        self._scrip_master_ist_date: str | None = None
        self._nse_holidays = load_nse_holidays_2026()
        self._session_expired_callbacks: list[Callable[[str], Awaitable[Any]]] = []

    @property
    def allowed_static_ips(self) -> set[str]:
        return {ip for ip in (self.whitelisted_static_ip, self.secondary_static_ip) if ip}

    @property
    def has_whitelisted_ip(self) -> bool:
        return bool(self.allowed_static_ips)

    @property
    def daily_orders_count(self) -> int:
        today = self._today_ist_str()
        if self._daily_orders_date != today:
            return 0
        return self._daily_orders_count

    def restore_session(
        self,
        *,
        session_state: str,
        session_ist_date: str | None,
        verified_ip: str | None = None,
        session_base_url: str = "",
        session_sid: str = "",
        session_token: str = "",
        session_ip: str = "",
        daily_orders_date: str | None = None,
        daily_orders_count: int = 0,
    ) -> None:
        """Hydrate persisted daily IST Trade API v2 session metadata after restart."""
        self.session_state = session_state
        self.session_ist_date = session_ist_date
        self.session_base_url = session_base_url.strip()
        self.session_sid = session_sid.strip()
        self.session_token = session_token.strip()
        self.session_ip = session_ip.strip() or (verified_ip or "").strip()
        if verified_ip:
            self._verified_public_ip = verified_ip.strip()
            self._verified_ip_mono = time.monotonic()
        if daily_orders_date:
            self._daily_orders_date = daily_orders_date
            self._daily_orders_count = max(0, int(daily_orders_count))
        today = self._today_ist_str()
        self._connected = self.session_state == "ACTIVE" and self.session_ist_date == today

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

        effective_consumer_key = self.consumer_key or self.access_token
        if not effective_consumer_key:
            raise BrokerAuthError("Kotak Neo access_token or consumer_key is required.")
        self._client = NeoAPI(
            consumer_key=effective_consumer_key,
            environment=self.environment,
            access_token=self.access_token or None,
        )
        return self._client

    async def fetch_outbound_public_ip(self) -> str:
        """Detect the server's outbound public IPv4 address strictly over AF_INET IPv4."""
        async with _build_ipv4_async_client(timeout=8.0) as client:
            resp = await client.get(self.public_ip_lookup_url)
        if resp.status_code >= 400:
            raise BrokerError(
                f"Unable to verify outbound static IP ({resp.status_code}): {resp.text}"
            )
        ip_addr = str(resp.json().get("ip", "")).strip()
        if not ip_addr:
            raise BrokerError("Public IP lookup returned an empty IPv4 address.")
        return _normalize_ipv4_address(ip_addr)

    async def verify_static_ip(
        self,
        *,
        force: bool = False,
        require_whitelist: bool = True,
    ) -> str:
        """Enforce static IPv4 whitelisting before live execution while allowing non-live reads."""
        allowed = self.allowed_static_ips
        if not allowed and require_whitelist:
            raise StaticIpMismatchError(
                "Static IP Required for Live Orders: configure whitelisted_static_ip "
                "(primary or secondary IPv4) in /settings/brokers before placing live orders."
            )
        now_mono = time.monotonic()
        ip_fresh = bool(
            not force
            and self._verified_public_ip
            and (now_mono - self._verified_ip_mono) < self.static_ip_recheck_seconds
        )
        ip_whitelisted = not allowed or self._verified_public_ip in allowed
        session_ip_ok = not (
            require_whitelist and self.session_ip and self._verified_public_ip != self.session_ip
        )
        if ip_fresh and ip_whitelisted and session_ip_ok and self._verified_public_ip:
            return self._verified_public_ip

        outbound_ip = await self.fetch_outbound_public_ip()
        if allowed and outbound_ip not in allowed:
            self.session_state = "ERROR"
            raise StaticIpMismatchError(
                f"Order rejected: Current egress IPv4 ({outbound_ip}) does not match "
                f"whitelisted static IP ({', '.join(sorted(allowed))})."
            )
        if require_whitelist and self.session_ip and outbound_ip != self.session_ip:
            await self._trigger_session_expired("Order rejected: Session IP mismatch.")
            raise StaticIpMismatchError(
                "Order rejected: Session IP mismatch. "
                "Re-authenticate Kotak Neo from your whitelisted static IPv4."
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

    @staticmethod
    def _extract_kotak_st_code(payload: Any) -> int | None:
        if not isinstance(payload, dict):
            return None
        for key in ("stCode", "st_code", "code"):
            raw = payload.get(key)
            if raw is not None and str(raw).strip().isdigit():
                return int(str(raw).strip())
        data = payload.get("data")
        if isinstance(data, dict):
            for key in ("stCode", "st_code", "code"):
                raw = data.get(key)
                if raw is not None and str(raw).strip().isdigit():
                    return int(str(raw).strip())
        return None

    async def _raise_if_kotak_error(
        self,
        payload: Any,
        *,
        context_label: str = "request",
        trigger_expiry: bool = True,
    ) -> None:
        st_code = self._extract_kotak_st_code(payload)
        txt = str(payload).lower()
        if st_code == 100008 or ("100008" in txt and "unauthoriz" in txt):
            raise StaticIpMismatchError(
                "Order rejected: Current egress IPv4 is not whitelisted in Kotak Neo Trade API."
            )
        if (
            st_code == 1037
            or "session ip doesnt match" in txt
            or "session ip doesn't match" in txt
            or "session ip mismatch" in txt
        ):
            if trigger_expiry:
                await self._trigger_session_expired(
                    f"Kotak Neo {context_label} rejected with stCode 1037 (session IP mismatch)."
                )
            raise StaticIpMismatchError(
                "Order rejected: Session IP mismatch. "
                "Re-authenticate Kotak Neo from your whitelisted static IPv4."
            )
        if self._looks_like_session_error(payload):
            if trigger_expiry:
                await self._trigger_session_expired(
                    f"Kotak Neo {context_label} returned unauthorized/expired session."
                )
            raise BrokerAuthError(
                f"[SESSION_EXPIRED] Kotak Neo session expired during {context_label}."
            )
        if isinstance(payload, dict) and (
            payload.get("error") or str(payload.get("stat", "")).lower() == "not_ok"
        ):
            detail = (
                payload.get("errMsg")
                or payload.get("message")
                or payload.get("error")
                or payload
            )
            raise BrokerError(f"Kotak Neo {context_label} rejected: {detail}")

    @staticmethod
    def _extract_session_artifacts(payload: Any) -> tuple[str, str, str]:
        if not isinstance(payload, dict):
            return "", "", ""
        raw_data = payload.get("data")
        data: dict[str, Any] = raw_data if isinstance(raw_data, dict) else payload
        sid = str(data.get("sid") or payload.get("sid") or "").strip()
        token = str(data.get("token") or payload.get("token") or "").strip()
        base_url = str(
            data.get("baseUrl")
            or data.get("base_url")
            or payload.get("baseUrl")
            or payload.get("base_url")
            or ""
        ).strip()
        return base_url, sid, token

    async def connect(self, *, totp_code: str = "", mpin: str = "") -> BrokerHealth:
        start = time.perf_counter()
        outbound_ip = await self.verify_static_ip(
            force=True,
            require_whitelist=self.has_whitelisted_ip,
        )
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
        try:
            await self._raise_if_kotak_error(
                login_resp, context_label="TOTP login", trigger_expiry=False
            )
        except BrokerAuthError:
            self.session_state = "EXPIRED_NEEDS_TOTP"
            raise

        validate_resp = await asyncio.to_thread(client.totp_validate, mpin=use_mpin)
        try:
            await self._raise_if_kotak_error(
                validate_resp, context_label="MPIN validation", trigger_expiry=False
            )
        except BrokerAuthError:
            self.session_state = "EXPIRED_NEEDS_TOTP"
            raise

        login_base, login_sid, login_tok = self._extract_session_artifacts(login_resp)
        val_base, val_sid, val_tok = self._extract_session_artifacts(validate_resp)
        self.session_base_url = val_base or login_base or self.session_base_url
        self.session_sid = val_sid or login_sid or self.session_sid
        self.session_token = val_tok or login_tok or self.session_token
        self.session_ip = outbound_ip

        now_utc = datetime.now(UTC)
        self._connected = True
        self.session_state = "ACTIVE"
        self.session_ist_date = self._today_ist_str()
        self.last_auth_at = now_utc
        static_verified = bool(self.has_whitelisted_ip and outbound_ip in self.allowed_static_ips)
        latency = round((time.perf_counter() - start) * 1000.0, 2)
        audit_note = f", algo={self.algo_id}" if self.algo_id else ""
        static_note = (
            f"IP={outbound_ip}"
            if static_verified
            else f"IP={outbound_ip} — Static IP Required for Live Orders"
        )
        return BrokerHealth(
            broker=self.broker_id,
            connected=True,
            environment=self.environment,
            latency_ms=latency,
            static_ip_verified=static_verified,
            public_ip=outbound_ip,
            message=(
                f"Kotak Neo ACTIVE ({self.session_ist_date} IST"
                f"{audit_note}, {static_note})."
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
        await self._raise_if_kotak_error(raw, context_label="limits")
        data = raw.get("data", raw) if isinstance(raw, dict) else {}
        net_cash_d = dec(data.get("Net", data.get("cash", data.get("AvailableMargin", "0"))))
        utilized_d = dec(data.get("MarginUsed", data.get("collateral", "0")))
        return [
            BrokerBalance(
                asset="INR",
                free=json_num(net_cash_d, places=Q4),
                locked=json_num(utilized_d, places=Q4),
                total=json_num(net_cash_d + utilized_d, places=Q4),
            )
        ]

    async def get_positions(self) -> list[BrokerPosition]:
        client = self._build_sdk_client()
        raw = await asyncio.to_thread(client.positions)
        await self._raise_if_kotak_error(raw, context_label="positions")
        rows = raw.get("data", []) if isinstance(raw, dict) else []
        positions: list[BrokerPosition] = []
        for row in rows:
            buy_qty_d = dec(row.get("flBuyQty", row.get("buyQty", "0")))
            sell_qty_d = dec(row.get("flSellQty", row.get("sellQty", "0")))
            net_qty_d = buy_qty_d - sell_qty_d
            if abs(net_qty_d) <= Q8:
                continue
            side: Literal["LONG", "SHORT"] = "LONG" if net_qty_d > ZERO else "SHORT"
            if net_qty_d > ZERO and buy_qty_d > ZERO:
                avg_px_d = dec(row.get("buyAmt", "0")) / buy_qty_d
            elif sell_qty_d > ZERO:
                avg_px_d = dec(row.get("sellAmt", "0")) / sell_qty_d
            else:
                avg_px_d = ZERO
            positions.append(
                BrokerPosition(
                    symbol=str(row.get("trdSym", row.get("sym", ""))),
                    side=side,
                    qty=json_num(abs(net_qty_d), places=Q8),
                    avg_entry_price=json_num(avg_px_d, places=Q4),
                    unrealized_pnl=json_num(dec(row.get("urPnl", "0")), places=Q4),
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
                    qty=json_num(dec(row.get("qty", "0")), places=Q8),
                    filled_qty=json_num(dec(row.get("fldQty", "0")), places=Q8),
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
        await self.verify_static_ip(require_whitelist=True)
        await self.ensure_active_session(now_ist=now_ist)
        kotak_product = self._normalize_product(order.product)
        self.check_market_schedule(product=kotak_product, now_ist=now_ist)

        client = self._build_sdk_client()
        requested_type = order.order_type or "LIMIT"
        kotak_type = self._normalize_order_type(requested_type)
        tx_type = "B" if order.side == "BUY" else "S"

        if kotak_type in {"L", "SL"} and order.price is None:
            raise BrokerError(f"Kotak Neo '{kotak_type}' order requires price.")
        if kotak_type in {"SL", "SL-M"} and order.trigger_price is None:
            raise BrokerError(f"Kotak Neo '{kotak_type}' order requires trigger_price.")

        scrip = self.lookup_scrip(order.symbol, order.exchange_segment)
        lot_size = scrip.lot_size if scrip is not None else Decimal("1")
        tick_size = scrip.tick_size if scrip is not None else Decimal("0.05")
        freeze_qty = scrip.freeze_qty if scrip is not None else Decimal("0")

        mpp_warning: str | None = None
        if kotak_type == "MKT" and (
            not self.allow_unprotected_market or order.reference_price is not None
        ):
            kotak_type, q_price_dec = self.apply_market_price_protection(
                order=order,
                kotak_type=kotak_type,
                tick_size=tick_size,
            )
            mpp_warning = (
                f"MARKET converted to LTP-collared LIMIT ({self.mpp_pct}% MPP collar)."
                if kotak_type == "L"
                else "Unprotected MARKET order placed explicitly."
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

        # Enforce Kotak Neo <= 10,000 orders/day rule per IST trading day
        today_ist = self._today_ist_str(now_ist)
        if self._daily_orders_date != today_ist:
            self._daily_orders_date = today_ist
            self._daily_orders_count = 0
        if self._daily_orders_count + len(slices) > self.max_orders_per_day:
            raise RateLimitExceededError(
                f"Kotak Neo daily order cap reached (<= {self.max_orders_per_day} orders/day)."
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
        # Retail Algo ID is appended by Kotak automatically; keep algo_id for internal audit only.
        audit_algo_id = (order.algo_id or self.algo_id or "").strip()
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
                tag=slice_cid,
            )
            await self._raise_if_kotak_error(resp, context_label="place_order")
            self._daily_orders_count += 1
            last_resp = resp
            oid = str(resp.get("nOrdNo", resp.get("orderId", ""))) if isinstance(resp, dict) else ""
            if oid:
                child_order_ids.append(oid)

        raw_payload = dict(last_resp) if isinstance(last_resp, dict) else {"raw": last_resp}
        if audit_algo_id:
            raw_payload["algo_id"] = audit_algo_id
        if mpp_warning:
            raw_payload["mpp_warning"] = mpp_warning
        raw_payload["daily_orders_count"] = self._daily_orders_count
        raw_payload["child_order_ids"] = child_order_ids
        raw_payload["sliced"] = len(slices) > 1

        audit_suffix = f", algo={audit_algo_id}" if audit_algo_id else ""
        warning_suffix = f" [{mpp_warning}]" if mpp_warning else ""
        return BrokerOrderResult(
            broker=self.broker_id,
            order_id=child_order_ids[-1] if child_order_ids else "",
            client_order_id=order.client_order_id,
            symbol=trading_symbol,
            side=order.side,
            order_type=kotak_type,
            status="OPEN",
            qty=json_num(qty_dec, places=Q8),
            message=(
                f"Kotak Neo order accepted ({len(slices)} slice(s){audit_suffix}).{warning_suffix}"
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
            qty=json_num(dec(changes.qty or 0), places=Q8),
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
        bid_cum_d = ZERO
        ask_cum_d = ZERO

        for item in depth_block.get("buy", [])[:depth]:
            px_d = dec(item.get("price", "0"))
            sz_d = dec(item.get("quantity", "0"))
            bid_cum_d += sz_d
            bids.append(
                OrderBookLevel(
                    price=json_num(px_d, places=Q4),
                    size=json_num(sz_d, places=Q8),
                    total=json_num(bid_cum_d, places=Q8),
                )
            )
        for item in depth_block.get("sell", [])[:depth]:
            px_d = dec(item.get("price", "0"))
            sz_d = dec(item.get("quantity", "0"))
            ask_cum_d += sz_d
            asks.append(
                OrderBookLevel(
                    price=json_num(px_d, places=Q4),
                    size=json_num(sz_d, places=Q8),
                    total=json_num(ask_cum_d, places=Q8),
                )
            )

        spread = (
            json_num(dec(asks[0].price) - dec(bids[0].price), places=Q4)
            if bids and asks
            else 0.0
        )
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
            ip = await self.verify_static_ip(require_whitelist=False)
            latency = round((time.perf_counter() - start) * 1000.0, 2)
            today = self._today_ist_str()
            active_today = (
                self._connected
                and self.session_state == "ACTIVE"
                and self.session_ist_date == today
            )
            static_verified = bool(self.has_whitelisted_ip and ip in self.allowed_static_ips)
            ip_note = (
                f"Static IP {ip} verified."
                if static_verified
                else f"Egress IP {ip} — Static IP Required for Live Orders."
            )
            algo_note = f"algo={self.algo_id}, " if self.algo_id else ""
            return BrokerHealth(
                broker=self.broker_id,
                connected=active_today,
                environment=self.environment,
                latency_ms=latency,
                static_ip_verified=static_verified,
                public_ip=ip,
                message=(
                    f"Session={self.session_state} ({self.session_ist_date or 'none'} IST), "
                    f"{algo_note}{ip_note}"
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
