from __future__ import annotations

from urllib.parse import parse_qs, urlparse
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from app import main
from app.accounts import router as accounts
from app.config import settings


@pytest.mark.filterwarnings("ignore::DeprecationWarning")
def test_account_lifecycle_scoped_tokens_and_protection(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "quantloom_api_token", "")
    links: list[tuple[str, str]] = []

    async def capture(kind: str, email: str, link: str) -> None:
        links.append((kind, link))

    monkeypatch.setattr(accounts, "_dispatch_link", capture)
    email = f"account-{uuid4().hex[:12]}@example.com"
    password = "StrongPassword!2026"
    with TestClient(main.app) as client:
        assert client.get("/api/auth/me").status_code == 401
        response = client.post(
            "/api/auth/signup",
            json={"email": email, "password": password, "full_name": "Om Bhalodiya"},
        )
        assert response.status_code == 202
        unverified_login = client.post(
            "/api/auth/login", json={"email": email, "password": password}
        )
        assert unverified_login.status_code == 200
        assert unverified_login.json()["user"]["email_verified"] is False
        unverified_headers = {"Authorization": f"Bearer {unverified_login.json()['access_token']}"}
        assert (
            client.post(
                "/api/account/tokens",
                headers=unverified_headers,
                json={"name": "blocked", "scopes": ["read"]},
            ).status_code
            == 403
        )
        verification = parse_qs(urlparse(links[-1][1]).query)["token"][0]
        assert (
            client.post("/api/auth/verify-email", json={"token": verification}).status_code == 200
        )
        assert (
            client.post("/api/auth/verify-email", json={"token": verification}).status_code == 400
        )
        login = client.post("/api/auth/login", json={"email": email, "password": password})
        assert login.status_code == 200
        session_token = login.json()["access_token"]
        headers = {"Authorization": f"Bearer {session_token}"}
        assert client.get("/api/auth/me", headers=headers).json()["email"] == email
        assert (
            client.patch(
                "/api/account/profile", headers=headers, json={"timezone": "Asia/Kolkata"}
            ).status_code
            == 200
        )

        read_token = client.post(
            "/api/account/tokens", headers=headers, json={"name": "read only", "scopes": ["read"]}
        ).json()
        assert read_token["token"].startswith("ql_")
        assert (
            client.get(
                "/api/v1/paper/account", headers={"Authorization": f"Bearer {read_token['token']}"}
            ).status_code
            == 403
        )
        paper_token = client.post(
            "/api/account/tokens", headers=headers, json={"name": "paper", "scopes": ["paper"]}
        ).json()
        assert (
            client.get(
                "/api/v1/paper/account", headers={"Authorization": f"Bearer {paper_token['token']}"}
            ).status_code
            == 200
        )
        assert (
            client.delete(f"/api/account/tokens/{paper_token['id']}", headers=headers).status_code
            == 200
        )
        assert (
            client.get(
                "/api/v1/paper/account", headers={"Authorization": f"Bearer {paper_token['token']}"}
            ).status_code
            == 401
        )

        assert client.post("/api/auth/forgot-password", json={"email": email}).status_code == 202
        reset = parse_qs(urlparse(links[-1][1]).query)["token"][0]
        assert (
            client.post(
                "/api/auth/reset-password", json={"token": reset, "password": "AnotherStrong!2026"}
            ).status_code
            == 200
        )
        assert (
            client.post(
                "/api/auth/reset-password", json={"token": reset, "password": "ThirdStrong!2026"}
            ).status_code
            == 400
        )
        assert client.get("/api/auth/me", headers=headers).status_code == 401
        assert (
            client.post(
                "/api/auth/login", json={"email": email, "password": "AnotherStrong!2026"}
            ).status_code
            == 200
        )
