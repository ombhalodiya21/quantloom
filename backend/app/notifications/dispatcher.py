"""Async, non-blocking, rate-limited, deduplicated Telegram & Webhook notification dispatcher."""

from __future__ import annotations

import asyncio
import logging
import time
from collections import deque
from datetime import datetime
from typing import Any
from zoneinfo import ZoneInfo

import httpx
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from ..config import settings
from ..logging_security import scrub_secrets
from ..risk.models import NotificationConfig
from ..risk.vault import FernetCredentialVault
from .inbox import record_dev_inbox_message
from .telegram import send_telegram_alert

logger = logging.getLogger("quantloom.notifications")
IST_ZONE = ZoneInfo("Asia/Kolkata")


def check_ist_morning_reauth_due(
    *,
    session_state: str,
    session_ist_date: str | None,
    now_ist: datetime | None = None,
) -> bool:
    """Return True if time is >= 08:45 IST on a weekday and Kotak session is not ACTIVE today."""
    current = (now_ist or datetime.now(IST_ZONE)).astimezone(IST_ZONE)
    if current.weekday() >= 5:
        return False
    hhmm = current.hour * 100 + current.minute
    if hhmm < 845:
        return False
    today = current.date().isoformat()
    return not (session_state == "ACTIVE" and session_ist_date == today)


class NotificationDispatcher:
    """Encrypts notification channel secrets and sends rate-limited, deduped alerts."""

    def __init__(
        self,
        *,
        session_factory: async_sessionmaker[AsyncSession],
        vault: FernetCredentialVault,
        dedup_window_seconds: float = 60.0,
        max_per_minute: int = 10,
    ) -> None:
        self.session_factory = session_factory
        self.vault = vault
        self.dedup_window_seconds = dedup_window_seconds
        self.max_per_minute = max_per_minute
        self._dedup_cache: dict[tuple[str, str], float] = {}
        self._send_times: deque[float] = deque()
        self._bg_tasks: set[asyncio.Task[Any]] = set()
        self.sent_history: list[dict[str, Any]] = []

    async def save_config(
        self,
        *,
        telegram_enabled: bool,
        webhook_enabled: bool,
        telegram_bot_token: str = "",
        telegram_chat_id: str = "",
        webhook_url: str = "",
    ) -> dict[str, Any]:
        payload: dict[str, str] = {}
        existing = await self.get_decrypted_config()
        bot_tok = telegram_bot_token.strip() or existing.get("telegram_bot_token", "")
        chat_id = telegram_chat_id.strip() or existing.get("telegram_chat_id", "")
        wh_url = webhook_url.strip() or existing.get("webhook_url", "")
        if bot_tok:
            payload["telegram_bot_token"] = bot_tok
        if chat_id:
            payload["telegram_chat_id"] = chat_id
        if wh_url:
            payload["webhook_url"] = wh_url

        encrypted = self.vault.encrypt_dict(payload) if payload else None
        async with self.session_factory() as session:
            row = await session.get(NotificationConfig, "default")
            if row is None:
                row = NotificationConfig(id="default")
                session.add(row)
            row.telegram_enabled = bool(telegram_enabled)
            row.webhook_enabled = bool(webhook_enabled)
            row.encrypted_secrets = encrypted
            await session.commit()

        return await self.get_public_status()

    async def get_decrypted_config(self) -> dict[str, str]:
        async with self.session_factory() as session:
            row = await session.get(NotificationConfig, "default")
            if row is None or not row.encrypted_secrets:
                return {}
            try:
                return self.vault.decrypt_dict(row.encrypted_secrets)
            except Exception as exc:
                logger.warning("Failed decrypting notification config: %s", exc)
                return {}

    async def get_public_status(self) -> dict[str, Any]:
        async with self.session_factory() as session:
            row = await session.get(NotificationConfig, "default")
            if row is None:
                return {
                    "telegram_enabled": False,
                    "webhook_enabled": False,
                    "telegram_configured": False,
                    "webhook_configured": False,
                    "telegram_chat_id_masked": None,
                    "webhook_url_masked": None,
                }
            secrets_map: dict[str, str] = {}
            if row.encrypted_secrets:
                try:
                    secrets_map = self.vault.decrypt_dict(row.encrypted_secrets)
                except Exception as exc:
                    logger.warning("Unable to inspect notification config: %s", exc)
            chat = secrets_map.get("telegram_chat_id", "")
            tok = secrets_map.get("telegram_bot_token", "")
            wh = secrets_map.get("webhook_url", "")
            return {
                "telegram_enabled": row.telegram_enabled,
                "webhook_enabled": row.webhook_enabled,
                "telegram_configured": bool(tok and chat),
                "webhook_configured": bool(wh),
                "telegram_chat_id_masked": (
                    f"...{chat[-4:]}" if len(chat) >= 4 else ("***" if chat else None)
                ),
                "webhook_url_masked": (
                    f"{wh[:24]}...{wh[-6:]}" if len(wh) > 32 else ("configured" if wh else None)
                ),
            }

    def _should_allow_locked(self, event_type: str, message: str) -> tuple[bool, str | None]:
        now = time.monotonic()
        key = (event_type, message)
        last = self._dedup_cache.get(key)
        if last is not None and (now - last) < self.dedup_window_seconds:
            return False, "deduplicated"
        while self._send_times and (now - self._send_times[0]) > 60.0:
            self._send_times.popleft()
        if len(self._send_times) >= self.max_per_minute:
            return False, "rate_limited"
        self._dedup_cache[key] = now
        self._send_times.append(now)
        return True, None

    async def dispatch_alert(
        self,
        *,
        event_type: str,
        message: str,
        severity: str = "INFO",
        bypass_limits: bool = False,
    ) -> dict[str, Any]:
        """Deliver alert over enabled channels asynchronously with HTTP timeout protection."""
        if not bypass_limits:
            allowed, skip_reason = self._should_allow_locked(event_type, message)
            if not allowed:
                return {"sent": False, "skipped_reason": skip_reason, "deliveries": []}

        async with self.session_factory() as session:
            row = await session.get(NotificationConfig, "default")
            tg_on = bool(row.telegram_enabled) if row is not None else False
            wh_on = bool(row.webhook_enabled) if row is not None else False
            secrets_map = (
                self.vault.decrypt_dict(row.encrypted_secrets)
                if (row is not None and row.encrypted_secrets)
                else {}
            )

        deliveries: list[dict[str, Any]] = []
        clean_msg = scrub_secrets(f"[{severity}] [{event_type}] {message}")
        env_tg_tok = settings.telegram_bot_token.strip()
        env_tg_chat = settings.telegram_chat_id.strip()

        async with httpx.AsyncClient(timeout=5.0) as client:
            if (
                tg_on
                and secrets_map.get("telegram_bot_token")
                and secrets_map.get("telegram_chat_id")
            ):
                bot_token = secrets_map["telegram_bot_token"]
                chat_id = secrets_map["telegram_chat_id"]
                url = f"https://api.telegram.org/bot{bot_token}/sendMessage"
                try:
                    resp = await client.post(url, json={"chat_id": chat_id, "text": clean_msg})
                    deliveries.append(
                        {
                            "channel": "telegram",
                            "ok": resp.status_code < 400,
                            "status": resp.status_code,
                        }
                    )
                except Exception as exc:
                    deliveries.append(
                        {"channel": "telegram", "ok": False, "error": scrub_secrets(str(exc))}
                    )
            elif env_tg_tok and env_tg_chat:
                deliveries.append(
                    await send_telegram_alert(
                        event_type=event_type,
                        message=message,
                        severity=severity,
                        bot_token=env_tg_tok,
                        chat_id=env_tg_chat,
                        session_factory=self.session_factory,
                    )
                )

            if wh_on and secrets_map.get("webhook_url"):
                wh_url = secrets_map["webhook_url"]
                try:
                    resp = await client.post(
                        wh_url,
                        json={
                            "source": "quantloom",
                            "severity": severity,
                            "event_type": event_type,
                            "message": clean_msg,
                        },
                    )
                    deliveries.append(
                        {
                            "channel": "webhook",
                            "ok": resp.status_code < 400,
                            "status": resp.status_code,
                        }
                    )
                except Exception as exc:
                    deliveries.append(
                        {"channel": "webhook", "ok": False, "error": scrub_secrets(str(exc))}
                    )

        if not deliveries:
            await record_dev_inbox_message(
                channel="telegram_dev_mock",
                event_type=event_type,
                severity=severity,
                recipient="dev_mock_chat",
                subject=f"Alert {event_type}",
                body=clean_msg,
                delivered_live=False,
                session_factory=self.session_factory,
            )
            if row is None:
                return {"sent": False, "skipped_reason": "unconfigured", "deliveries": []}

        record = {
            "event_type": event_type,
            "severity": severity,
            "message": clean_msg,
            "deliveries": deliveries,
            "sent": any(d.get("ok") for d in deliveries),
        }
        self.sent_history.append(record)
        return record

    def emit_background(self, *, event_type: str, message: str, severity: str = "WARN") -> None:
        """Fire-and-forget non-blocking notification dispatch from execution hot paths."""
        try:
            task = asyncio.create_task(
                self.dispatch_alert(event_type=event_type, message=message, severity=severity)
            )
            self._bg_tasks.add(task)
            task.add_done_callback(self._bg_tasks.discard)
        except RuntimeError:
            logger.debug("Skipping background notification outside active event loop.")
