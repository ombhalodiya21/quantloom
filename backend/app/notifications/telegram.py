"""Telegram Bot Markdown notification service with zero-config Dev Mock Inbox fallback."""

from __future__ import annotations

import logging
from typing import Any

import httpx
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from ..config import settings
from ..logging_security import scrub_secrets
from .inbox import record_dev_inbox_message

logger = logging.getLogger("quantloom.notifications.telegram")


def format_order_fill_alert(
    *, symbol: str, side: str, qty: float | str, price: float | str, venue: str = "PAPER"
) -> str:
    return (
        f"*QuantLoom Order Fill ({venue})*\n"
        f"• `{side}` `{qty}` `{symbol}` @ `{price}`"
    )


def format_risk_trip_alert(*, rule: str, detail: str) -> str:
    return f"*QuantLoom RiskManager Limit Trip*\n• Rule: `{rule}`\n• {detail}"


def format_kill_switch_alert(*, environment: str, reason: str) -> str:
    return (
        f"*EMERGENCY KILL SWITCH ENGAGED* (`{environment.upper()}`)\n"
        f"• Reason: {reason}"
    )


def format_daily_pnl_alert(
    *, equity: float | str, realized_pnl: float | str, currency: str = "USD"
) -> str:
    return (
        f"*QuantLoom Daily PnL Summary*\n"
        f"• Equity: `{equity} {currency}` | Realized PnL: `{realized_pnl} {currency}`"
    )


async def send_telegram_alert(
    *,
    event_type: str,
    message: str,
    severity: str = "INFO",
    bot_token: str | None = None,
    chat_id: str | None = None,
    session_factory: async_sessionmaker[AsyncSession] | None = None,
) -> dict[str, Any]:
    """Deliver Markdown alert via Telegram Bot API, or store in Dev Mock Inbox when unset."""
    tok = (bot_token if bot_token is not None else settings.telegram_bot_token).strip()
    target_chat = (chat_id if chat_id is not None else settings.telegram_chat_id).strip()
    clean_text = scrub_secrets(f"*[{severity}] [{event_type}]*\n{message}")

    if not tok or not target_chat:
        entry = await record_dev_inbox_message(
            channel="telegram_dev_mock",
            event_type=event_type,
            severity=severity,
            recipient="dev_mock_chat",
            subject=f"Telegram {event_type}",
            body=clean_text,
            delivered_live=False,
            session_factory=session_factory,
        )
        return {
            "channel": "telegram",
            "mode": "dev_mock",
            "ok": True,
            "delivered_live": False,
            "inbox_id": entry["id"],
        }

    url = f"https://api.telegram.org/bot{tok}/sendMessage"
    try:
        async with httpx.AsyncClient(timeout=8.0) as client:
            resp = await client.post(
                url,
                json={"chat_id": target_chat, "text": clean_text, "parse_mode": "Markdown"},
            )
        ok = resp.status_code < 400
        await record_dev_inbox_message(
            channel="telegram",
            event_type=event_type,
            severity=severity,
            recipient=f"...{target_chat[-4:]}" if len(target_chat) >= 4 else "***",
            subject=f"Telegram {event_type}",
            body=clean_text,
            delivered_live=ok,
            session_factory=session_factory,
        )
        return {
            "channel": "telegram",
            "mode": "live",
            "ok": ok,
            "status": resp.status_code,
            "delivered_live": ok,
        }
    except Exception as exc:
        err_kind = type(exc).__name__
        logger.warning("Telegram alert delivery failed (%s)", err_kind)
        await record_dev_inbox_message(
            channel="telegram",
            event_type=event_type,
            severity="ERROR",
            recipient="telegram",
            subject=f"Telegram {event_type} failed",
            body=f"{clean_text}\n[error: {err_kind}]",
            delivered_live=False,
            session_factory=session_factory,
        )
        return {
            "channel": "telegram",
            "mode": "live",
            "ok": False,
            "delivered_live": False,
            "error": f"Telegram delivery failed ({err_kind})",
        }
