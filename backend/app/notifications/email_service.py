"""Email delivery for account verification with a private local preview fallback."""

from __future__ import annotations

import asyncio
import logging
import smtplib
from email.message import EmailMessage
from html import escape
from pathlib import Path
from ssl import create_default_context

from ..config import settings
from .email import send_notification_email

logger = logging.getLogger("quantloom.email")
_LOCAL_PREVIEW_PATH = Path(__file__).resolve().parents[3] / ".local_dev_emails.log"


def _account_message(kind: str, name: str, link: str) -> tuple[str, str, str]:
    clean_name = escape(name)
    clean_link = escape(link, quote=True)
    is_verification = kind == "verify"
    subject = (
        "Verify your QuantLoom email" if is_verification else "Reset your QuantLoom password"
    )
    action = (
        "Verify your QuantLoom email address within 24 hours"
        if is_verification
        else "Reset your QuantLoom password within one hour"
    )
    plain = (
        f"Hello {name},\n\n{action}:\n{link}\n\nIf you did not request this, ignore this message."
    )
    btn_label = "Verify email address" if is_verification else "Reset password"
    html = (
        "<!doctype html><html><body>"
        f"<p>Hello {clean_name},</p>"
        f"<p>{escape(action)}.</p>"
        f'<p><a href="{clean_link}">{btn_label}</a></p>'
        "<p>If you did not request this, ignore this message.</p>"
        "</body></html>"
    )
    return subject, plain, html


async def send_account_email(*, kind: str, email: str, full_name: str, link: str) -> None:
    """Send an account email, or save its preview locally when SMTP is unset."""
    subject, plain, html = _account_message(kind, full_name, link)
    if not settings.smtp_host:
        with _LOCAL_PREVIEW_PATH.open("a", encoding="utf-8") as preview:
            preview.write(f"To: {email}\nSubject: {subject}\n\n{plain}\n\n")
        await send_notification_email(
            to_email=email,
            subject=subject,
            plain_body=plain,
            html_body=html,
            event_type=f"ACCOUNT_{kind.upper()}",
            severity="INFO",
        )
        logger.info("verification email preview saved to a private local file")
        return

    message = EmailMessage()
    message["Subject"] = subject
    message["From"] = settings.smtp_from
    message["To"] = email
    message.set_content(plain)
    message.add_alternative(html, subtype="html")

    def deliver() -> None:
        with smtplib.SMTP(settings.smtp_host, settings.smtp_port, timeout=15) as client:
            if settings.smtp_use_tls and not (
                settings.smtp_host in {"localhost", "127.0.0.1", "mailpit"}
                and not settings.smtp_user
            ):
                client.starttls(context=create_default_context())
            if settings.smtp_user:
                client.login(settings.smtp_user, settings.smtp_password)
            client.send_message(message)

    await asyncio.to_thread(deliver)
    logger.info("account email sent")


async def send_verification_email(*, email: str, full_name: str, link: str) -> None:
    """Send a verification email through the shared account delivery service."""
    await send_account_email(kind="verify", email=email, full_name=full_name, link=link)
