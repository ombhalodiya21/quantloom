from __future__ import annotations

from pathlib import Path
from urllib.parse import parse_qs, urlparse
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from app import main as main_mod
from app.accounts import router as accounts_router
from app.config import settings
from app.notifications import email_service
from app.paper import create_paper_engine, create_paper_session_factory, init_paper_db


def test_full_auth_signup_verify_login_reset_and_logout(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    db_file = tmp_path / "auth_lifecycle.db"
    engine = create_paper_engine(f"sqlite+aiosqlite:///{db_file.as_posix()}")
    preview_file = tmp_path / "local_dev_emails.log"
    monkeypatch.setattr(email_service, "_LOCAL_PREVIEW_PATH", preview_file)
    monkeypatch.setattr(settings, "smtp_host", "")
    monkeypatch.setattr(settings, "environment", "development")

    dispatched_links: list[str] = []

    async def capture_link(kind: str, email: str, link: str) -> None:
        del kind, email
        dispatched_links.append(link)

    monkeypatch.setattr(accounts_router, "_dispatch_link", capture_link)

    async def setup_db() -> None:
        await init_paper_db(engine)

    import asyncio

    asyncio.run(setup_db())
    factory = create_paper_session_factory(engine)

    email = f"trader_{uuid4().hex[:8]}@quantloom.dev"
    weak_pw = "onlylowercase12"
    strong_pw = "QuantAuth!2026Strong"
    next_pw = "QuantAuthReset!2026New"

    with TestClient(main_mod.app) as client:
        main_mod.app.state.paper_db_engine = engine
        main_mod.app.state.paper_session_factory = factory

        # 1. Weak password & invalid timezone rejected with 422
        bad_pw = client.post(
            "/api/auth/signup",
            json={"email": email, "password": weak_pw, "full_name": "Om Trader"},
        )
        assert bad_pw.status_code == 422

        bad_tz = client.post(
            "/api/auth/signup",
            json={
                "email": email,
                "password": strong_pw,
                "full_name": "Om Trader",
                "timezone": "Invalid/Zone",
            },
        )
        assert bad_tz.status_code == 422

        # 2. Valid signup returns 202 anti-enumeration and emits verification link
        signup = client.post(
            "/api/auth/signup",
            json={
                "email": email,
                "password": strong_pw,
                "full_name": "Om Trader",
                "timezone": "Asia/Kolkata",
            },
        )
        assert signup.status_code == 202
        assert signup.json() == {"accepted": True}
        assert len(dispatched_links) == 1
        token_v1 = parse_qs(urlparse(dispatched_links[-1]).query)["token"][0]

        # 3. Duplicate signup stays 202 anti-enumeration without minting extra token
        dup = client.post(
            "/api/auth/signup",
            json={"email": email, "password": strong_pw, "full_name": "Om Trader"},
        )
        assert dup.status_code == 202
        assert len(dispatched_links) == 1

        # 4. Resend invalidates prior verification token cleanly
        resend = client.post("/api/auth/resend-verification", json={"email": email})
        assert resend.status_code == 200
        assert len(dispatched_links) == 2
        token_v2 = parse_qs(urlparse(dispatched_links[-1]).query)["token"][0]
        assert token_v2 != token_v1

        old_verify = client.get(f"/api/auth/verify-email?token={token_v1}")
        assert old_verify.status_code == 400

        ok_verify = client.get(f"/api/auth/verify-email?token={token_v2}")
        assert ok_verify.status_code == 200
        assert ok_verify.json() == {"verified": True}

        # 5. Login succeeds with cookie + bearer JWT; /api/auth/me exposes has_passkey & timezone
        login = client.post("/api/auth/login", json={"email": email, "password": strong_pw})
        assert login.status_code == 200
        access_token = login.json()["access_token"]
        assert "quantloom_session" in login.cookies

        me = client.get("/api/auth/me", headers={"Authorization": f"Bearer {access_token}"})
        assert me.status_code == 200
        me_json = me.json()
        assert me_json["email"] == email
        assert me_json["email_verified"] is True
        assert me_json["timezone"] == "Asia/Kolkata"
        assert me_json["has_passkey"] is False

        # 6. Forgot + Reset password revokes old credentials and enforces strength
        forgot = client.post("/api/auth/forgot-password", json={"email": email})
        assert forgot.status_code == 202
        reset_token = parse_qs(urlparse(dispatched_links[-1]).query)["token"][0]

        weak_reset = client.post(
            "/api/auth/reset-password",
            json={"token": reset_token, "password": "alllowercasepassword"},
        )
        assert weak_reset.status_code == 422

        ok_reset = client.post(
            "/api/auth/reset-password",
            json={"token": reset_token, "password": next_pw},
        )
        assert ok_reset.status_code == 200
        assert ok_reset.json() == {"reset": True}

        old_login = client.post(
            "/api/auth/login", json={"email": email, "password": strong_pw}
        )
        assert old_login.status_code == 401
        rel_login = client.post("/api/auth/login", json={"email": email, "password": next_pw})
        assert rel_login.status_code == 200
        new_jwt = rel_login.json()["access_token"]

        # 7. Logout revokes active JTI immediately so token reuse returns 401
        out = client.post("/api/auth/logout", headers={"Authorization": f"Bearer {new_jwt}"})
        assert out.status_code == 200
        assert out.json() == {"logged_out": True}
        reused = client.get("/api/auth/me", headers={"Authorization": f"Bearer {new_jwt}"})
        assert reused.status_code == 401
