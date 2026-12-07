"""Async, non-blocking multi-channel Alert & Notification Dispatcher."""

from __future__ import annotations

import asyncio
import logging
import time
import uuid
from collections import deque
from datetime import UTC, datetime, tzinfo
from typing import Any
from urllib.parse import urlparse
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

import httpx
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from ..config import settings
from ..logging_security import scrub_secrets
from ..risk.models import Notification, NotificationConfig, NotificationPreference
from ..risk.vault import FernetCredentialVault
from .email import send_notification_email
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


def _in_quiet_hours(
    *,
    start_hhmm: str | None,
    end_hhmm: str | None,
    timezone_name: str = "UTC",
    now_utc: datetime | None = None,
) -> bool:
    if not start_hhmm or not end_hhmm:
        return False
    tz: tzinfo = UTC
    try:
        tz = ZoneInfo(timezone_name)
    except (ZoneInfoNotFoundError, ValueError):
        tz = UTC
    cur = (now_utc or datetime.now(UTC)).astimezone(tz)
    cur_mins = cur.hour * 60 + cur.minute
    try:
        sh, sm = (int(x) for x in start_hhmm.split(":", 1))
        eh, em = (int(x) for x in end_hhmm.split(":", 1))
    except ValueError:
        return False
    start_mins = sh * 60 + sm
    end_mins = eh * 60 + em
    if start_mins <= end_mins:
        return start_mins <= cur_mins <= end_mins
    return cur_mins >= start_mins or cur_mins <= end_mins


class NotificationDispatcher:
    """Encrypts multi-channel secrets and routes alerts with preferences + quiet hours."""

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
        email_enabled: bool = False,
        sms_enabled: bool = False,
        telegram_bot_token: str = "",
        telegram_chat_id: str = "",
        webhook_url: str = "",
        webhook_kind: str = "generic",
        email_to: str = "",
        sms_to: str = "",
        sms_webhook_url: str = "",
        sms_api_key: str = "",
    ) -> dict[str, Any]:
        existing = await self.get_decrypted_config()
        payload: dict[str, str] = {}
        for k, val in (
            ("telegram_bot_token", telegram_bot_token),
            ("telegram_chat_id", telegram_chat_id),
            ("webhook_url", webhook_url),
            ("sms_webhook_url", sms_webhook_url),
            ("sms_api_key", sms_api_key),
        ):
            clean = val.strip() or existing.get(k, "")
            if clean:
                payload[k] = clean

        encrypted = self.vault.encrypt_dict(payload) if payload else None
        async with self.session_factory() as session:
            row = await session.get(NotificationConfig, "default")
            if row is None:
                row = NotificationConfig(id="default")
                session.add(row)
            row.telegram_enabled = bool(telegram_enabled)
            row.webhook_enabled = bool(webhook_enabled)
            row.email_enabled = bool(email_enabled)
            row.sms_enabled = bool(sms_enabled)
            row.email_to = email_to.strip() or row.email_to
            row.sms_to = sms_to.strip() or row.sms_to
            row.webhook_kind = webhook_kind.strip() or row.webhook_kind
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
                    "email_enabled": False,
                    "sms_enabled": False,
                    "telegram_configured": False,
                    "webhook_configured": False,
                    "email_configured": bool(settings.smtp_host.strip()),
                    "sms_configured": False,
                    "telegram_chat_id_masked": None,
                    "webhook_url_masked": None,
                    "webhook_kind": "generic",
                    "email_to": "",
                    "sms_to": "",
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
            sms_hook = secrets_map.get("sms_webhook_url", "")
            return {
                "telegram_enabled": row.telegram_enabled,
                "webhook_enabled": row.webhook_enabled,
                "email_enabled": bool(getattr(row, "email_enabled", False)),
                "sms_enabled": bool(getattr(row, "sms_enabled", False)),
                "telegram_configured": bool(tok and chat),
                "webhook_configured": bool(wh),
                "email_configured": bool(settings.smtp_host.strip() or row.email_to),
                "sms_configured": bool(sms_hook and row.sms_to),
                "telegram_chat_id_masked": (
                    f"...{chat[-4:]}" if len(chat) >= 4 else ("***" if chat else None)
                ),
                "webhook_url_masked": (
                    f"{wh[:24]}...{wh[-6:]}" if len(wh) > 32 else ("configured" if wh else None)
                ),
                "webhook_kind": getattr(row, "webhook_kind", "generic") or "generic",
                "email_to": getattr(row, "email_to", "") or "",
                "sms_to": getattr(row, "sms_to", "") or "",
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
        user_id: str | None = None,
        category: str = "SYSTEM",
        title: str | None = None,
        action_url: str | None = None,
    ) -> dict[str, Any]:
        """Persist in-app notification & deliver across enabled external channels."""
        if not bypass_limits:
            allowed, skip_reason = self._should_allow_locked(event_type, message)
            if not allowed:
                return {"sent": False, "skipped_reason": skip_reason, "deliveries": []}

        clean_msg = scrub_secrets(f"[{severity}] [{event_type}] {message}")
        clean_title = scrub_secrets(title or event_type.replace("_", " ").title())[:200]
        clean_body = scrub_secrets(message)

        async with self.session_factory() as session:
            row = await session.get(NotificationConfig, "default")
            pref: NotificationPreference | None = None
            if user_id:
                pref = await session.get(NotificationPreference, user_id)

            event_toggles = dict((pref.channels_json or {}).get(event_type, {})) if pref else {}
            in_quiet = (
                _in_quiet_hours(
                    start_hhmm=pref.quiet_hours_start,
                    end_hhmm=pref.quiet_hours_end,
                    timezone_name=pref.timezone,
                )
                if pref
                else False
            )

            allow_in_app = bool(event_toggles.get("in_app", True))
            if allow_in_app:
                session.add(
                    Notification(
                        id=str(uuid.uuid4()),
                        user_id=user_id,
                        category=category.upper(),
                        severity=severity.upper(),
                        title=clean_title,
                        body=clean_body,
                        action_url=action_url,
                    )
                )
                await session.commit()

            tg_on = bool(row.telegram_enabled) if row is not None else False
            wh_on = bool(row.webhook_enabled) if row is not None else False
            em_on = bool(getattr(row, "email_enabled", False)) if row is not None else False
            sms_on = bool(getattr(row, "sms_enabled", False)) if row is not None else False
            email_to = getattr(row, "email_to", "") if row is not None else ""
            sms_to = getattr(row, "sms_to", "") if row is not None else ""
            wh_kind = getattr(row, "webhook_kind", "generic") if row is not None else "generic"
            secrets_map: dict[str, str] = {}
            if row is not None and row.encrypted_secrets:
                try:
                    secrets_map = self.vault.decrypt_dict(row.encrypted_secrets)
                except Exception as exc:
                    logger.warning("Failed decrypting notification config during dispatch: %s", exc)

        if in_quiet and severity.upper() != "CRITICAL":
            return {
                "sent": False,
                "skipped_reason": "quiet_hours",
                "in_app_saved": allow_in_app,
                "deliveries": [],
            }

        def _pref_allows(ch: str, default: bool = True) -> bool:
            return bool(event_toggles.get(ch, default))

        deliveries: list[dict[str, Any]] = []
        env_tg_tok = settings.telegram_bot_token.strip()
        env_tg_chat = settings.telegram_chat_id.strip()

        async with httpx.AsyncClient(timeout=5.0) as client:
            if _pref_allows("telegram") and tg_on:
                bot_token = secrets_map.get("telegram_bot_token") or env_tg_tok
                chat_id = secrets_map.get("telegram_chat_id") or env_tg_chat
                if bot_token and chat_id:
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
            elif _pref_allows("telegram") and env_tg_tok and env_tg_chat:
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

            if _pref_allows("webhook") and wh_on and secrets_map.get("webhook_url"):
                wh_url = secrets_map["webhook_url"]
                parsed_wh = urlparse(wh_url)
                wh_host = (parsed_wh.hostname or "").lower()
                wh_path = parsed_wh.path or ""
                is_discord_host = wh_host == "discord.com" or wh_host.endswith(".discord.com")
                try:
                    if wh_kind == "ntfy" or wh_host == "ntfy.sh" or wh_host.endswith(".ntfy.sh"):
                        prio = "high" if severity == "CRITICAL" else "default"
                        resp = await client.post(
                            wh_url,
                            content=clean_body.encode("utf-8"),
                            headers={"Title": clean_title, "Priority": prio},
                        )
                    elif wh_kind == "discord" or (
                        is_discord_host and wh_path.startswith("/api/webhooks")
                    ):
                        resp = await client.post(wh_url, json={"content": clean_msg})
                    elif wh_kind == "slack" or wh_host == "hooks.slack.com":
                        resp = await client.post(wh_url, json={"text": clean_msg})
                    else:
                        resp = await client.post(
                            wh_url,
                            json={
                                "source": "quantloom",
                                "severity": severity,
                                "event_type": event_type,
                                "title": clean_title,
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

            if _pref_allows("email") and em_on and email_to:
                deliveries.append(
                    await send_notification_email(
                        to_email=email_to,
                        subject=f"[QuantLoom] {clean_title}",
                        plain_body=clean_body,
                        event_type=event_type,
                        severity=severity,
                        session_factory=self.session_factory,
                    )
                )

            if _pref_allows("sms") and sms_on and sms_to and secrets_map.get("sms_webhook_url"):
                sms_url = secrets_map["sms_webhook_url"]
                headers = {}
                if secrets_map.get("sms_api_key"):
                    headers["authorization"] = secrets_map["sms_api_key"]
                try:
                    resp = await client.post(
                        sms_url,
                        json={"to": sms_to, "message": clean_msg[:160]},
                        headers=headers,
                    )
                    deliveries.append(
                        {"channel": "sms", "ok": resp.status_code < 400, "status": resp.status_code}
                    )
                except Exception as exc:
                    deliveries.append(
                        {"channel": "sms", "ok": False, "error": scrub_secrets(str(exc))}
                    )

        if not deliveries:
            await record_dev_inbox_message(
                channel="telegram_dev_mock",
                event_type=event_type,
                severity=severity,
                recipient="dev_mock_chat",
                subject=clean_title,
                body=clean_msg,
                delivered_live=False,
                session_factory=self.session_factory,
            )

        record = {
            "event_type": event_type,
            "severity": severity,
            "message": clean_msg,
            "in_app_saved": allow_in_app,
            "deliveries": deliveries,
            "sent": any(d.get("ok") for d in deliveries),
        }
        self.sent_history.append(record)
        return record

    def emit_background(
        self,
        *,
        event_type: str,
        message: str,
        severity: str = "WARN",
        user_id: str | None = None,
        category: str = "SYSTEM",
        title: str | None = None,
        action_url: str | None = None,
    ) -> None:
        """Fire-and-forget non-blocking notification dispatch from execution hot paths."""
        try:
            task = asyncio.create_task(
                self.dispatch_alert(
                    event_type=event_type,
                    message=message,
                    severity=severity,
                    user_id=user_id,
                    category=category,
                    title=title,
                    action_url=action_url,
                )
            )
            self._bg_tasks.add(task)
            task.add_done_callback(self._bg_tasks.discard)
        except RuntimeError:
            logger.debug("Skipping background notification outside active event loop.")
