"""Tests for Global Admin RBAC, immutable audit stream, and email verification."""

from __future__ import annotations

import asyncio
import hashlib
import re
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path
from urllib.parse import parse_qs, urlparse
from uuid import uuid4

from cryptography.fernet import Fernet
from fastapi.testclient import TestClient
from sqlalchemy import select, update

from app import main
from app.accounts import router as accounts
from app.accounts.models import EmailVerificationToken
from app.paper import create_paper_engine, create_paper_session_factory
from app.risk import RiskManager
from app.risk.vault import FernetCredentialVault

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))


def _load_upsert_global_admin():
    from scripts.bootstrap_admin import upsert_global_admin

    return upsert_global_admin


def _extract_token(log_path: Path) -> str:
    text = log_path.read_text(encoding="utf-8")
    matches = re.findall(r"https?://\S+/verify-email\?token=([A-Za-z0-9._-]+)", text)
    if not matches:
        matches = re.findall(r"token=([A-Za-z0-9._-]+)", text)
    assert matches, f"Expected verification link token in {text!r}"
    raw = matches[-1]
    parsed = parse_qs(urlparse(f"http://localhost/verify-email?token={raw}").query)
    return parsed["token"][0]


def _setup_isolated_app(tmp_path: Path, monkeypatch) -> tuple[object, Path]:
    email_log = tmp_path / ".test_dev_emails.log"
    monkeypatch.setattr(
        "app.notifications.email_service._LOCAL_PREVIEW_PATH",
        email_log,
    )
    monkeypatch.setattr("app.notifications.email_service.settings.smtp_host", "")
    accounts.auth_rate_limiter.reset()
    accounts.verification_resend_limiter.reset()

    db_url = f"sqlite+aiosqlite:///{(tmp_path / 'admin_verify_test.db').as_posix()}"
    db_engine = create_paper_engine(db_url)
    session_factory = create_paper_session_factory(db_engine)
    vault = FernetCredentialVault(
        session_factory=session_factory,
        master_key=Fernet.generate_key().decode("utf-8"),
    )
    risk = RiskManager(session_factory=session_factory)
    monkeypatch.setattr(main, "paper_db_engine", db_engine)
    monkeypatch.setattr(main, "paper_session_factory", session_factory)
    monkeypatch.setattr(main.paper_engine, "session_factory", session_factory)
    monkeypatch.setattr(main.paper_strategy_manager, "session_factory", session_factory)
    monkeypatch.setattr(main, "credential_vault", vault)
    monkeypatch.setattr(main, "risk_manager", risk)
    monkeypatch.setattr(main, "_paper_db_initialized", False)
    return session_factory, email_log


def test_email_verification_flow_and_gating(tmp_path: Path, monkeypatch) -> None:
    session_factory, email_log = _setup_isolated_app(tmp_path, monkeypatch)
    email = f"trader-{uuid4().hex[:8]}@example.com"
    password = "TestOnlyTrader!2026"

    with TestClient(main.app) as client:
        signup = client.post(
            "/api/auth/signup",
            json={"email": email, "password": password, "full_name": "Test Trader"},
        )
        assert signup.status_code == 202
        token1 = _extract_token(email_log)

        # Token stored hashed in DB
        async def _check_token_hashed() -> None:
            async with session_factory() as session:  # type: ignore[operator]
                row = await session.scalar(
                    select(EmailVerificationToken).where(
                        EmailVerificationToken.token_hash
                        == hashlib.sha256(token1.encode("utf-8")).hexdigest()
                    )
                )
                assert row is not None
                assert row.used_at is None

        asyncio.run(_check_token_hashed())

        # Unverified user can sign in and access profile, but is blocked on sensitive writes
        login = client.post("/api/auth/login", json={"email": email, "password": password})
        assert login.status_code == 200
        assert login.json()["user"]["email_verified"] is False
        headers = {"Authorization": f"Bearer {login.json()['access_token']}"}

        assert client.get("/api/auth/me", headers=headers).status_code == 200
        tok_blocked = client.post(
            "/api/account/tokens",
            headers=headers,
            json={"name": "unverified-blocked", "scopes": ["read"]},
        )
        assert tok_blocked.status_code == 403
        assert tok_blocked.json()["detail"]["code"] == "EMAIL_NOT_VERIFIED"

        order_blocked = client.post(
            "/api/v1/paper/orders",
            headers=headers,
            json={"symbol": "BTCUSDT", "side": "BUY", "order_type": "MARKET", "qty": 0.01},
        )
        assert order_blocked.status_code == 403
        assert order_blocked.json()["detail"]["code"] == "EMAIL_NOT_VERIFIED"

        forum_blocked = client.post(
            "/api/community/forum",
            headers=headers,
            json={"title": "Test Title", "body": "Testing body text", "category": "general"},
        )
        assert forum_blocked.status_code == 403
        assert forum_blocked.json()["detail"]["code"] == "EMAIL_NOT_VERIFIED"

        # Resend invalidates previous token and enforces 60s limiter with generic 200
        resend1 = client.post("/api/auth/resend-verification", json={"email": email})
        assert resend1.status_code == 200
        token2 = _extract_token(email_log)
        assert token2 != token1

        resend2 = client.post("/api/auth/resend-verification", json={"email": email})
        assert resend2.status_code == 200
        assert resend2.json() == resend1.json()
        nobody_resend = client.post(
            "/api/auth/resend-verification", json={"email": "nobody@example.com"}
        )
        assert nobody_resend.status_code == 200

        # Old token invalidated -> fails; fresh token via GET or POST succeeds once
        assert client.post("/api/auth/verify-email", json={"token": token1}).status_code == 400
        verified = client.get(f"/api/auth/verify-email?token={token2}")
        assert verified.status_code == 200
        assert verified.json()["verified"] is True

        # Reused token fails cleanly
        assert client.post("/api/auth/verify-email", json={"token": token2}).status_code == 400

        # Verified user can now create scoped tokens
        tok_ok = client.post(
            "/api/account/tokens",
            headers=headers,
            json={"name": "verified-ok", "scopes": ["read"]},
        )
        assert tok_ok.status_code == 200

        # Expired token fails cleanly
        exp_email = f"expired-{uuid4().hex[:8]}@example.com"
        client.post(
            "/api/auth/signup",
            json={"email": exp_email, "password": password, "full_name": "Expired User"},
        )
        exp_token = _extract_token(email_log)

        async def _expire_token() -> None:
            async with session_factory() as session:  # type: ignore[operator]
                await session.execute(
                    update(EmailVerificationToken)
                    .where(
                        EmailVerificationToken.token_hash
                        == hashlib.sha256(exp_token.encode("utf-8")).hexdigest()
                    )
                    .values(expires_at=datetime.now(UTC) - timedelta(minutes=5))
                )
                await session.commit()

        asyncio.run(_expire_token())
        assert client.post("/api/auth/verify-email", json={"token": exp_token}).status_code == 400


def test_global_admin_bootstrap_rbac_and_self_lockout(tmp_path: Path, monkeypatch) -> None:
    session_factory, _ = _setup_isolated_app(tmp_path, monkeypatch)
    admin_email = f"admin-{uuid4().hex[:8]}@example.com"
    admin_password = "FakeUnitTestAdmin!2026"
    user_email = f"user-{uuid4().hex[:8]}@example.com"
    user_password = "FakeUnitTestUser!2026"

    with TestClient(main.app) as client:
        # Bootstrap idempotently creates verified active GLOBAL_ADMIN
        upsert_global_admin = _load_upsert_global_admin()
        created1 = asyncio.run(
            upsert_global_admin(
                session_factory,  # type: ignore[arg-type]
                name="Test Global Admin",
                email=admin_email,
                password=admin_password,
            )
        )
        created2 = asyncio.run(
            upsert_global_admin(
                session_factory,  # type: ignore[arg-type]
                name="Test Global Admin",
                email=admin_email,
                password=admin_password,
            )
        )
        assert created1 is True
        assert created2 is False

        # Create standard user
        assert (
            client.post(
                "/api/auth/signup",
                json={"email": user_email, "password": user_password, "full_name": "Standard User"},
            ).status_code
            == 202
        )

        # Unauthenticated gets 401; standard user gets 403 on all /api/admin/* endpoints
        assert client.get("/api/admin/overview").status_code == 401
        user_login = client.post(
            "/api/auth/login", json={"email": user_email, "password": user_password}
        )
        assert user_login.status_code == 200
        user_id = user_login.json()["user"]["id"]
        user_headers = {"Authorization": f"Bearer {user_login.json()['access_token']}"}
        assert client.get("/api/admin/overview", headers=user_headers).status_code == 403
        assert client.get("/api/admin/users", headers=user_headers).status_code == 403
        assert client.get("/api/admin/audit-logs", headers=user_headers).status_code == 403
        assert (
            client.patch(
                f"/api/admin/users/{user_id}",
                headers=user_headers,
                json={"is_global_admin": True},
            ).status_code
            == 403
        )

        # Global Admin logs in cleanly with admin flags & verified email
        admin_login = client.post(
            "/api/auth/login", json={"email": admin_email, "password": admin_password}
        )
        assert admin_login.status_code == 200
        admin_data = admin_login.json()
        admin_id = admin_data["user"]["id"]
        assert admin_data["user"]["is_global_admin"] is True
        assert admin_data["user"]["role"] == "GLOBAL_ADMIN"
        assert admin_data["user"]["email_verified"] is True
        admin_headers = {"Authorization": f"Bearer {admin_data['access_token']}"}

        # Admin overview & user search
        ov = client.get("/api/admin/overview", headers=admin_headers)
        assert ov.status_code == 200
        assert ov.json()["users_total"] >= 2

        listed = client.get(f"/api/admin/users?q={user_email}", headers=admin_headers)
        assert listed.status_code == 200
        assert len(listed.json()["items"]) == 1
        assert "password_hash" not in listed.json()["items"][0]

        # Manual admin verification + suspend blocks login + reactivate restores login
        ver = client.patch(
            f"/api/admin/users/{user_id}",
            headers=admin_headers,
            json={"email_verified": True},
        )
        assert ver.status_code == 200 and ver.json()["email_verified"] is True

        susp = client.patch(
            f"/api/admin/users/{user_id}",
            headers=admin_headers,
            json={"is_active": False},
        )
        assert susp.status_code == 200 and susp.json()["is_active"] is False
        disabled_login = client.post(
            "/api/auth/login", json={"email": user_email, "password": user_password}
        )
        assert disabled_login.status_code == 403
        assert disabled_login.json()["detail"]["code"] == "ACCOUNT_DISABLED"

        react = client.patch(
            f"/api/admin/users/{user_id}",
            headers=admin_headers,
            json={"is_active": True},
        )
        assert react.status_code == 200 and react.json()["is_active"] is True

        # Self-lockout guard returns 400 on demotion and disable
        assert (
            client.patch(
                f"/api/admin/users/{admin_id}",
                headers=admin_headers,
                json={"role": "USER"},
            ).status_code
            == 400
        )
        assert (
            client.patch(
                f"/api/admin/users/{admin_id}",
                headers=admin_headers,
                json={"is_active": False},
            ).status_code
            == 400
        )

        # Immutable audit log records admin actions
        logs = client.get("/api/admin/audit-logs", headers=admin_headers)
        assert logs.status_code == 200
        event_types = {entry["event_type"] for entry in logs.json()["items"]}
        assert "ADMIN_BOOTSTRAP_UPSERT" in event_types
        assert "ADMIN_USER_UPDATED" in event_types
