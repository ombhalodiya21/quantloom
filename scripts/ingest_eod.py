"""Zero-cost daily EOD ingestion into the QuantLoom Parquet lake.

Usage::

    python scripts/ingest_eod.py [--dry-run]

Fetches daily (``1d``) bars for the canonical registry through :class:`FeedRouter`,
writes a partitioned Parquet file under ``ohlcv_1d/{date}``, and optionally
uploads it to Cloudflare R2 when all ``R2_*`` environment variables are set.
"""

from __future__ import annotations

import argparse
import asyncio
import hashlib
import hmac
import logging
import sys
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from urllib.parse import quote

# Allow ``python scripts/ingest_eod.py`` without requiring an editable install.
_REPO_ROOT = Path(__file__).resolve().parents[1]
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

import httpx  # noqa: E402
import pandas as pd  # noqa: E402

from core.config import Settings  # noqa: E402
from core.feed_router import FeedRouter  # noqa: E402
from core.registry import InstrumentRegistry  # noqa: E402
from core.storage import MarketStore  # noqa: E402

logger = logging.getLogger("quantloom.ingest_eod")

DATASET = "ohlcv_1d"


@dataclass
class IngestResult:
    """Summary of one EOD ingestion run."""

    date_str: str
    fetched_instruments: int = 0
    fetched_bars: int = 0
    written_files: list[Path] = field(default_factory=list)
    failed_instruments: list[str] = field(default_factory=list)
    uploaded_files: int = 0


async def ingest_eod(
    router: FeedRouter,
    store: MarketStore,
    *,
    dry_run: bool = False,
    date_str: str | None = None,
    limit: int = 300,
    settings: Settings | None = None,
) -> IngestResult:
    """Fetch daily bars for all registry instruments and write Parquet."""
    partition_date = date_str or datetime.now(UTC).date().isoformat()
    result = IngestResult(date_str=partition_date)
    records: list[dict[str, Any]] = []

    for instrument in router.registry.list_by_asset_class(None):
        if not instrument.active:
            continue
        try:
            bars, _provenance, warnings = await router.get_bars(
                instrument.canonical_id,
                timeframe="1d",
                limit=limit,
            )
        except Exception as exc:  # noqa: BLE001 - per-symbol isolation
            result.failed_instruments.append(instrument.canonical_id)
            logger.warning(
                "Skipping %s: %s", instrument.canonical_id, type(exc).__name__
            )
            continue
        if warnings:
            for warning in warnings:
                logger.warning("%s: %s", instrument.canonical_id, warning)
        if not bars:
            result.failed_instruments.append(instrument.canonical_id)
            logger.warning("Skipping %s: provider returned no bars", instrument.canonical_id)
            continue
        result.fetched_instruments += 1
        result.fetched_bars += len(bars)
        for bar in bars:
            record = dict(bar)
            record.setdefault("canonical_id", instrument.canonical_id)
            records.append(record)

    if dry_run:
        logger.info(
            "Dry run complete: %d instruments / %d bars fetched; nothing written.",
            result.fetched_instruments,
            result.fetched_bars,
        )
        return result

    if records:
        frame = pd.DataFrame(records)
        written = store.write_parquet_partition(DATASET, partition_date, frame)
        result.written_files.append(written)
        logger.info("Wrote Parquet partition %s", written)

    if settings is not None and settings.r2_enabled and result.written_files:
        result.uploaded_files = upload_files_to_r2(
            result.written_files, partition_date, settings
        )
    elif result.written_files:
        logger.info("Cloudflare R2 is not configured; skipping R2 upload.")
    return result


# ---------------------------------------------------------------------------
# Optional Cloudflare R2 upload via S3-compatible API with AWS SigV4
# ---------------------------------------------------------------------------


def _hmac_sha256(key: bytes, message: str) -> bytes:
    return hmac.new(key, message.encode("utf-8"), hashlib.sha256).digest()


def _sha256_hex(payload: bytes) -> str:
    return hashlib.sha256(payload).hexdigest()


def upload_parquet_to_r2(
    path: Path,
    object_key: str,
    settings: Settings,
    *,
    client: Any | None = None,
    now: datetime | None = None,
) -> None:
    """PUT one local Parquet file to Cloudflare R2 using AWS SigV4."""
    if not settings.r2_enabled:
        raise ValueError("Cloudflare R2 is not configured")
    account_id = settings.r2_account_id or ""
    access_key = settings.r2_access_key_id or ""
    secret_key = settings.r2_secret_access_key or ""
    bucket = settings.r2_bucket or ""

    payload = path.read_bytes()
    payload_hash = _sha256_hex(payload)
    moment = now or datetime.now(UTC)
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=UTC)
    amz_date = moment.astimezone(UTC).strftime("%Y%m%dT%H%M%SZ")
    date_stamp = amz_date[:8]

    host = f"{account_id}.r2.cloudflarestorage.com"
    canonical_uri = "/" + quote(f"{bucket}/{object_key}", safe="/-_.~")
    canonical_headers = (
        f"host:{host}\n"
        f"x-amz-content-sha256:{payload_hash}\n"
        f"x-amz-date:{amz_date}\n"
    )
    signed_headers = "host;x-amz-content-sha256;x-amz-date"
    canonical_request = (
        f"PUT\n{canonical_uri}\n\n{canonical_headers}\n"
        f"{signed_headers}\n{payload_hash}"
    )
    credential_scope = f"{date_stamp}/auto/s3/aws4_request"
    string_to_sign = (
        "AWS4-HMAC-SHA256\n"
        f"{amz_date}\n{credential_scope}\n"
        f"{_sha256_hex(canonical_request.encode('utf-8'))}"
    )
    signing_key = _hmac_sha256(("AWS4" + secret_key).encode("utf-8"), date_stamp)
    signing_key = _hmac_sha256(signing_key, "auto")
    signing_key = _hmac_sha256(signing_key, "s3")
    signing_key = _hmac_sha256(signing_key, "aws4_request")
    signature = hmac.new(
        signing_key, string_to_sign.encode("utf-8"), hashlib.sha256
    ).hexdigest()
    authorization = (
        f"AWS4-HMAC-SHA256 Credential={access_key}/{credential_scope}, "
        f"SignedHeaders={signed_headers}, Signature={signature}"
    )
    url = f"https://{host}{canonical_uri}"
    headers = {
        "Authorization": authorization,
        "x-amz-content-sha256": payload_hash,
        "x-amz-date": amz_date,
        "Content-Type": "application/octet-stream",
    }
    if client is not None:
        response = client.put(url, content=payload, headers=headers, timeout=60.0)
        response.raise_for_status()
        return
    with httpx.Client(timeout=60.0) as http_client:
        response = http_client.put(url, content=payload, headers=headers)
        response.raise_for_status()


def upload_files_to_r2(
    files: list[Path],
    date_str: str,
    settings: Settings,
) -> int:
    uploaded = 0
    for path in files:
        object_key = f"{DATASET}/{date_str}/{path.name}"
        try:
            upload_parquet_to_r2(path, object_key, settings)
        except Exception as exc:  # noqa: BLE001 - never leak credentials
            logger.warning(
                "R2 upload failed for %s: %s", path.name, type(exc).__name__
            )
            continue
        uploaded += 1
        logger.info("Uploaded %s to R2 key %s", path.name, object_key)
    return uploaded


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Ingest daily EOD bars into the QuantLoom Parquet lake."
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Fetch and validate data without writing Parquet or uploading to R2.",
    )
    parser.add_argument(
        "--data-dir",
        type=Path,
        default=None,
        help="Optional local data directory override (defaults to QUANTLOOM_DATA_DIR).",
    )
    parser.add_argument(
        "--limit",
        type=int,
        default=300,
        help="Maximum daily bars to request per instrument (default: 300).",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )
    args = _build_parser().parse_args(argv)
    if args.limit <= 0:
        logger.error("--limit must be positive")
        return 2

    settings_kwargs: dict[str, Any] = {"_env_file": None}
    if args.data_dir is not None:
        settings_kwargs["data_dir"] = args.data_dir
    settings = Settings(**settings_kwargs)

    store = MarketStore(settings)
    try:
        registry = InstrumentRegistry()
        # Batch EOD ingestion intentionally runs after market close, so it
        # bypasses the interactive FeedRouter market-hours gate.
        router = FeedRouter(
            store=store,
            registry=registry,
            mode="free",
            respect_market_hours=False,
        )
        result = asyncio.run(
            ingest_eod(
                router,
                store,
                dry_run=args.dry_run,
                limit=args.limit,
                settings=settings,
            )
        )
    finally:
        store.close()

    print(
        f"ingest_eod date={result.date_str} fetched_instruments="
        f"{result.fetched_instruments} fetched_bars={result.fetched_bars} "
        f"written_files={len(result.written_files)} "
        f"uploaded_files={result.uploaded_files} "
        f"failed_instruments={len(result.failed_instruments)}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
