from __future__ import annotations

from urllib.parse import parse_qs, urlparse
from uuid import uuid4

from fastapi.testclient import TestClient

from app import main
from app.accounts import router as accounts
from app.backtest.engine import run_event_driven_backtest
from app.backtest.sandbox import validate_strategy_ast
from app.backtest.worker import _instantiate_strategy
from app.community.sanitizer import sanitize_markdown_text
from app.education.samples import SAMPLE_ALGORITHMS
from app.market_data.hub import generate_fallback_candles
from app.security import SlidingWindowRateLimiter


def test_every_seeded_sample_passes_ast_and_smoke_backtest() -> None:
    """Every seeded strategy in /api/samples (>=20) passes AST validation & synthetic smoke run."""
    assert len(SAMPLE_ALGORITHMS) >= 20
    for sample in SAMPLE_ALGORITHMS:
        code = str(sample["code"])
        validate_strategy_ast(code)
        strat = _instantiate_strategy(code)
        bars = generate_fallback_candles(
            str(sample["default_symbol"]),
            timeframe=str(sample["timeframe"]),
            limit=80,
        )
        res = run_event_driven_backtest(
            strategy=strat,
            bars=bars,
            symbol=str(sample["default_symbol"]),
            timeframe=str(sample["timeframe"]),
            commission_model=str(sample.get("commission_model") or "binance_spot"),
            india_segment=sample.get("india_segment"),
        )
        assert len(res.equity_curve) > 0


def test_nh3_xss_sanitization_strips_scripts_and_handlers() -> None:
    dirty = (
        '<script>alert(1)</script><img src=x onerror="alert(2)">'
        '<a href="javascript:alert(3)">click</a> **safe bold**'
    )
    cleaned = sanitize_markdown_text(dirty)
    assert "<script" not in cleaned.lower()
    assert "onerror" not in cleaned.lower()
    assert "javascript:" not in cleaned.lower()
    assert "**safe bold**" in cleaned


def test_community_strategies_ratings_leaderboard_forum_and_public_routes(monkeypatch) -> None:
    links: list[str] = []

    async def capture(_kind: str, _email: str, link: str) -> None:
        links.append(link)

    monkeypatch.setattr(accounts, "_dispatch_link", capture)
    monkeypatch.setattr(
        accounts,
        "auth_rate_limiter",
        SlidingWindowRateLimiter(max_requests=100, window_seconds=900),
    )
    monkeypatch.setattr(
        main,
        "public_contact_rate_limiter",
        SlidingWindowRateLimiter(max_requests=3, window_seconds=3600),
    )

    def create_account(client: TestClient, label: str) -> str:
        email = f"{label}-{uuid4().hex[:8]}@example.com"
        password = "Sprint1Strong!2026"
        assert (
            client.post(
                "/api/auth/signup",
                json={"email": email, "password": password, "full_name": label},
            ).status_code
            == 202
        )
        token = parse_qs(urlparse(links[-1]).query)["token"][0]
        assert client.post("/api/auth/verify-email", json={"token": token}).status_code == 200
        login = client.post("/api/auth/login", json={"email": email, "password": password})
        assert login.status_code == 200
        return str(login.json()["access_token"])

    with TestClient(main.app) as client:
        author_headers = {"Authorization": f"Bearer {create_account(client, 's1author')}"}
        rater_headers = {"Authorization": f"Bearer {create_account(client, 's1rater')}"}

        # 1. Publish a low-trade candidate (<30 trades) and a high-trade DSR candidate (>=30 trades)
        sample_code = SAMPLE_ALGORITHMS[0]["code"]
        low_res = client.post(
            "/api/community/strategies",
            headers=author_headers,
            json={
                "title": "Low Trade Overfit <script>alert(1)</script>",
                "summary": "Only 5 trades <img src=x onerror=alert(1)>",
                "market_preset": "CRYPTO",
                "symbol": "BTCUSDT",
                "timeframe": "1h",
                "code": sample_code,
                "metrics": {"sharpe_ratio": 4.2, "dsr_score": 0.99, "trade_count": 5},
                "verdict": "PAPER-READY",
            },
        )
        assert low_res.status_code == 201, low_res.text
        low_body = low_res.json()
        assert "<script" not in low_body["title"].lower()
        assert "onerror" not in low_body["summary"].lower()
        assert low_body["qualified_leaderboard"] is False

        qual_res = client.post(
            "/api/community/strategies",
            headers=author_headers,
            json={
                "title": "Qualified Momentum Alpha",
                "summary": "Verified 45 trades",
                "market_preset": "CRYPTO",
                "symbol": "BTCUSDT",
                "timeframe": "1h",
                "code": sample_code,
                "metrics": {"sharpe_ratio": 1.85, "dsr_score": 0.96, "trade_count": 45},
                "verdict": "PAPER-READY",
            },
        )
        assert qual_res.status_code == 201
        qual_id = qual_res.json()["id"]
        assert qual_res.json()["qualified_leaderboard"] is True

        # 2. Rating deduplication: same user rating twice updates instead of duplicating
        r1 = client.post(
            f"/api/community/strategies/{qual_id}/rate",
            headers=rater_headers,
            json={"stars": 2, "review": "Initial check <script>xss()</script>"},
        )
        assert r1.status_code == 200
        assert r1.json()["rating_count"] == 1
        assert r1.json()["avg_rating"] == 2.0

        r2 = client.post(
            f"/api/community/strategies/{qual_id}/rate",
            headers=rater_headers,
            json={"stars": 5, "review": "Revised after slippage tuning"},
        )
        assert r2.status_code == 200
        assert r2.json()["rating_count"] == 1
        assert r2.json()["avg_rating"] == 5.0

        # 3. DSR Leaderboard ranks qualified strategies ahead of <30-trade gaming rows
        lb = client.get("/api/community/leaderboard", params={"sort": "dsr"})
        assert lb.status_code == 200
        lb_rows = lb.json()
        assert len(lb_rows) >= 2
        qual_idx = next(i for i, r in enumerate(lb_rows) if r["id"] == qual_id)
        low_idx = next(i for i, r in enumerate(lb_rows) if r["id"] == low_body["id"])
        assert qual_idx < low_idx

        # 4. Forum accepted-answer ownership enforcement + XSS stripping
        post_res = client.post(
            "/api/community/forum",
            headers=author_headers,
            json={
                "title": "DSR Question <script>bad()</script>",
                "body": "How many trials are safe?",
                "tags": ["dsr-overfitting", "backtesting"],
            },
        )
        assert post_res.status_code == 201
        post_id = post_res.json()["id"]
        assert "<script" not in post_res.json()["title"].lower()

        rep_res = client.post(
            f"/api/community/forum/{post_id}/replies",
            headers=rater_headers,
            json={"body": "Use DSR >= 0.85 with walk-forward validation."},
        )
        assert rep_res.status_code == 201
        rep_id = rep_res.json()["id"]

        # Outsider cannot mark accepted answer -> 403
        deny_acc = client.post(
            f"/api/community/forum/{post_id}/replies/{rep_id}/accept",
            headers=rater_headers,
        )
        assert deny_acc.status_code == 403

        # Author marks accepted answer -> 200
        allow_acc = client.post(
            f"/api/community/forum/{post_id}/replies/{rep_id}/accept",
            headers=author_headers,
        )
        assert allow_acc.status_code == 200
        assert allow_acc.json()["is_accepted_answer"] is True

        # 5. Public status uptime bars & zero secret leakage + changelog + contact rate limit
        status_res = client.get("/api/public/status", params={"include_uptime": "true"})
        assert status_res.status_code == 200
        st_body = status_res.json()
        assert "uptime_days_30" in st_body
        assert len(st_body["uptime_days_30"]["api"]) == 30
        raw_status_txt = status_res.text.lower()
        assert "api_key" not in raw_status_txt
        assert "secret" not in raw_status_txt
        assert "password" not in raw_status_txt

        cl_res = client.get("/api/public/changelog")
        assert cl_res.status_code == 200
        assert isinstance(cl_res.json()["releases"], list)
        assert len(cl_res.json()["releases"]) >= 1

        for idx in range(3):
            ok_c = client.post(
                "/api/public/contact",
                json={
                    "name": f"Visitor {idx}",
                    "email": "visitor@example.com",
                    "subject": "Question <script>alert(1)</script>",
                    "message": "Interested in self-hosted Docker deployment options.",
                },
            )
            assert ok_c.status_code == 202

        limited = client.post(
            "/api/public/contact",
            json={
                "name": "Visitor 4",
                "email": "visitor@example.com",
                "subject": "Rate limit check",
                "message": "Should be throttled at 4th call within test window.",
            },
        )
        assert limited.status_code == 429
