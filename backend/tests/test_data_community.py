from __future__ import annotations

import time
from urllib.parse import parse_qs, urlparse
from uuid import uuid4

from fastapi.testclient import TestClient

from app import main
from app.accounts import router as accounts
from app.community.sanitizer import sanitize_markdown_text
from app.education.samples import SAMPLE_ALGORITHMS


def _create_user_headers(
    client: TestClient,
    links: list[str],
    label: str,
) -> dict[str, str]:
    accounts.auth_rate_limiter.reset()
    email = f"{label}-{uuid4().hex[:8]}@example.com"
    password = "Phase8Strong!2026"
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
    return {"Authorization": f"Bearer {login.json()['access_token']}"}


def test_xss_sanitizer_strips_executable_payloads() -> None:
    payload = (
        '<script>alert("xss")</script>'
        '<img src=x onerror="fetch(\'https://evil.example\')" />'
        "[click](javascript:alert(1)) safe markdown **bold**"
    )
    cleaned = sanitize_markdown_text(payload)
    assert "<script" not in cleaned.lower()
    assert "onerror=" not in cleaned.lower()
    assert "javascript:" not in cleaned.lower()
    assert "safe markdown **bold**" in cleaned

    # Regression lock against polynomial ReDoS on pathological '<' / '<svg' input
    adversarial = "<   <svg" * 2000 + " <" * 2000 + " trailing"
    t0 = time.perf_counter()
    res = sanitize_markdown_text(adversarial)
    assert time.perf_counter() - t0 < 0.5
    assert res.endswith("trailing")


def test_datasets_preview_export_strategy_explorer_and_forum_auth(monkeypatch) -> None:
    links: list[str] = []

    async def capture(_kind: str, _email: str, link: str) -> None:
        links.append(link)

    monkeypatch.setattr(accounts, "_dispatch_link", capture)

    with TestClient(main.app) as client:
        # 1. Datasets catalog, preview & CSV/JSON export headers
        ds_list = client.get("/api/datasets")
        assert ds_list.status_code == 200
        assert len(ds_list.json()) >= 6

        preview_res = client.get(
            "/api/datasets/binance-spot-ohlcv/preview?symbol=BTCUSDT&timeframe=1h&limit=40"
        )
        assert preview_res.status_code == 200
        assert preview_res.json()["bar_count"] == 40

        export_csv = client.get(
            "/api/datasets/quantloom-synthetic-stress/export"
            "?format=csv&symbol=BTCUSDT&timeframe=1h&limit=30"
        )
        assert export_csv.status_code == 200
        assert (
            export_csv.headers["content-disposition"]
            == 'attachment; filename="quantloom-quantloom-synthetic-stress-btcusdt-1h.csv"'
        )
        assert export_csv.headers["x-content-type-options"] == "nosniff"
        assert export_csv.text.startswith("timestamp,open,high,low,close,volume")

        export_json = client.get(
            "/api/datasets/quantloom-synthetic-stress/export"
            "?format=json&symbol=SPY&timeframe=1d&limit=20"
        )
        assert export_json.status_code == 200
        assert ".json" in export_json.headers["content-disposition"]
        assert len(export_json.json()["bars"]) == 20

        # 2. Authenticate two distinct users for ownership + publish/clone checks
        author_headers = _create_user_headers(client, links, "p8author")
        other_headers = _create_user_headers(client, links, "p8other")

        # Unsafe strategy AST rejected on publish
        bad_pub = client.post(
            "/api/community/strategies",
            headers=author_headers,
            json={
                "title": "Malicious",
                "code": "import os\nos.system('whoami')",
                "symbol": "BTCUSDT",
            },
        )
        assert bad_pub.status_code == 400

        # Publish sanitized strategy snapshot & clone it
        pub_res = client.post(
            "/api/community/strategies",
            headers=author_headers,
            json={
                "title": "Public Trend Follower <script>alert(1)</script>",
                "summary": "Clean sanitized snapshot",
                "market_preset": "CRYPTO",
                "symbol": "BTCUSDT",
                "timeframe": "1h",
                "code": SAMPLE_ALGORITHMS[0]["code"],
                "metrics": {
                    "sharpe_ratio": 1.85,
                    "cagr_pct": 22.0,
                    "max_drawdown_pct": 7.4,
                    "secret_api_key": "must-not-leak",
                },
                "sparkline": [100.0, 104.0, 111.5],
                "verdict": "PAPER-READY",
            },
        )
        assert pub_res.status_code == 201, pub_res.text
        strat = pub_res.json()
        assert "<script" not in strat["title"].lower()
        assert "secret_api_key" not in strat["metrics"]
        assert strat["metrics"]["verdict"] == "PAPER-READY"

        clone_res = client.post(
            f"/api/community/strategies/{strat['id']}/clone",
            headers=other_headers,
        )
        assert clone_res.status_code == 201
        assert clone_res.json()["project_id"]

        # 3. Community Forum Q&A starter tags, XSS sanitization & ownership rules
        starter_forum = client.get("/api/community/forum?tag=sebi-2026")
        assert starter_forum.status_code == 200
        assert len(starter_forum.json()) >= 1

        q_res = client.post(
            "/api/community/forum",
            headers=author_headers,
            json={
                "title": "How does Kotak freeze qty work?",
                "body": "Testing <script>evil()</script> **SEBI MPP** <img src=x onerror=alert(1)>",
                "tags": ["kotak-neo", "sebi-2026"],
            },
        )
        assert q_res.status_code == 201
        post_id = q_res.json()["id"]
        assert "<script" not in q_res.json()["body"].lower()
        assert "onerror=" not in q_res.json()["body"].lower()

        reply_res = client.post(
            f"/api/community/forum/{post_id}/replies",
            headers=other_headers,
            json={"body": "Uses slice_order_by_freeze_qty in kotak_neo_adapter.py"},
        )
        assert reply_res.status_code == 201
        reply_id = reply_res.json()["id"]

        # Non-author cannot accept an answer or delete the question
        assert (
            client.post(
                f"/api/community/forum/{post_id}/replies/{reply_id}/accept",
                headers=other_headers,
            ).status_code
            == 403
        )
        assert (
            client.delete(
                f"/api/community/forum/{post_id}",
                headers=other_headers,
            ).status_code
            == 403
        )

        # Post author CAN accept answer & delete thread
        acc_res = client.post(
            f"/api/community/forum/{post_id}/replies/{reply_id}/accept",
            headers=author_headers,
        )
        assert acc_res.status_code == 200
        assert acc_res.json()["is_accepted_answer"] is True

        # Shared Research Feed create + comment + XSS guard
        res_post = client.post(
            "/api/community/research",
            headers=author_headers,
            json={
                "title": "Walk-Forward Basis Study",
                "summary": "OOS check",
                "body": "Valid analysis <script>bad()</script> across 2026 bars.",
                "tags": ["binance", "backtesting"],
            },
        )
        assert res_post.status_code == 201
        assert "<script" not in res_post.json()["body"].lower()

        res_comment = client.post(
            f"/api/community/research/{res_post.json()['id']}/comments",
            headers=other_headers,
            json={"body": "Great out-of-sample stability check!"},
        )
        assert res_comment.status_code == 201
