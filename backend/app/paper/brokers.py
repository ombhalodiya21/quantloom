from __future__ import annotations

import hashlib
import hmac
import time
from dataclasses import dataclass
from urllib.parse import urlencode

import httpx

from ..quant.decimal_utils import Q8, ZERO, dec, json_num


class PaperBrokerError(RuntimeError):
    """Raised when an external sandbox broker rejects an order or lacks credentials."""


@dataclass(slots=True)
class BrokerOrderReceipt:
    broker_mode: str
    external_order_id: str | None
    status: str  # OPEN | FILLED | CANCELLED | REJECTED
    filled_qty: float = 0.0
    avg_fill_price: float | None = None
    message: str = ""


class BinanceTestnetBroker:
    """Binance Spot Testnet REST/WebSocket execution adapter."""

    REST_BASE_URL = "https://testnet.binance.vision"
    WS_API_URL = "wss://ws-api.testnet.binance.vision/ws-api/v3"

    def __init__(self, api_key: str = "", api_secret: str = "") -> None:
        self.api_key = api_key.strip()
        self.api_secret = api_secret.strip()

    def is_configured(self, api_key: str = "", api_secret: str = "") -> bool:
        key = (api_key or self.api_key).strip()
        secret = (api_secret or self.api_secret).strip()
        return bool(key and secret)

    def _sign_params(self, params: dict[str, str], secret: str) -> str:
        query = urlencode(params)
        sig = hmac.new(secret.encode("utf-8"), query.encode("utf-8"), hashlib.sha256).hexdigest()
        return f"{query}&signature={sig}"

    async def place_order(
        self,
        *,
        symbol: str,
        side: str,
        order_type: str,
        qty: float,
        limit_price: float | None = None,
        stop_price: float | None = None,
        api_key: str = "",
        api_secret: str = "",
    ) -> BrokerOrderReceipt:
        key = (api_key or self.api_key).strip()
        secret = (api_secret or self.api_secret).strip()
        if not key or not secret:
            raise PaperBrokerError(
                "Binance Spot Testnet keys are not configured. "
                "Add Testnet keys in Broker Settings or .env."
            )

        clean_symbol = symbol.strip().upper().replace("/", "").replace("-", "")
        params: dict[str, str] = {
            "symbol": clean_symbol,
            "side": side.upper(),
            "quantity": f"{qty:.6f}".rstrip("0").rstrip("."),
            "timestamp": str(int(time.time() * 1000)),
        }
        if order_type == "LIMIT":
            if limit_price is None:
                raise PaperBrokerError("LIMIT order requires limit_price for Binance Testnet.")
            params["type"] = "LIMIT"
            params["timeInForce"] = "GTC"
            params["price"] = f"{limit_price:.8f}".rstrip("0").rstrip(".")
        elif order_type == "STOP_LOSS":
            if stop_price is None:
                raise PaperBrokerError("STOP_LOSS order requires stop_price for Binance Testnet.")
            params["type"] = "STOP_LOSS"
            params["stopPrice"] = f"{stop_price:.8f}".rstrip("0").rstrip(".")
        else:
            params["type"] = "MARKET"

        signed_qs = self._sign_params(params, secret)
        headers = {"X-MBX-APIKEY": key}
        async with httpx.AsyncClient(timeout=10.0) as client:
            resp = await client.post(
                f"{self.REST_BASE_URL}/api/v3/order?{signed_qs}",
                headers=headers,
            )

        if resp.status_code >= 400:
            raise PaperBrokerError(f"Binance Testnet error ({resp.status_code}): {resp.text}")

        data = resp.json()
        raw_status = str(data.get("status", "NEW")).upper()
        status = "FILLED" if raw_status == "FILLED" else "OPEN"
        executed_qty_d = dec(data.get("executedQty", "0"))
        cum_quote_d = dec(data.get("cummulativeQuoteQty", "0"))
        avg_px_d = (cum_quote_d / executed_qty_d) if executed_qty_d > ZERO else None

        return BrokerOrderReceipt(
            broker_mode="binance_testnet",
            external_order_id=str(data.get("orderId", "")),
            status=status,
            filled_qty=json_num(executed_qty_d, places=Q8),
            avg_fill_price=json_num(avg_px_d, places=Q8) if avg_px_d is not None else None,
            message=f"Binance Testnet order accepted ({raw_status}).",
        )

    async def cancel_order(
        self,
        *,
        symbol: str,
        external_order_id: str,
        api_key: str = "",
        api_secret: str = "",
    ) -> None:
        key = (api_key or self.api_key).strip()
        secret = (api_secret or self.api_secret).strip()
        if not key or not secret:
            raise PaperBrokerError("Binance Spot Testnet keys are not configured.")

        clean_symbol = symbol.strip().upper().replace("/", "").replace("-", "")
        params = {
            "symbol": clean_symbol,
            "orderId": external_order_id,
            "timestamp": str(int(time.time() * 1000)),
        }
        signed_qs = self._sign_params(params, secret)
        async with httpx.AsyncClient(timeout=10.0) as client:
            resp = await client.delete(
                f"{self.REST_BASE_URL}/api/v3/order?{signed_qs}",
                headers={"X-MBX-APIKEY": key},
            )
        if resp.status_code >= 400:
            raise PaperBrokerError(
                f"Binance Testnet cancel failed ({resp.status_code}): {resp.text}"
            )


class AlpacaPaperBroker:
    """Alpaca Paper Trading API v2 execution adapter."""

    REST_BASE_URL = "https://paper-api.alpaca.markets"

    def __init__(self, api_key: str = "", api_secret: str = "") -> None:
        self.api_key = api_key.strip()
        self.api_secret = api_secret.strip()

    def is_configured(self, api_key: str = "", api_secret: str = "") -> bool:
        key = (api_key or self.api_key).strip()
        secret = (api_secret or self.api_secret).strip()
        return bool(key and secret)

    async def place_order(
        self,
        *,
        symbol: str,
        side: str,
        order_type: str,
        qty: float,
        limit_price: float | None = None,
        stop_price: float | None = None,
        take_profit_price: float | None = None,
        stop_loss_price: float | None = None,
        api_key: str = "",
        api_secret: str = "",
    ) -> BrokerOrderReceipt:
        key = (api_key or self.api_key).strip()
        secret = (api_secret or self.api_secret).strip()
        if not key or not secret:
            raise PaperBrokerError(
                "Alpaca Paper Trading keys are not configured. "
                "Add Alpaca Paper keys in Broker Settings or .env."
            )

        payload: dict[str, object] = {
            "symbol": symbol.strip().upper(),
            "qty": str(qty),
            "side": side.lower(),
            "time_in_force": "gtc" if "/" in symbol or symbol.endswith("USDT") else "day",
        }

        if order_type == "BRACKET":
            payload["type"] = "limit" if limit_price is not None else "market"
            payload["order_class"] = "bracket"
            if limit_price is not None:
                payload["limit_price"] = str(limit_price)
            if take_profit_price is not None:
                payload["take_profit"] = {"limit_price": str(take_profit_price)}
            if stop_loss_price is not None:
                payload["stop_loss"] = {"stop_price": str(stop_loss_price)}
        elif order_type == "LIMIT":
            if limit_price is None:
                raise PaperBrokerError("LIMIT order requires limit_price for Alpaca Paper API.")
            payload["type"] = "limit"
            payload["limit_price"] = str(limit_price)
        elif order_type == "STOP_LOSS":
            if stop_price is None:
                raise PaperBrokerError("STOP_LOSS order requires stop_price for Alpaca Paper API.")
            payload["type"] = "stop"
            payload["stop_price"] = str(stop_price)
        else:
            payload["type"] = "market"

        headers = {
            "APCA-API-KEY-ID": key,
            "APCA-API-SECRET-KEY": secret,
        }
        async with httpx.AsyncClient(timeout=10.0) as client:
            resp = await client.post(
                f"{self.REST_BASE_URL}/v2/orders",
                json=payload,
                headers=headers,
            )

        if resp.status_code >= 400:
            raise PaperBrokerError(f"Alpaca Paper error ({resp.status_code}): {resp.text}")

        data = resp.json()
        raw_status = str(data.get("status", "accepted")).lower()
        status = "FILLED" if raw_status == "filled" else "OPEN"
        filled_qty_d = dec(data.get("filled_qty", "0"))
        avg_px_raw = data.get("filled_avg_price")
        avg_px_d = dec(avg_px_raw) if avg_px_raw is not None else None

        return BrokerOrderReceipt(
            broker_mode="alpaca_paper",
            external_order_id=str(data.get("id", "")),
            status=status,
            filled_qty=json_num(filled_qty_d, places=Q8),
            avg_fill_price=json_num(avg_px_d, places=Q8) if avg_px_d is not None else None,
            message=f"Alpaca Paper order submitted ({raw_status}).",
        )

    async def cancel_order(
        self,
        *,
        external_order_id: str,
        api_key: str = "",
        api_secret: str = "",
    ) -> None:
        key = (api_key or self.api_key).strip()
        secret = (api_secret or self.api_secret).strip()
        if not key or not secret:
            raise PaperBrokerError("Alpaca Paper Trading keys are not configured.")

        async with httpx.AsyncClient(timeout=10.0) as client:
            resp = await client.delete(
                f"{self.REST_BASE_URL}/v2/orders/{external_order_id}",
                headers={
                    "APCA-API-KEY-ID": key,
                    "APCA-API-SECRET-KEY": secret,
                },
            )
        if resp.status_code >= 400:
            raise PaperBrokerError(f"Alpaca Paper cancel failed ({resp.status_code}): {resp.text}")
