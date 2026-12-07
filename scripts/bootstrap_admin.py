"""Create or update the private local Global Admin from environment settings."""

from __future__ import annotations

import asyncio
import os
import sys
import uuid
from datetime import UTC, datetime
from pathlib import Path

from argon2.exceptions import InvalidHashError, VerificationError, VerifyMismatchError
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

ROOT = Path(__file__).resolve().parents[1]
BACKEND = ROOT / "backend"
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))

from app.accounts.audit import append_audit_event
from app.accounts.models import ApiToken, EmailVerificationToken, User
from app.accounts.router import password_hasher


async def upsert_global_admin(
    session_factory: async_sessionmaker[AsyncSession],
    *,
    name: str,
    email: str,
    password: str,
) -> bool:
    """Upsert a verified active admin without ever logging the supplied password."""
    clean_name = name.strip()
    clean_email = email.strip().lower()
    if not clean_name or not clean_email or "@" not in clean_email:
        raise ValueError("Admin name and a valid email are required.")
    if len(password) < 12 or len(password) > 256:
        raise ValueError("The configured admin password must be 12 to 256 characters.")

    async with session_factory() as session:
        user = await session.scalar(select(User).where(User.email == clean_email))
        created = user is None
        now = datetime.now(UTC)
        password_changed = True
        if user is None:
            user = User(
                id=str(uuid.uuid4()),
                email=clean_email,
                password_hash=password_hasher.hash(password),
                full_name=clean_name,
                role="GLOBAL_ADMIN",
                is_global_admin=True,
                email_verified=True,
                email_verified_at=now,
                is_active=True,
            )
            session.add(user)
        else:
            try:
                password_changed = not password_hasher.verify(user.password_hash, password)
            except (VerificationError, VerifyMismatchError, InvalidHashError):
                password_changed = True
            user.full_name = clean_name
            user.role = "GLOBAL_ADMIN"
            user.is_global_admin = True
            user.email_verified = True
            user.email_verified_at = user.email_verified_at or now
            user.is_active = True
            user.disabled_at = None
            if password_changed:
                user.password_hash = password_hasher.hash(password)
                user.auth_version += 1
                await session.execute(
                    update(ApiToken)
                    .where(ApiToken.user_id == user.id, ApiToken.revoked_at.is_(None))
                    .values(revoked_at=now)
                )
        await session.execute(
            update(EmailVerificationToken)
            .where(
                EmailVerificationToken.user_id == user.id,
                EmailVerificationToken.used_at.is_(None),
            )
            .values(used_at=now)
        )
        await append_audit_event(
            session,
            "ADMIN_BOOTSTRAP_UPSERT",
            actor_user_id=user.id,
            target_type="user",
            target_id=user.id,
            details={"created": created},
        )
        await session.commit()
    return created


async def _run() -> None:
    os.chdir(BACKEND)
    from app.config import settings
    from app.paper import create_paper_engine, create_paper_session_factory

    values = (
        settings.quantloom_admin_name,
        settings.quantloom_admin_email,
        settings.quantloom_admin_password,
    )
    if not all(value.strip() for value in values):
        raise ValueError("Set all three QUANTLOOM_ADMIN_* values in the untracked .env file.")
    database_url = settings.resolved_database_url
    if not database_url.startswith("sqlite"):
        raise ValueError("Refusing to bootstrap against a non-local database URL.")
    engine = create_paper_engine(database_url)
    try:
        await upsert_global_admin(
            create_paper_session_factory(engine),
            name=values[0],
            email=values[1],
            password=values[2],
        )
    finally:
        await engine.dispose()


if __name__ == "__main__":
    from sqlalchemy.exc import SQLAlchemyError

    try:
        asyncio.run(_run())
    except (ValueError, OSError, SQLAlchemyError) as exc:
        print(f"Global Admin bootstrap failed ({type(exc).__name__}).", file=sys.stderr)
        raise SystemExit(1) from None
    print("Global Admin account is ready.")
