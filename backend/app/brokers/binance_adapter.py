"""Binance Spot Live/Testnet adapter with Decimal quantization and WS API v3 User Data Stream."""

from __future__ import annotations

import asyncio
import contextlib
import hashlib
import hmac
import json
import logging
import time
import uuid
from collections.abc import Awaitable, Callable
from datetime import UTC, datetime
from decimal import ROUND_DOWN, ROUND_FLOOR, Decimal
from typing import Any
from urllib.parse import urlencode

import httpx

from ..quant.decimal_utils import Q6, Q8, ZERO, dec, json_num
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
    BrokerTimeoutError,
)

logger = logging.getLogger("quantloom.brokers.binance")


def round_to_step(value: float | Decimal, step_size: str | float | Decimal) -> float | int:
    """Round value down strictly to the exchange stepSize / tickSize using Decimal."""
    step_dec = dec(step_size)
    val_dec = dec(value)
    if step_dec <= ZERO:
        return json_num(val_dec, places=Q8)
    quantized = (val_dec / step_dec).to_integral_value(rounding=ROUND_DOWN) * step_dec
    return json_num(quantized.normalize(), places=Q8)


def quantize_decimal_floor(value: Decimal, step: Decimal) -> Decimal:
    """Floor a Decimal value to an exact multiple of step using ROUND_FLOOR."""
    if step <= 0:
        return value
    return (value / step).to_integral_value(rounding=ROUND_FLOOR) * step


def quantize_order_decimals(
    *,
    order: BrokerOrderRequest,
    filters: dict[str, str],
    reference_price: float | None = None,
) -> tuple[Decimal, Decimal | None, Decimal | None]:
    """Validate and quantize order qty, price, and trigger_price in pure Decimal."""
    norm_type = order.order_type.upper()
    is_market = norm_type in {"MKT", "MARKET"}
    step_key = "marketStepSize" if is_market and filters.get("marketStepSize") else "stepSize"
    min_key = "marketMinQty" if is_market and filters.get("marketMinQty") else "minQty"

    step_dec = Decimal(filters.get(step_key, filters.get("stepSize", "0.000001")))
    tick_dec = Decimal(filters.get("tickSize", "0.01"))
    min_qty_dec = Decimal(filters.get(min_key, filters.get("minQty", "0")))
    max_qty_dec = Decimal(filters.get("maxQty", "0") or "0")
    min_notional_dec = Decimal(filters.get("minNotional", "0") or "0")

    raw_qty = Decimal(str(order.qty))
    q_qty = quantize_decimal_floor(raw_qty, step_dec)
    if q_qty <= 0 or q_qty < min_qty_dec:
        raise BrokerError(
            f"[LOT_SIZE] Quantized quantity {q_qty} for {order.symbol} "
            f"is below minQty {min_qty_dec}."
        )
    if max_qty_dec > 0 and q_qty > max_qty_dec:
        raise BrokerError(
            f"[LOT_SIZE] Quantized quantity {q_qty} for {order.symbol} "
            f"exceeds maxQty {max_qty_dec}."
        )

    q_price: Decimal | None = None
    if order.price is not None:
        q_price = quantize_decimal_floor(Decimal(str(order.price)), tick_dec)
        if q_price <= 0:
            raise BrokerError(f"[PRICE_FILTER] Quantized price {q_price} must be positive.")

    q_trigger: Decimal | None = None
    if order.trigger_price is not None:
        q_trigger = quantize_decimal_floor(Decimal(str(order.trigger_price)), tick_dec)
        if q_trigger <= 0:
            raise BrokerError(
                f"[PRICE_FILTER] Quantized trigger price {q_trigger} must be positive."
            )

    effective_px = q_price or q_trigger
    if effective_px is None and reference_price is not None:
        effective_px = Decimal(str(reference_price))
    if min_notional_dec > 0 and effective_px is not None and effective_px > 0:
        notional = q_qty * effective_px
        if notional < min_notional_dec:
            raise BrokerError(
                f"[MIN_NOTIONAL] Order notional {notional} for {order.symbol} "
                f"is below minNotional {min_notional_dec}."
            )

    return q_qty, q_price, q_trigger


def format_decimal_str(value: float | Decimal) -> str:
    txt = f"{Decimal(str(value)):.10f}".rstrip("0").rstrip(".")
    return txt or "0"


class BinanceUserDataStream:
    """2026 Binance Spot WS API User Data Stream using signed subscription frames."""

    LIVE_WS_URL = "wss://ws-api.binance.com:443/ws-api/v3"
    TESTNET_WS_URL = "wss://ws-api.testnet.binance.vision/ws-api/v3"

    def __init__(
        self,
        *,
        api_key: str,
        api_secret: str,
        testnet: bool = True,
        time_offset_ms: int = 0,
    ) -> None:
        self.api_key = api_key.strip()
        self.api_secret = api_secret.strip()
        self.testnet = testnet
        self.time_offset_ms = time_offset_ms
        self.ws_url = self.TESTNET_WS_URL if testnet else self.LIVE_WS_URL
        self.connected = False
        self.subscription_id: int | str | None = None
        self.orders_by_id: dict[str, dict[str, Any]] = {}
        self.balances: dict[str, dict[str, Decimal]] = {}
        self.commissions: list[dict[str, Any]] = []
        self._task: asyncio.Task[None] | None = None
        self._stop_event = asyncio.Event()

    def build_subscribe_request(self, *, request_id: str | None = None) -> dict[str, Any]:
        """Build signed `userDataStream.subscribe.signature` WS API v3 frame."""
        timestamp = int(time.time() * 1000) + self.time_offset_ms
        params: dict[str, Any] = {
            "apiKey": self.api_key,
            "timestamp": timestamp,
        }
        items = sorted((str(k), str(v)) for k, v in params.items())
        query = urlencode(items)
        signature = hmac.new(
            self.api_secret.encode("utf-8"),
            query.encode("utf-8"),
            hashlib.sha256,
        ).hexdigest()
        params["signature"] = signature
        return {
            "id": request_id or uuid.uuid4().hex[:16],
            "method": "userDataStream.subscribe.signature",
            "params": params,
        }

    def handle_ws_frame(self, raw: str | dict[str, Any]) -> dict[str, Any] | None:
        """Unwrap `{subscriptionId, event}` WS API envelopes and update local execution state."""
        frame = json.loads(raw) if isinstance(raw, str) else dict(raw)
        if "result" in frame and isinstance(frame["result"], dict):
            sub_id = frame["result"].get("subscriptionId")
            if sub_id is not None:
                self.subscription_id = sub_id
                self.connected = True
            return None

        event = frame.get("event") if isinstance(frame.get("event"), dict) else frame
        if not isinstance(event, dict):
            return None

        etype = event.get("e")
        if etype == "executionReport":
            order_id = str(event.get("i", ""))
            client_oid = str(event.get("C") or event.get("c") or "")
            filled_qty = Decimal(str(event.get("z", "0") or "0"))
            commission = Decimal(str(event.get("n", "0") or "0"))
            record = {
                "order_id": order_id,
                "client_order_id": client_oid,
                "symbol": str(event.get("s", "")),
                "side": str(event.get("S", "")),
                "status": str(event.get("X", "")),
                "filled_qty": filled_qty,
                "last_fill_price": Decimal(str(event.get("L", "0") or "0")),
                "commission": commission,
                "commission_asset": str(event.get("N") or ""),
            }
            if order_id:
                self.orders_by_id[order_id] = record
            if client_oid:
                self.orders_by_id[client_oid] = record
            if commission > 0:
                self.commissions.append(
                    {
                        "order_id": order_id,
                        "asset": record["commission_asset"],
                        "amount": commission,
                    }
                )
            return record

        if etype == "outboundAccountPosition":
            for bal in event.get("B", []):
                asset = str(bal.get("a", "")).upper()
                if asset:
                    self.balances[asset] = {
                        "free": Decimal(str(bal.get("f", "0") or "0")),
                        "locked": Decimal(str(bal.get("l", "0") or "0")),
                    }
            return {"event": "outboundAccountPosition", "assets": list(self.balances.keys())}

        if etype == "balanceUpdate":
            asset = str(event.get("a", "")).upper()
            delta = Decimal(str(event.get("d", "0") or "0"))
            if asset:
                cur = self.balances.setdefault(
                    asset, {"free": Decimal("0"), "locked": Decimal("0")}
                )
                cur["free"] = cur["free"] + delta
            return {"event": "balanceUpdate", "asset": asset, "delta": delta}

        return None

    async def run_forever(
        self,
        *,
        on_reconnect: Callable[[], Awaitable[Any]] | None = None,
        on_event: Callable[[dict[str, Any]], Awaitable[Any]] | None = None,
    ) -> None:
        """Connect over WS API v3 with ping/pong and exponential backoff reconnect."""
        import websockets

        backoff = 1.0
        saw_connection = False
        while not self._stop_event.is_set():
            try:
                async with websockets.connect(
                    self.ws_url,
                    ping_interval=20.0,
                    ping_timeout=20.0,
                    close_timeout=5.0,
                ) as ws:
                    await ws.send(json.dumps(self.build_subscribe_request()))
                    self.connected = True
                    if saw_connection and on_reconnect is not None:
                        await on_reconnect()
                    saw_connection = True
                    backoff = 1.0

                    async for message in ws:
                        if self._stop_event.is_set():
                            break
                        parsed = self.handle_ws_frame(str(message))
                        if parsed is not None and on_event is not None:
                            await on_event(parsed)
            except asyncio.CancelledError:
                self.connected = False
                raise
            except Exception as exc:
                self.connected = False
                logger.warning("Binance WS user stream disconnected: %s", exc)
                await asyncio.sleep(backoff)
                backoff = min(backoff * 2.0, 30.0)

    def start(
        self,
        *,
        on_reconnect: Callable[[], Awaitable[Any]] | None = None,
        on_event: Callable[[dict[str, Any]], Awaitable[Any]] | None = None,
    ) -> None:
        if self._task is None or self._task.done():
            self._stop_event = asyncio.Event()
            self._task = asyncio.create_task(
                self.run_forever(on_reconnect=on_reconnect, on_event=on_event)
            )

    async def stop(self) -> None:
        self._stop_event.set()
        self.connected = False
        if self._task is not None and not self._task.done():
            self._task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await self._task
        self._task = None


class BinanceLiveBroker(BaseBroker):
    """Binance Spot Live & Testnet adapter with Decimal filters, WS API v3, and -1007 recovery."""

    broker_id = "binance"
    display_name = "Binance Spot Live / Testnet"
    supported_asset_classes = ("CRYPTO",)

    LIVE_BASE_URL = "https://api.binance.com"
    TESTNET_BASE_URL = "https://testnet.binance.vision"

    def __init__(
        self,
        *,
        api_key: str = "",
        api_secret: str = "",
        testnet: bool = True,
        recv_window: int = 5000,
        filter_ttl_seconds: float = 300.0,
    ) -> None:
        self.api_key = api_key.strip()
        self.api_secret = api_secret.strip()
        self.testnet = testnet
        self.recv_window = recv_window
        self.filter_ttl_seconds = filter_ttl_seconds
        self.base_url = self.TESTNET_BASE_URL if testnet else self.LIVE_BASE_URL
        self.time_offset_ms = 0
        self._connected = False
        self._symbol_filters: dict[str, tuple[float, dict[str, str]]] = {}
        self.last_used_weight_1m: int = 0
        self.last_order_count_10s: int = 0
        self.user_stream: BinanceUserDataStream | None = None

    def environment_label(self) -> str:
        return "BINANCE_TESTNET" if self.testnet else "BINANCE_LIVE"

    def validate_environment_isolation(self) -> None:
        expected_base = self.TESTNET_BASE_URL if self.testnet else self.LIVE_BASE_URL
        if self.base_url != expected_base:
            raise BrokerAuthError(
                f"Binance environment mismatch ({self.environment_label()} vs {self.base_url})."
            )
        if not self.testnet and "testnet" in self.api_key.lower():
            raise BrokerAuthError("Refusing Testnet-labeled API key inside BINANCE_LIVE adapter.")

    def _require_credentials(self) -> None:
        self.validate_environment_isolation()
        if not self.api_key or not self.api_secret:
            raise BrokerAuthError(
                "Binance API key and secret are required for authenticated calls."
            )

    def sign_sorted_params(self, params: dict[str, Any]) -> str:
        """Sort query parameters alphabetically and sign using HMAC-SHA256."""
        items = sorted((str(k), str(v)) for k, v in params.items() if v is not None)
        query = urlencode(items)
        signature = hmac.new(
            self.api_secret.encode("utf-8"),
            query.encode("utf-8"),
            hashlib.sha256,
        ).hexdigest()
        return f"{query}&signature={signature}"

    def _signed_timestamp(self) -> int:
        return int(time.time() * 1000) + self.time_offset_ms

    async def sync_time(self) -> int:
        """Measure and store Binance server clock offset in milliseconds."""
        async with httpx.AsyncClient(timeout=8.0) as client:
            resp = await client.get(f"{self.base_url}/api/v3/time")
        if resp.status_code >= 400:
            raise BrokerError(f"Binance time sync failed ({resp.status_code}): {resp.text}")
        server_time = int(resp.json()["serverTime"])
        local_time = int(time.time() * 1000)
        self.time_offset_ms = server_time - local_time
        return self.time_offset_ms

    async def get_symbol_filters(self, symbol: str) -> dict[str, str]:
        clean = symbol.strip().upper().replace("/", "").replace("-", "")
        now_mono = time.monotonic()
        cached = self._symbol_filters.get(clean)
        if isinstance(cached, dict):
            return cached
        if isinstance(cached, tuple) and (now_mono - cached[0]) < self.filter_ttl_seconds:
            return cached[1]

        async with httpx.AsyncClient(timeout=8.0) as client:
            resp = await client.get(
                f"{self.base_url}/api/v3/exchangeInfo",
                params={"symbol": clean},
            )
        if resp.status_code >= 400:
            raise BrokerError(f"Binance exchangeInfo failed ({resp.status_code}): {resp.text}")

        data = resp.json()
        symbols = data.get("symbols", [])
        if not symbols:
            raise BrokerError(f"Symbol '{clean}' not found in Binance exchangeInfo.")

        filters: dict[str, str] = {
            "stepSize": "0.000001",
            "minQty": "0.0",
            "tickSize": "0.01",
            "minNotional": "0.0",
        }
        for flt in symbols[0].get("filters", []):
            ftype = flt.get("filterType")
            if ftype == "LOT_SIZE":
                filters["stepSize"] = str(flt.get("stepSize", "0.000001"))
                filters["minQty"] = str(flt.get("minQty", "0.0"))
                filters["maxQty"] = str(flt.get("maxQty", "0.0"))
            elif ftype == "MARKET_LOT_SIZE":
                filters["marketStepSize"] = str(flt.get("stepSize", filters["stepSize"]))
                filters["marketMinQty"] = str(flt.get("minQty", filters["minQty"]))
                filters["marketMaxQty"] = str(flt.get("maxQty", "0.0"))
            elif ftype == "PRICE_FILTER":
                filters["tickSize"] = str(flt.get("tickSize", "0.01"))
            elif ftype in {"NOTIONAL", "MIN_NOTIONAL"}:
                filters["minNotional"] = str(flt.get("minNotional", "0.0"))

        self._symbol_filters[clean] = (now_mono, filters)
        return filters

    async def quantize_order(
        self,
        order: BrokerOrderRequest,
        *,
        reference_price: float | None = None,
    ) -> BrokerOrderRequest:
        clean_symbol = order.symbol.strip().upper().replace("/", "").replace("-", "")
        filters = await self.get_symbol_filters(clean_symbol)
        q_qty, q_price, q_trigger = quantize_order_decimals(
            order=order,
            filters=filters,
            reference_price=reference_price,
        )
        updates: dict[str, Any] = {"qty": json_num(q_qty, places=Q8)}
        if q_price is not None:
            updates["price"] = json_num(q_price, places=Q8)
        if q_trigger is not None:
            updates["trigger_price"] = json_num(q_trigger, places=Q8)
        return order.model_copy(update=updates)

    def _record_rate_headers(self, resp: httpx.Response) -> None:
        weight = resp.headers.get("X-MBX-USED-WEIGHT-1M") or resp.headers.get(
            "x-mbx-used-weight-1m"
        )
        if weight is not None and weight.isdigit():
            self.last_used_weight_1m = int(weight)
        order_cnt = resp.headers.get("X-MBX-ORDER-COUNT-10S") or resp.headers.get(
            "x-mbx-order-count-10s"
        )
        if order_cnt is not None and order_cnt.isdigit():
            self.last_order_count_10s = int(order_cnt)

    async def connect(self) -> BrokerHealth:
        self._require_credentials()
        start = time.perf_counter()
        await self.sync_time()
        await self.get_balances()
        self.user_stream = BinanceUserDataStream(
            api_key=self.api_key,
            api_secret=self.api_secret,
            testnet=self.testnet,
            time_offset_ms=self.time_offset_ms,
        )
        self._connected = True
        latency = round((time.perf_counter() - start) * 1000.0, 2)
        return BrokerHealth(
            broker=self.broker_id,
            connected=True,
            environment="testnet" if self.testnet else "live",
            latency_ms=latency,
            message=(
                f"{self.environment_label()} connected (clock drift {self.time_offset_ms:+d} ms)."
            ),
            checked_at=datetime.now(UTC),
        )

    async def disconnect(self) -> None:
        self._connected = False
        if self.user_stream is not None:
            await self.user_stream.stop()

    async def _signed_request(
        self,
        method: str,
        path: str,
        params: dict[str, Any] | None = None,
    ) -> httpx.Response:
        self._require_credentials()
        if self.last_used_weight_1m >= 5400:
            await asyncio.sleep(0.25)

        payload: dict[str, Any] = dict(params or {})
        payload["recvWindow"] = self.recv_window
        payload["timestamp"] = self._signed_timestamp()
        signed_qs = self.sign_sorted_params(payload)
        headers = {"X-MBX-APIKEY": self.api_key}
        url = f"{self.base_url}{path}?{signed_qs}"
        async with httpx.AsyncClient(timeout=10.0) as client:
            resp = await client.request(method.upper(), url, headers=headers)
        self._record_rate_headers(resp)
        if resp.status_code in {418, 429}:
            retry_after = float(resp.headers.get("Retry-After", "1.0") or "1.0")
            await asyncio.sleep(min(retry_after, 3.0))
        return resp

    async def get_balances(self) -> list[BrokerBalance]:
        resp = await self._signed_request("GET", "/api/v3/account")
        if resp.status_code >= 400:
            raise BrokerError(f"Binance account error ({resp.status_code}): {resp.text}")
        balances: list[BrokerBalance] = []
        for item in resp.json().get("balances", []):
            free_d = dec(item.get("free", "0"))
            locked_d = dec(item.get("locked", "0"))
            total_d = free_d + locked_d
            if total_d > ZERO:
                balances.append(
                    BrokerBalance(
                        asset=str(item["asset"]),
                        free=json_num(free_d, places=Q8),
                        locked=json_num(locked_d, places=Q8),
                        total=json_num(total_d, places=Q8),
                    )
                )
        return balances

    async def get_positions(self) -> list[BrokerPosition]:
        balances = await self.get_balances()
        positions: list[BrokerPosition] = []
        for bal in balances:
            if bal.asset in {"USDT", "USDC", "BUSD", "FDUSD"}:
                continue
            positions.append(
                BrokerPosition(
                    symbol=f"{bal.asset}USDT",
                    side="LONG",
                    qty=bal.total,
                    avg_entry_price=0.0,
                    product="SPOT",
                    exchange_segment="CRYPTO",
                )
            )
        return positions

    async def get_open_orders(self) -> list[BrokerOrderResult]:
        if not (self.api_key and self.api_secret):
            return []
        resp = await self._signed_request("GET", "/api/v3/openOrders")
        if resp.status_code >= 400:
            raise BrokerError(f"Binance openOrders error ({resp.status_code}): {resp.text}")
        rows = resp.json() if isinstance(resp.json(), list) else []
        return [self._parse_order_response(row) for row in rows]

    async def get_order_by_client_id(
        self,
        client_order_id: str,
        symbol: str | None = None,
    ) -> BrokerOrderResult | None:
        if not symbol or not (self.api_key and self.api_secret):
            return await super().get_order_by_client_id(client_order_id, symbol=symbol)
        clean_symbol = symbol.strip().upper().replace("/", "").replace("-", "")
        resp = await self._signed_request(
            "GET",
            "/api/v3/order",
            {"symbol": clean_symbol, "origClientOrderId": client_order_id},
        )
        if resp.status_code == 200:
            return self._parse_order_response(resp.json())
        return None

    async def _reconcile_timeout_order(
        self,
        *,
        symbol: str,
        client_order_id: str,
        requested_qty: Decimal | float,
        side: str,
        order_type: str,
    ) -> BrokerOrderResult:
        """Query order state after a -1007 TIMEOUT to prevent duplicate submission."""
        for attempt in range(3):
            resp = await self._signed_request(
                "GET",
                "/api/v3/order",
                {"symbol": symbol, "origClientOrderId": client_order_id},
            )
            if resp.status_code == 200:
                return self._parse_order_response(resp.json(), fallback_qty=requested_qty)
            if attempt < 2:
                await asyncio.sleep(0.35 * (attempt + 1))

        raise BrokerTimeoutError(
            f"Binance -1007 TIMEOUT on {side} {order_type} {symbol} "
            f"(clientOrderId={client_order_id}) and order could not be reconciled."
        )

    def _parse_order_response(
        self, data: dict[str, Any], *, fallback_qty: Decimal | float = ZERO
    ) -> BrokerOrderResult:
        raw_status = str(data.get("status", "NEW")).upper()
        status_map = {
            "NEW": "OPEN",
            "PARTIALLY_FILLED": "PARTIALLY_FILLED",
            "FILLED": "FILLED",
            "CANCELED": "CANCELLED",
            "CANCELLED": "CANCELLED",
            "REJECTED": "REJECTED",
            "EXPIRED": "CANCELLED",
        }
        executed_qty_d = dec(data.get("executedQty", "0"))
        cum_quote_d = dec(data.get("cummulativeQuoteQty", "0"))
        avg_px_d = (
            (cum_quote_d / executed_qty_d)
            if executed_qty_d > ZERO and cum_quote_d > ZERO
            else None
        )
        if avg_px_d is None and data.get("price") and dec(data["price"]) > ZERO:
            avg_px_d = dec(data["price"])

        orig_qty_d = dec(data.get("origQty") or fallback_qty)
        return BrokerOrderResult(
            broker=self.broker_id,
            order_id=str(data.get("orderId", "")),
            client_order_id=data.get("clientOrderId"),
            symbol=str(data.get("symbol", "")),
            side=str(data.get("side", "BUY")).upper(),  # type: ignore[arg-type]
            order_type=str(data.get("type", "MARKET")).upper(),
            status=status_map.get(raw_status, raw_status),
            qty=json_num(orig_qty_d, places=Q8),
            filled_qty=json_num(executed_qty_d, places=Q8),
            avg_fill_price=json_num(avg_px_d, places=Q8) if avg_px_d is not None else None,
            message=f"Binance status={raw_status}",
            raw=data,
        )

    async def place_order(self, order: BrokerOrderRequest) -> BrokerOrderResult:
        clean_symbol = order.symbol.strip().upper().replace("/", "").replace("-", "")
        filters = await self.get_symbol_filters(clean_symbol)
        q_qty, q_price, q_trigger = quantize_order_decimals(order=order, filters=filters)

        client_order_id = order.client_order_id or f"ql-{uuid.uuid4().hex[:20]}"
        params: dict[str, Any] = {
            "symbol": clean_symbol,
            "side": order.side.upper(),
            "quantity": format_decimal_str(q_qty),
            "newClientOrderId": client_order_id,
        }

        norm_type = order.order_type.upper()
        if norm_type in {"L", "LIMIT"}:
            if q_price is None:
                raise BrokerError("LIMIT order requires price.")
            params["type"] = "LIMIT"
            params["timeInForce"] = "GTC"
            params["price"] = format_decimal_str(q_price)
        elif norm_type in {"SL", "STOP_LOSS"}:
            if q_trigger is None:
                raise BrokerError("STOP_LOSS order requires trigger_price.")
            params["type"] = "STOP_LOSS"
            params["stopPrice"] = format_decimal_str(q_trigger)
        else:
            params["type"] = "MARKET"

        try:
            resp = await self._signed_request("POST", "/api/v3/order", params)
        except httpx.TimeoutException:
            return await self._reconcile_timeout_order(
                symbol=clean_symbol,
                client_order_id=client_order_id,
                requested_qty=q_qty,
                side=order.side,
                order_type=params["type"],
            )

        if resp.status_code >= 400:
            err_body: dict[str, Any] = {}
            try:
                err_body = resp.json()
            except Exception as exc:
                logger.debug("Non-JSON Binance error payload: %s", exc)
                err_body = {}
            if err_body.get("code") == -1007 or "-1007" in resp.text:
                return await self._reconcile_timeout_order(
                    symbol=clean_symbol,
                    client_order_id=client_order_id,
                    requested_qty=q_qty,
                    side=order.side,
                    order_type=params["type"],
                )
            raise BrokerError(f"Binance order rejected ({resp.status_code}): {resp.text}")

        return self._parse_order_response(resp.json(), fallback_qty=q_qty)

    async def modify_order(
        self,
        order_id: str,
        changes: BrokerOrderModifyRequest,
    ) -> BrokerOrderResult:
        if not changes.symbol:
            raise BrokerError("Binance cancel-replace requires symbol.")
        clean_symbol = changes.symbol.strip().upper().replace("/", "").replace("-", "")
        filters = await self.get_symbol_filters(clean_symbol)

        qty_val = round_to_step(changes.qty or 0.0, filters["stepSize"])
        if qty_val <= 0:
            raise BrokerError("modify_order requires a valid positive qty.")

        params: dict[str, Any] = {
            "symbol": clean_symbol,
            "cancelOrderId": order_id,
            "cancelReplaceMode": "STOP_ON_FAILURE",
            "side": "BUY",
            "type": (changes.order_type or "LIMIT").upper(),
            "quantity": format_decimal_str(qty_val),
        }
        if changes.price is not None:
            params["timeInForce"] = "GTC"
            params["price"] = format_decimal_str(round_to_step(changes.price, filters["tickSize"]))

        resp = await self._signed_request("POST", "/api/v3/order/cancelReplace", params)
        if resp.status_code >= 400:
            raise BrokerError(f"Binance modify_order failed ({resp.status_code}): {resp.text}")
        new_resp = resp.json().get("newOrderResponse") or resp.json()
        return self._parse_order_response(new_resp, fallback_qty=qty_val)

    async def cancel_order(
        self,
        order_id: str,
        symbol: str | None = None,
    ) -> BrokerOrderResult:
        if not symbol:
            raise BrokerError("Binance cancel_order requires symbol.")
        clean_symbol = symbol.strip().upper().replace("/", "").replace("-", "")
        resp = await self._signed_request(
            "DELETE",
            "/api/v3/order",
            {"symbol": clean_symbol, "orderId": order_id},
        )
        if resp.status_code >= 400:
            raise BrokerError(f"Binance cancel_order failed ({resp.status_code}): {resp.text}")
        return self._parse_order_response(resp.json())

    async def get_order_book(self, symbol: str, depth: int = 10) -> OrderBookSnapshot:
        clean_symbol = symbol.strip().upper().replace("/", "").replace("-", "")
        limit = max(5, min(depth, 100))
        async with httpx.AsyncClient(timeout=8.0) as client:
            resp = await client.get(
                f"{self.base_url}/api/v3/depth",
                params={"symbol": clean_symbol, "limit": limit},
            )
        if resp.status_code >= 400:
            raise BrokerError(f"Binance depth failed ({resp.status_code}): {resp.text}")

        data = resp.json()
        bids: list[OrderBookLevel] = []
        asks: list[OrderBookLevel] = []
        bid_cum_d = ZERO
        ask_cum_d = ZERO
        for px_str, qty_str in data.get("bids", [])[:depth]:
            px_d, qty_d = dec(px_str), dec(qty_str)
            bid_cum_d += qty_d
            bids.append(
                OrderBookLevel(
                    price=json_num(px_d, places=Q8),
                    size=json_num(qty_d, places=Q8),
                    total=json_num(bid_cum_d, places=Q6),
                )
            )
        for px_str, qty_str in data.get("asks", [])[:depth]:
            px_d, qty_d = dec(px_str), dec(qty_str)
            ask_cum_d += qty_d
            asks.append(
                OrderBookLevel(
                    price=json_num(px_d, places=Q8),
                    size=json_num(qty_d, places=Q8),
                    total=json_num(ask_cum_d, places=Q6),
                )
            )

        spread = (
            json_num(dec(asks[0].price) - dec(bids[0].price), places=Q6)
            if bids and asks
            else 0.0
        )
        return OrderBookSnapshot(symbol=clean_symbol, spread=spread, bids=bids, asks=asks)

    async def health_check(self) -> BrokerHealth:
        start = time.perf_counter()
        try:
            self.validate_environment_isolation()
            offset = await self.sync_time()
            latency = round((time.perf_counter() - start) * 1000.0, 2)
            return BrokerHealth(
                broker=self.broker_id,
                connected=True,
                environment="testnet" if self.testnet else "live",
                latency_ms=latency,
                message=(
                    f"{self.environment_label()} reachable "
                    f"(clock offset {offset:+d} ms, weight1m={self.last_used_weight_1m})."
                ),
                checked_at=datetime.now(UTC),
            )
        except Exception as exc:
            return BrokerHealth(
                broker=self.broker_id,
                connected=False,
                environment="testnet" if self.testnet else "live",
                message=str(exc),
                checked_at=datetime.now(UTC),
            )
