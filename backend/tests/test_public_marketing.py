from __future__ import annotations

import asyncio
import json
import uuid

from fastapi.testclient import TestClient
from sqlalchemy import delete, select

from app.main import app, paper_session_factory, public_contact_rate_limiter
from app.paper.models import PublicContactMessage

client = TestClient(app)


def _contact_payload(email: str) -> dict[str, str]:
    return {
        "name": "QuantLoom Researcher",
        "email": email,
        "subject": "Product question",
        "message": "Please share more information about the research workspace.",
    }


def test_public_status_exposes_health_but_no_secrets() -> None:
    response = client.get("/api/public/status")

    assert response.status_code == 200
    payload = response.json()
    assert payload["api"]["status"] == "operational"
    assert payload["database"]["status"] == "operational"
    assert payload["sandbox_mode"] in {"CONTAINER", "DEV_SUBPROCESS_MODE"}
    assert set(payload) == {
        "api",
        "database",
        "sandbox_mode",
        "market_data_registry",
        "binance",
        "kotak_neo",
    }
    serialized = json.dumps(payload).lower()
    for forbidden in (
        "api_key",
        "api_secret",
        "access_token",
        "verified_ip",
        "algo_id",
        "master_key",
    ):
        assert forbidden not in serialized
    assert "static_ip_verified" in payload["kotak_neo"]


def test_public_contact_validates_and_persists_sanitized_message() -> None:
    public_contact_rate_limiter.reset()
    unique_email = f"phase2-{uuid.uuid4().hex}@example.com"
    invalid = client.post(
        "/api/public/contact", json={**_contact_payload("bad-email"), "message": "short"}
    )
    assert invalid.status_code == 422

    response = client.post(
        "/api/public/contact",
        json={
            **_contact_payload(unique_email),
            "message": "Question <script>alert(1)</script> about the platform.",
        },
    )
    assert response.status_code == 202
    assert response.json() == {"status": "received"}

    async def load_and_remove() -> PublicContactMessage | None:
        async with paper_session_factory() as session:
            row = await session.scalar(
                select(PublicContactMessage).where(PublicContactMessage.email == unique_email)
            )
            if row is not None:
                await session.execute(
                    delete(PublicContactMessage).where(PublicContactMessage.id == row.id)
                )
                await session.commit()
            return row

    saved = asyncio.run(load_and_remove())
    assert saved is not None
    assert "<script>" not in saved.message
    assert "&lt;script&gt;" in saved.message
    public_contact_rate_limiter.reset()


def test_public_contact_rate_limits_repeated_submissions() -> None:
    public_contact_rate_limiter.reset()
    original_limit = public_contact_rate_limiter.max_requests
    public_contact_rate_limiter.max_requests = 2
    emails: list[str] = []
    try:
        for index in range(2):
            email = f"rate-{index}-{uuid.uuid4().hex}@example.com"
            emails.append(email)
            response = client.post(
                "/api/public/contact",
                json=_contact_payload(email),
            )
            assert response.status_code == 202
        throttled = client.post(
            "/api/public/contact",
            json=_contact_payload(f"blocked-{uuid.uuid4().hex}@example.com"),
        )
        assert throttled.status_code == 429
    finally:
        public_contact_rate_limiter.max_requests = original_limit
        public_contact_rate_limiter.reset()

        async def remove_test_rows() -> None:
            async with paper_session_factory() as session:
                await session.execute(
                    delete(PublicContactMessage).where(PublicContactMessage.email.in_(emails))
                )
                await session.commit()

        asyncio.run(remove_test_rows())
