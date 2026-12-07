"""Strict Markdown/HTML XSS sanitizer (nh3-backed) and filename utilities for QuantLoom."""

from __future__ import annotations

import html
import re

import nh3

_EVENT_HANDLER_RE = re.compile(r"\bon[a-z]+\s*=", re.IGNORECASE)
_JS_URI_RE = re.compile(r"(javascript|vbscript|data\s*:\s*text/html)\s*:", re.IGNORECASE)
_SAFE_FILENAME_RE = re.compile(r"[^A-Za-z0-9._-]+")


def sanitize_markdown_text(raw: str) -> str:
    """Strip executable HTML/XSS tags, attributes, and dangerous URIs via nh3."""
    text = str(raw or "").replace("\x00", "").strip()
    last_gt = text.rfind(">")
    if last_gt == -1:
        cleaned = html.escape(text, quote=False)
    else:
        head = nh3.clean(text[: last_gt + 1], tags=set(), attributes={})
        tail = html.escape(text[last_gt + 1 :], quote=False)
        cleaned = head + tail
    cleaned = _EVENT_HANDLER_RE.sub("", cleaned)
    cleaned = _JS_URI_RE.sub("[blocked-uri]:", cleaned)
    return cleaned.strip()


def sanitize_filename_token(raw: str, *, fallback: str = "dataset") -> str:
    """Sanitize header filename tokens against CRLF and path traversal injection."""
    cleaned = _SAFE_FILENAME_RE.sub("-", str(raw or "")).strip(".-")
    return cleaned[:48] or fallback
