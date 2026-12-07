"""Mailpit/SMTP email service with local Dev Mock Inbox fallback."""

from __future__ import annotations

import asyncio
import logging
import smtplib
from email.message import EmailMessage
from pathlib import Path
from ssl import create_default_context
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from ..config import settings
from ..logging_security import scrub_secrets
from .inbox import record_dev_inbox_message

logger = logging.getLogger("quantloom.notifications.email")
_LOCAL_PREVIEW_PATH = Path(__file__).resolve().parents[3] / ".local_dev_emails.log"


async def send_notification_email(
    *,
    to_email: str,
    subject: str,
    plain_body: str,
    html_body: str | None = None,
    event_type: str = "EMAIL_NOTIFICATION",
    severity: str = "INFO",
    session_factory: async_sessionmaker[AsyncSession] | None = None,
) -> dict[str, Any]:
    """Send an email over configured SMTP (including local Mailpit), or record in Dev Mock Inbox."""
    clean_subject = scrub_secrets(subject)
    clean_plain = scrub_secrets(plain_body)
    smtp_host = settings.smtp_host.strip()

    if not smtp_host:
        try:
            with _LOCAL_PREVIEW_PATH.open("a", encoding="utf-8") as preview:
                preview.write(f"To: {to_email}\nSubject: {clean_subject}\n\n{clean_plain}\n\n")
        except Exception:
            pass
        entry = await record_dev_inbox_message(
            channel="email_dev_mock",
            event_type=event_type,
            severity=severity,
            recipient=to_email,
            subject=clean_subject,
            body=clean_plain,
            delivered_live=False,
            session_factory=session_factory,
        )
        return {
            "channel": "email",
            "mode": "dev_mock",
            "ok": True,
            "delivered_live": False,
            "inbox_id": entry["id"],
        }

    message = EmailMessage()
    message["Subject"] = clean_subject
    message["From"] = settings.smtp_from or "noreply@quantloom.local"
    message["To"] = to_email
    message.set_content(clean_plain)
    if html_body:
        message.add_alternative(html_body, subtype="html")

    def _deliver() -> None:
        with smtplib.SMTP(smtp_host, settings.smtp_port, timeout=15) as client:
            # Skip STARTTLS on plain local Mailpit ports unless credentials are provided
            is_local_mailpit = (
                smtp_host in {"localhost", "127.0.0.1", "mailpit"} and not settings.smtp_user
            )
            if settings.smtp_use_tls and not is_local_mailpit:
                client.starttls(context=create_default_context())
            if settings.smtp_user:
                client.login(settings.smtp_user, settings.smtp_password)
            client.send_message(message)

    await asyncio.to_thread(_deliver)
    await record_dev_inbox_message(
        channel="email_smtp",
        event_type=event_type,
        severity=severity,
        recipient=to_email,
        subject=clean_subject,
        body=clean_plain,
        delivered_live=True,
        session_factory=session_factory,
    )
    return {
        "channel": "email",
        "mode": "smtp",
        "ok": True,
        "delivered_live": True,
    }
