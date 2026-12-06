#!/usr/bin/env python3
"""Rotate MASTER_ENCRYPTION_KEY across all stored broker credentials in one DB transaction."""

from __future__ import annotations

import argparse
import asyncio
import os
import sys
from pathlib import Path

from cryptography.fernet import Fernet

REPO_ROOT = Path(__file__).resolve().parents[1]
BACKEND_DIR = REPO_ROOT / "backend"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.config import normalize_async_database_url, settings  # noqa: E402
from app.paper.models import create_paper_engine, create_paper_session_factory  # noqa: E402
from app.risk.vault import FernetCredentialVault  # noqa: E402


async def rotate_database_credentials(database_url: str, key_ring: str) -> int:
    """Re-encrypt every credential using key_ring[0] and verify strict primary-key decryption."""
    keys = [k.strip() for k in key_ring.split(",") if k.strip()]
    if not keys:
        raise ValueError("At least one key must be supplied via MASTER_ENCRYPTION_KEY or flags.")

    engine = create_paper_engine(normalize_async_database_url(database_url))
    session_factory = create_paper_session_factory(engine)
    try:
        multi_vault = FernetCredentialVault(session_factory=session_factory, master_key=key_ring)
        rotated = await multi_vault.rotate_all_credentials()

        # Verify all rows decrypt strictly using ONLY the new primary key (zero legacy key fallback)
        primary_only_vault = FernetCredentialVault(
            session_factory=session_factory,
            master_key=keys[0],
        )
        summaries = await primary_only_vault.list_summaries()
        for item in summaries:
            decrypted = await primary_only_vault.get_decrypted_secrets(item.broker_id)
            if decrypted is None:
                raise RuntimeError(
                    f"Post-rotation read verification returned None for '{item.broker_id}'."
                )
        return rotated
    finally:
        await engine.dispose()


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Re-encrypt QuantLoom broker credentials using MultiFernet key rotation."
    )
    parser.add_argument(
        "--new-key",
        default="",
        help=(
            "New primary Fernet key (defaults to first key in --key-ring "
            "or MASTER_ENCRYPTION_KEY)."
        ),
    )
    parser.add_argument(
        "--old-key",
        default="",
        help="Comma-separated legacy Fernet key(s) used to decrypt existing rows.",
    )
    parser.add_argument(
        "--generate-new",
        action="store_true",
        help="Generate a fresh 32-byte primary Fernet key before rotating.",
    )
    parser.add_argument(
        "--key-ring",
        default="",
        help="Explicit comma-separated MultiFernet ring (NEW_KEY,OLD_KEY1,...).",
    )
    parser.add_argument(
        "--database-url",
        default="",
        help="Override DATABASE_URL / PAPER_DATABASE_URL.",
    )
    args = parser.parse_args()

    db_url = (
        args.database_url.strip()
        or os.environ.get("DATABASE_URL", "").strip()
        or settings.resolved_database_url
    )

    if args.key_ring.strip():
        key_ring = args.key_ring.strip()
    elif args.new_key.strip() or args.generate_new:
        new_key = (
            Fernet.generate_key().decode("utf-8") if args.generate_new else args.new_key.strip()
        )
        legacy = args.old_key.strip() or settings.master_encryption_key.strip()
        parts = [new_key] + [p.strip() for p in legacy.split(",") if p.strip()]
        key_ring = ",".join(parts)
        if args.generate_new:
            print(f"[QuantLoom] Generated new primary key: {new_key}")
    else:
        key_ring = settings.master_encryption_key.strip()

    rotated_count = asyncio.run(rotate_database_credentials(db_url, key_ring))
    print(
        f"[QuantLoom] Successfully rotated and verified {rotated_count} "
        "broker credential record(s) in a single transaction."
    )
    print(
        "[SECURITY REMINDER] Store your new primary MASTER_ENCRYPTION_KEY safely and remove "
        "retired legacy keys from .env once verified."
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
