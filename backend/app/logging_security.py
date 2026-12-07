"""Structured JSON logging filter and exception scrubber to prevent secret leakage."""

from __future__ import annotations

import json
import logging
import re
from datetime import UTC, datetime

from .config import settings

_KV_SECRET_RE = re.compile(
    r"(?P<prefix>(?:api[_-]?key|api[_-]?secret|secret[_-]?key|master[_-]?encryption[_-]?key|"
    r"quantloom[_-]?api[_-]?token|session[_-]?secret[_-]?key|client[_-]?secret|"
    r"consumer[_-]?key|access[_-]?token|totp(?:[_-]?secret)?|"
    r"mpin|password|private[_-]?key|x-api-key|quantloom_session|session|cookie|token)"
    r"\s*[:=]\s*['\"]?)"
    r"(?P<val>[A-Za-z0-9_+=/.;:\-]{4,})"
    r"(?P<suffix>['\"]?)",
    re.IGNORECASE,
)
_BEARER_RE = re.compile(r"(Bearer\s+)([A-Za-z0-9._\-+/=]{6,})", re.IGNORECASE)
_KEY_PREFIX_RE = re.compile(
    r"\b(AIza[0-9A-Za-z\-_]{12,}|sk-or-v1-[0-9A-Za-z\-]{12,}|gAAAA[A-Za-z0-9_\-=]{16,}|"
    r"ql_[A-Za-z0-9_\-]{12,}|gho_[A-Za-z0-9]{12,}|GOCSPX-[A-Za-z0-9_\-]{12,}|"
    r"\d{6,}:[A-Za-z0-9_\-]{10,})\b"
)

_SENSITIVE_FIELDS = (
    "master_encryption_key",
    "quantloom_api_token",
    "jwt_secret_key",
    "session_secret_key",
    "google_client_secret",
    "github_client_secret",
    "telegram_bot_token",
    "alpaca_api_key",
    "alpaca_api_secret",
    "finnhub_api_key",
    "kotak_neo_consumer_key",
    "kotak_neo_access_token",
    "binance_api_key",
    "binance_api_secret",
    "binance_testnet_api_key",
    "binance_testnet_api_secret",
    "gemini_api_key",
    "openrouter_api_key",
)


def scrub_secrets(text: str, extra_secrets: tuple[str, ...] = ()) -> str:
    """Mask known credentials, Bearer tokens, Fernet blobs, TOTP/MPIN values, and API keys."""
    if not text:
        return text

    redacted = text
    for attr in _SENSITIVE_FIELDS:
        val = str(getattr(settings, attr, "") or "").strip()
        if len(val) >= 4 and val in redacted:
            redacted = redacted.replace(val, "[REDACTED]")
        if attr == "master_encryption_key" and "," in val:
            for part in (p.strip() for p in val.split(",")):
                if len(part) >= 4 and part in redacted:
                    redacted = redacted.replace(part, "[REDACTED]")

    for raw in extra_secrets:
        token = str(raw or "").strip()
        if len(token) >= 4 and token in redacted:
            redacted = redacted.replace(token, "[REDACTED]")

    redacted = _BEARER_RE.sub(r"\1[REDACTED]", redacted)
    redacted = _KV_SECRET_RE.sub(r"\g<prefix>[REDACTED]\g<suffix>", redacted)
    redacted = _KEY_PREFIX_RE.sub("[REDACTED]", redacted)

    return redacted


class SecretScrubberFilter(logging.Filter):
    """Logging filter that scrubs sensitive strings before handlers format or emit records."""

    def filter(self, record: logging.LogRecord) -> bool:
        try:
            rendered = record.getMessage()
            scrubbed = scrub_secrets(rendered)
            if scrubbed != rendered:
                record.msg = scrubbed
                record.args = ()
            elif isinstance(record.msg, str):
                record.msg = scrub_secrets(record.msg)

            if record.exc_text:
                record.exc_text = scrub_secrets(record.exc_text)
        except Exception:
            record.msg = "[REDACTED LOG RECORD]"
            record.args = ()
        return True


class JsonStructuredFormatter(logging.Formatter):
    """Emit structured single-line JSON log events with secret redaction."""

    def format(self, record: logging.LogRecord) -> str:
        payload: dict[str, object] = {
            "ts": datetime.now(UTC).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "msg": scrub_secrets(record.getMessage()),
        }
        if record.exc_info:
            payload["exc"] = scrub_secrets(self.formatException(record.exc_info))
        return json.dumps(payload, ensure_ascii=True)


def install_secret_scrubber() -> None:
    """Attach SecretScrubberFilter to root and uvicorn loggers idempotently."""
    root = logging.getLogger()
    if not any(isinstance(flt, SecretScrubberFilter) for flt in root.filters):
        root.addFilter(SecretScrubberFilter())
    if not root.handlers:
        handler = logging.StreamHandler()
        handler.setFormatter(JsonStructuredFormatter())
        handler.addFilter(SecretScrubberFilter())
        root.addHandler(handler)
    else:
        for existing in root.handlers:
            if not any(isinstance(flt, SecretScrubberFilter) for flt in existing.filters):
                existing.addFilter(SecretScrubberFilter())
