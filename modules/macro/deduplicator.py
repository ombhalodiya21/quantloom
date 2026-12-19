"""Deterministic news deduplication, entity tagging, and impact classification."""

from __future__ import annotations

import hashlib
import re
from typing import Literal
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from core.registry import InstrumentRegistry, get_default_registry

ImpactLevel = Literal["low", "medium", "high"]

_TRACKING_QUERY_KEYS = frozenset({"ref", "fbclid", "gclid", "mc_cid", "mc_eid"})
_NON_ALNUM_RE = re.compile(r"[^a-z0-9]+")
_HTML_TAG_RE = re.compile(r"<[^>]+>")

# Macro narrative keywords mapped to canonical tradable instruments.
_MACRO_KEYWORDS: tuple[tuple[tuple[str, ...], tuple[str, ...]], ...] = (
    (
        ("rbi", "reserve bank of india", "repo rate", "monetary policy", "rupee", "usdinr"),
        ("NFO:NIFTY", "FX:USDINR"),
    ),
    (
        ("fomc", "federal reserve", "fed", "federal funds", "powell", "fomc minutes"),
        ("IDX:SPX", "IDX:DXY"),
    ),
    (
        ("opec", "crude", "brent", "wti", "oil price", "oil prices"),
        ("COMEX:BZ", "COMEX:CL"),
    ),
    (
        ("bitcoin", "btc", "crypto"),
        ("CRYPTO:BTCUSDT",),
    ),
    (
        ("ethereum", "eth"),
        ("CRYPTO:ETHUSDT",),
    ),
    (
        ("gold", "bullion"),
        ("COMEX:GC",),
    ),
    (
        ("silver",),
        ("COMEX:SI",),
    ),
    (
        ("natural gas",),
        ("COMEX:NG",),
    ),
    (
        ("india vix",),
        ("IDX:INDIAVIX",),
    ),
    (
        ("dollar index", "dxy"),
        ("IDX:DXY",),
    ),
)

_HIGH_IMPACT_TERMS = (
    "rbi",
    "fomc",
    "federal reserve",
    "repo rate",
    "rate decision",
    "rate hike",
    "rate cut",
    "inflation",
    "cpi",
    "wpi",
    "non-farm",
    "nonfarm",
    "payroll",
    "nfp",
    "opec",
    "earnings",
    "quarterly results",
    "financial results",
    "8-k",
    "10-q",
    "10-k",
    "crash",
    "plunge",
    "surge",
    "default",
    "sanction",
    "war",
    "emergency",
)

_MEDIUM_IMPACT_TERMS = (
    "gdp",
    "pmi",
    "trade deficit",
    "merger",
    "acquisition",
    "dividend",
    "guidance",
    "filing",
    "announcement",
    "buyback",
    "ipo",
    "stimulus",
    "tariff",
)

_CORPORATE_SUFFIXES = (
    "limited",
    "ltd",
    "inc",
    "incorporated",
    "corporation",
    "corp",
    "plc",
    "trust",
    "index",
    "futures",
)


def _clean_whitespace(value: str) -> str:
    return re.sub(r"\s+", " ", value).strip()


def strip_html(text: str | None) -> str:
    """Strip XML/HTML tags from feed summaries and collapse whitespace."""
    if not text:
        return ""
    return _clean_whitespace(_HTML_TAG_RE.sub(" ", text))


def canonicalize_url(url: str) -> str:
    """Strip tracking query params, fragments, and trailing slash noise.

    The canonical form keeps the original path case (paths can be case-sensitive)
    while normalizing the scheme/host, ordering remaining query parameters, and
    removing ``utm_*``/``ref`` tracking keys and trailing slashes.
    """
    raw = (url or "").strip()
    if not raw:
        return ""
    parts = urlsplit(raw)
    scheme = parts.scheme.lower()
    netloc = parts.netloc.lower()
    path = parts.path or ""
    if len(path) > 1:
        path = path.rstrip("/")
    query_pairs = [
        (key, value)
        for key, value in parse_qsl(parts.query, keep_blank_values=True)
        if not key.lower().startswith("utm_") and key.lower() not in _TRACKING_QUERY_KEYS
    ]
    query_pairs.sort(key=lambda item: (item[0].lower(), item[1]))
    query = urlencode(query_pairs, doseq=True)
    return urlunsplit((scheme, netloc, path, query, ""))


def normalize_headline(title: str) -> str:
    """Lowercase alphanumeric normalization used for deterministic headlines."""
    return " ".join(_NON_ALNUM_RE.sub(" ", (title or "").lower()).split())


def compute_event_id(url: str, title: str) -> str:
    """Return a deterministic 24-char SHA-256 hex digest for an event."""
    canonical_url = canonicalize_url(url)
    normalized_title = normalize_headline(title)
    basis = f"{canonical_url}\n{normalized_title}".encode()
    return hashlib.sha256(basis).hexdigest()[:24]


def _keyword_present(text: str, keyword: str) -> bool:
    pattern = rf"(?<![a-z0-9]){re.escape(keyword.lower())}(?![a-z0-9])"
    return re.search(pattern, text) is not None


def _name_variants(name: str) -> set[str]:
    lowered = _clean_whitespace(name.lower())
    variants = {lowered}
    tokens = lowered.split()
    if len(tokens) > 1:
        trimmed = list(tokens)
        while len(trimmed) > 1 and trimmed[-1].rstrip(".") in _CORPORATE_SUFFIXES:
            trimmed.pop()
        if len(trimmed) >= 1:
            candidate = " ".join(trimmed)
            if len(candidate) >= 4:
                variants.add(candidate)
    return variants


def tag_entities(
    text: str,
    registry: InstrumentRegistry | None = None,
) -> list[str]:
    """Match instrument names/symbols and macro keywords to canonical IDs.

    Returns a de-duplicated list of canonical ids preserving first-match order.
    """
    resolved_registry = registry or get_default_registry()
    source = (text or "").lower()
    if not source.strip():
        return []

    # Map catalog names/symbols to canonical ids.
    symbol_map: list[tuple[str, str]] = []
    name_map: list[tuple[str, str]] = []
    known_ids = {instrument.canonical_id for instrument in resolved_registry.list_all()}
    for instrument in resolved_registry.list_all():
        symbol = instrument.symbol.strip().lower()
        if len(symbol) >= 3:
            symbol_map.append((symbol, instrument.canonical_id))
        for variant in _name_variants(instrument.name):
            if len(variant) >= 4:
                name_map.append((variant, instrument.canonical_id))

    matches: list[tuple[int, int, str]] = []
    order = 0

    def record(canonical_id: str, position: int) -> None:
        nonlocal order
        if canonical_id not in known_ids:
            return
        matches.append((position, order, canonical_id))
        order += 1

    for keyword_group, canonical_ids in _MACRO_KEYWORDS:
        for keyword in keyword_group:
            position = source.find(keyword.lower())
            if position >= 0 and _keyword_present(source, keyword):
                for canonical_id in canonical_ids:
                    record(canonical_id, position)

    for symbol, canonical_id in symbol_map:
        match = re.search(
            rf"(?<![a-z0-9]){re.escape(symbol)}(?![a-z0-9])",
            source,
        )
        if match:
            record(canonical_id, match.start())

    for variant, canonical_id in name_map:
        match = re.search(
            rf"(?<![a-z0-9]){re.escape(variant)}(?![a-z0-9])",
            source,
        )
        if match:
            record(canonical_id, match.start())

    matches.sort(key=lambda item: (item[0], item[1]))
    deduplicated: list[str] = []
    seen: set[str] = set()
    for _, _, canonical_id in matches:
        if canonical_id not in seen:
            seen.add(canonical_id)
            deduplicated.append(canonical_id)
    return deduplicated


def classify_impact(title: str, category: str) -> ImpactLevel:
    """Classify an event's market impact as low, medium, or high."""
    normalized_title = (title or "").lower()
    normalized_category = (category or "").strip().lower()

    if any(term in normalized_title for term in _HIGH_IMPACT_TERMS):
        return "high"
    if normalized_category in {"earnings"}:
        return "high"
    if normalized_category in {"macro"}:
        return "medium"
    if any(term in normalized_title for term in _MEDIUM_IMPACT_TERMS):
        return "medium"
    if normalized_category in {"filing"}:
        return "medium"
    return "low"


__all__ = [
    "ImpactLevel",
    "canonicalize_url",
    "classify_impact",
    "compute_event_id",
    "normalize_headline",
    "strip_html",
    "tag_entities",
]
