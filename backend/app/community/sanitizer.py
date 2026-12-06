"""Strict Markdown/HTML XSS sanitizer and filename utilities for QuantLoom community."""

from __future__ import annotations

import html
import re

_DANGEROUS_TAG_RE = re.compile(
    r"<[ \t\r\n]{0,4}/?[ \t\r\n]{0,4}"
    r"(?:script|iframe|object|embed|style|link|meta|svg|form|input)\b[^<>]*>",
    re.IGNORECASE,
)
_INLINE_HTML_RE = re.compile(r"<[^<>]+>")
_EVENT_HANDLER_RE = re.compile(r"\bon[a-z]+\s*=", re.IGNORECASE)
_JS_URI_RE = re.compile(r"(javascript|vbscript|data\s*:\s*text/html)\s*:", re.IGNORECASE)
_SAFE_FILENAME_RE = re.compile(r"[^A-Za-z0-9._-]+")


def sanitize_markdown_text(raw: str) -> str:
    """Strip executable HTML/XSS tags, event attributes, and dangerous URIs cleanly."""
    text = str(raw or "").replace("\x00", "").strip()
    text = _DANGEROUS_TAG_RE.sub("", text)
    text = _INLINE_HTML_RE.sub(lambda m: html.escape(m.group(0)), text)
    text = _EVENT_HANDLER_RE.sub("", text)
    text = _JS_URI_RE.sub("[blocked-uri]:", text)
    return text.strip()


def sanitize_filename_token(raw: str, *, fallback: str = "dataset") -> str:
    """Sanitize header filename tokens against CRLF and path traversal injection."""
    cleaned = _SAFE_FILENAME_RE.sub("-", str(raw or "")).strip(".-")
    return cleaned[:48] or fallback
