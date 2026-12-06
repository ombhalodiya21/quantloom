from __future__ import annotations

from urllib.parse import parse_qs, urlparse
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from app import main
from app.accounts import router as accounts
from app.backtest.sandbox import run_sandboxed_backtest, validate_strategy_ast
from app.education.samples import SAMPLE_ALGORITHMS
from app.market_data.hub import generate_fallback_candles


def test_samples_catalog_coverage() -> None:
    assert len(SAMPLE_ALGORITHMS) >= 20
    slugs = [s["slug"] for s in SAMPLE_ALGORITHMS]
    assert len(slugs) == len(set(slugs))
    crypto = [s for s in SAMPLE_ALGORITHMS if s["market"] == "CRYPTO"]
    india = [s for s in SAMPLE_ALGORITHMS if s["market"] == "INDIA_NSE_NFO"]
    us = [s for s in SAMPLE_ALGORITHMS if s["market"] == "US_EQUITIES"]
    assert len(crypto) >= 7
    assert len(india) >= 7
    assert len(us) >= 6


@pytest.mark.parametrize("sample", SAMPLE_ALGORITHMS, ids=lambda s: str(s["slug"]))
def test_every_sample_passes_ast_validation_and_smoke_backtest(sample: dict) -> None:
    code = str(sample["code"])
    validate_strategy_ast(code)

    bars = generate_fallback_candles(
        str(sample["default_symbol"]),
        timeframe=str(sample["timeframe"]),
        limit=120,
    )
    assert len(bars) == 120

    result = run_sandboxed_backtest(
        code=code,
        bars=bars,
        symbol=str(sample["default_symbol"]),
        timeframe=str(sample["timeframe"]),
        initial_capital=100000.0,
        slippage_bps=5.0,
        commission_model=str(sample["commission_model"]),
        india_segment=sample["india_segment"],
    )
    assert len(result.equity_curve) == 120
    assert result.metrics.final_equity > 0


def test_samples_clone_and_learning_progress_endpoints(monkeypatch) -> None:
    accounts.auth_rate_limiter.reset()
    links: list[str] = []

    async def capture(_kind: str, _email: str, link: str) -> None:
        links.append(link)

    monkeypatch.setattr(accounts, "_dispatch_link", capture)

    with TestClient(main.app) as client:
        # Anonymous GET /api/samples & /api/learn/courses succeed
        samples_res = client.get("/api/samples")
        assert samples_res.status_code == 200
        assert len(samples_res.json()) >= 20

        india_samples = client.get("/api/samples?market=INDIA_NSE_NFO")
        assert india_samples.status_code == 200
        assert len(india_samples.json()) >= 7

        anon_courses = client.get("/api/learn/courses")
        assert anon_courses.status_code == 200
        assert len(anon_courses.json()) == 3
        assert all(c["completed_count"] == 0 for c in anon_courses.json())

        # Create authenticated user and clone sample + toggle learn progress
        email = f"p7user-{uuid4().hex[:8]}@example.com"
        password = "Phase7Strong!2026"
        assert (
            client.post(
                "/api/auth/signup",
                json={"email": email, "password": password, "full_name": "Course Learner"},
            ).status_code
            == 202
        )
        token = parse_qs(urlparse(links[-1]).query)["token"][0]
        assert client.post("/api/auth/verify-email", json={"token": token}).status_code == 200
        login = client.post("/api/auth/login", json={"email": email, "password": password})
        assert login.status_code == 200
        headers = {"Authorization": f"Bearer {login.json()['access_token']}"}

        clone_res = client.post("/api/samples/india-orb-15m/clone", headers=headers)
        assert clone_res.status_code == 201, clone_res.text
        proj_id = clone_res.json()["project_id"]

        files_res = client.get(f"/api/projects/{proj_id}/files", headers=headers)
        assert files_res.status_code == 200
        assert any(f["path"] == "strategy.py" for f in files_res.json())

        mark_res = client.post(
            "/api/learn/progress",
            headers=headers,
            json={
                "course_slug": "quantloom-101",
                "lesson_slug": "architecture-overview",
                "completed": True,
            },
        )
        assert mark_res.status_code == 200
        assert mark_res.json()["completed"] is True

        courses_after = client.get("/api/learn/courses", headers=headers)
        assert courses_after.status_code == 200
        q101 = next(c for c in courses_after.json() if c["slug"] == "quantloom-101")
        assert q101["completed_count"] == 1
