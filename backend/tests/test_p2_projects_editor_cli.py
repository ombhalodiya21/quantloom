from __future__ import annotations

import json
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlparse
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from quantloom_cli.main import app as cli_app
from typer.testing import CliRunner

from app import main
from app.accounts import router as accounts
from app.config import settings
from app.market_data.base import OHLCVBar
from app.market_data.hub import ProviderStatus
from app.security import SlidingWindowRateLimiter


def _make_account_factory(monkeypatch: pytest.MonkeyPatch):
    links: list[str] = []

    async def capture(_kind: str, _email: str, link: str) -> None:
        links.append(link)

    monkeypatch.setattr(accounts, "_dispatch_link", capture)
    monkeypatch.setattr(
        accounts,
        "auth_rate_limiter",
        SlidingWindowRateLimiter(max_requests=100, window_seconds=900),
    )

    def create_account(client: TestClient, label: str) -> tuple[str, dict[str, str]]:
        email = f"{label}-{uuid4().hex[:10]}@example.com"
        password = "Phase2Strong!2026"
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
        return email, {"Authorization": f"Bearer {login.json()['access_token']}"}

    return create_account


def test_p2_projects_folders_tags_sharing_versions_and_org_delete(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    create_account = _make_account_factory(monkeypatch)
    with TestClient(main.app) as client:
        _owner_email, owner_headers = create_account(client, "p2owner")
        forker_email, forker_headers = create_account(client, "p2forker")

        # 1. Create projects with folders, tags, and visibility
        p1 = client.post(
            "/api/projects",
            headers=owner_headers,
            json={
                "name": "Alpha Momentum",
                "description": "Trend breakout",
                "folder": "momentum",
                "tags": ["Crypto", "Breakout"],
                "visibility": "UNLISTED_LINK",
                "market_preset": "CRYPTO",
            },
        )
        assert p1.status_code == 201
        p1_data = p1.json()
        assert p1_data["folder"] == "momentum"
        assert p1_data["tags"] == ["crypto", "breakout"]
        assert p1_data["visibility"] == "UNLISTED_LINK"
        assert p1_data["share_token"]

        p2 = client.post(
            "/api/projects",
            headers=owner_headers,
            json={
                "name": "Beta Pairs",
                "description": "Mean reversion NSE",
                "folder": "stat-arb",
                "tags": ["nifty", "statarb"],
                "visibility": "PRIVATE",
                "market_preset": "INDIA_NSE_NFO",
            },
        )
        assert p2.status_code == 201
        p2_id = p2.json()["id"]

        # 2. Search, sort, folder/tag/market filters
        by_folder = client.get(
            "/api/projects?folder=momentum&sort=name", headers=owner_headers
        ).json()
        assert [row["name"] for row in by_folder] == ["Alpha Momentum"]

        by_tag = client.get("/api/projects?tag=statarb", headers=owner_headers).json()
        assert [row["id"] for row in by_tag] == [p2_id]

        by_query = client.get("/api/projects?q=breakout&sort=sharpe", headers=owner_headers).json()
        assert len(by_query) == 1 and by_query[0]["id"] == p1_data["id"]

        # 3. Multi-file saves, rename, version snapshots & 1-click restore
        v1 = client.put(
            f"/api/projects/{p1_data['id']}/files",
            headers=owner_headers,
            json={
                "path": "strategy.py",
                "content": (
                    "from decimal import Decimal\n"
                    "from app.backtest.strategy import BarEvent, Strategy, StrategyContext\n\n"
                    "class AlphaStrat(Strategy):\n"
                    "    def on_bar(self, context: StrategyContext, bar: BarEvent) -> None:\n"
                    "        self.buy(context.symbol, 1.0)\n"
                ),
                "commit_note": "Initial Alpha v1",
            },
        )
        assert v1.status_code == 200
        file_id = v1.json()["id"]
        assert v1.json()["version_num"] == 1

        v2 = client.put(
            f"/api/projects/{p1_data['id']}/files",
            headers=owner_headers,
            json={
                "path": "strategy.py",
                "content": "# modified v2\n",
                "commit_note": "WIP v2",
            },
        )
        assert v2.status_code == 200
        assert v2.json()["version_num"] == 2

        versions = client.get(
            f"/api/projects/{p1_data['id']}/files/{file_id}/versions",
            headers=owner_headers,
        ).json()
        assert [item["version_num"] for item in versions] == [2, 1]
        v1_id = versions[1]["id"]

        restored = client.post(
            f"/api/projects/{p1_data['id']}/files/{file_id}/restore/{v1_id}",
            headers=owner_headers,
        )
        assert restored.status_code == 200
        assert "class AlphaStrat(Strategy):" in restored.json()["content"]
        assert restored.json()["version_num"] == 3

        # Secondary nested file + rename
        helper = client.put(
            f"/api/projects/{p1_data['id']}/files",
            headers=owner_headers,
            json={"path": "indicators/ema.py", "content": "def ema(x):\n    return x\n"},
        )
        assert helper.status_code == 200
        renamed = client.put(
            f"/api/projects/{p1_data['id']}/files",
            headers=owner_headers,
            json={
                "path": "indicators/ema.py",
                "new_path": "indicators/momentum.py",
                "content": "def ema(x):\n    return x\n",
                "commit_note": "Rename helper",
            },
        )
        assert renamed.status_code == 200
        assert renamed.json()["path"] == "indicators/momentum.py"

        # 4. Unauthenticated Share Snapshot & Authenticated Fork/Clone
        share_token = p1_data["share_token"]
        shared_res = client.get(f"/api/share/project/{share_token}")
        assert shared_res.status_code == 200
        shared_body = shared_res.json()
        assert shared_body["project"]["id"] == p1_data["id"]
        assert {f["path"] for f in shared_body["files"]} == {
            "strategy.py",
            "indicators/momentum.py",
        }

        fork_res = client.post(
            f"/api/share/project/{share_token}/clone",
            headers=forker_headers,
        )
        assert fork_res.status_code == 201
        fork_id = fork_res.json()["id"]
        assert fork_id != p1_data["id"]
        fork_files = client.get(f"/api/projects/{fork_id}/files", headers=forker_headers).json()
        assert len(fork_files) == 2

        # Setting PRIVATE revokes public share link cleanly
        assert (
            client.patch(
                f"/api/projects/{p1_data['id']}",
                headers=owner_headers,
                json={"visibility": "PRIVATE"},
            ).status_code
            == 200
        )
        assert client.get(f"/api/share/project/{share_token}").status_code == 404

        # 5. Organization OWNER-only DELETE
        org_res = client.post("/api/orgs", headers=owner_headers, json={"name": "P2 Quant Team"})
        assert org_res.status_code == 201
        org_id = org_res.json()["id"]
        assert (
            client.post(
                f"/api/orgs/{org_id}/members",
                headers=owner_headers,
                json={"email": forker_email, "role": "ADMIN"},
            ).status_code
            == 201
        )
        org_proj = client.post(
            "/api/projects",
            headers=owner_headers,
            json={"name": "Org Strategy", "org_id": org_id},
        )
        assert org_proj.status_code == 201

        assert client.delete(f"/api/orgs/{org_id}", headers=forker_headers).status_code == 403
        assert client.delete(f"/api/orgs/{org_id}", headers=owner_headers).status_code == 200
        assert client.get(f"/api/orgs/{org_id}", headers=owner_headers).status_code == 404
        orphan_proj = client.get(
            f"/api/projects/{org_proj.json()['id']}", headers=owner_headers
        ).json()
        assert orphan_proj["org_id"] is None

        # 6. Checklist shorthand aliases & recent activity feed
        chk = client.patch(
            "/api/onboarding/checklist",
            headers=owner_headers,
            json={"steps": {"create": True, "backtest": True}},
        )
        assert chk.status_code == 200
        assert chk.json()["steps"]["create_project"] is True
        assert chk.json()["steps"]["run_backtest"] is True

        activity = client.get("/api/activity/recent", headers=owner_headers)
        assert activity.status_code == 200
        actions = {ev["action"] for ev in activity.json()}
        assert {"PROJECT_CREATED", "FILE_SAVED", "FILE_RESTORED", "ORG_DELETED"} <= actions


def test_p2_editor_validate_inline_ast_markers(monkeypatch: pytest.MonkeyPatch) -> None:
    create_account = _make_account_factory(monkeypatch)
    with TestClient(main.app) as client:
        _email, headers = create_account(client, "p2editor")

        # Valid Strategy with Decimal
        ok_res = client.post(
            "/api/editor/validate",
            headers=headers,
            json={
                "path": "strategy.py",
                "code": (
                    "from decimal import Decimal\n"
                    "from app.backtest.strategy import BarEvent, Strategy, StrategyContext\n\n"
                    "class MyStrat(Strategy):\n"
                    "    def on_bar(self, context: StrategyContext, bar: BarEvent) -> None:\n"
                    "        qty = Decimal('0.5')\n"
                    "        self.buy(context.symbol, float(qty))\n"
                ),
            },
        )
        assert ok_res.status_code == 200
        assert ok_res.json()["valid"] is True
        assert ok_res.json()["markers"] == []

        # Blocked OS import reports line/col error
        blocked_res = client.post(
            "/api/editor/validate",
            headers=headers,
            json={
                "path": "strategy.py",
                "code": "import os\nclass S(Strategy):\n    def on_bar(self, c, b): pass\n",
            },
        )
        assert blocked_res.status_code == 200
        blocked = blocked_res.json()
        assert blocked["valid"] is False
        assert blocked["markers"][0]["line"] == 1
        assert blocked["markers"][0]["severity"] == "error"

        # Syntax error reports exact line
        syn_res = client.post(
            "/api/editor/validate",
            headers=headers,
            json={"path": "strategy.py", "code": "def broken(:\n    pass\n"},
        )
        assert syn_res.status_code == 200
        assert syn_res.json()["valid"] is False
        assert syn_res.json()["markers"][0]["line"] == 1


def test_p2_quantloom_cli_multifile_projects_watch_and_backtest(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(settings, "auth_dev_mock", True)
    monkeypatch.setattr(settings, "quantloom_api_token", "")
    monkeypatch.setenv("QUANTLOOM_CLI_CONFIG", str(tmp_path / "cli_config.json"))
    runner = CliRunner()

    with TestClient(main.app) as api_client:
        class TestTransportClient:
            def __init__(
                self,
                base_url: str = "",
                headers: dict[str, str] | None = None,
                **_kw: Any,
            ) -> None:
                self._headers = headers or {}

            def __enter__(self) -> TestTransportClient:
                return self

            def __exit__(self, *args: Any) -> None:
                return None

            def get(self, url: str, headers: dict[str, str] | None = None) -> Any:
                return api_client.get(url, headers={**self._headers, **(headers or {})})

            def post(
                self,
                url: str,
                json: Any = None,
                headers: dict[str, str] | None = None,
            ) -> Any:
                return api_client.post(
                    url,
                    json=json,
                    headers={**self._headers, **(headers or {})},
                )

        monkeypatch.setattr("quantloom_cli.main.httpx.Client", TestTransportClient)

        res_login = runner.invoke(cli_app, ["login", "--url", "http://127.0.0.1:8000"])
        assert res_login.exit_code == 0, res_login.stdout

        proj_dir = tmp_path / "multi_proj"
        res_init = runner.invoke(cli_app, ["init", str(proj_dir), "--symbol", "BTCUSDT"])
        assert res_init.exit_code == 0
        assert (proj_dir / ".quantloom.json").exists()

        # Add a nested helper file for multi-file sync
        (proj_dir / "indicators").mkdir()
        (proj_dir / "indicators" / "filters.py").write_text(
            "def clamp(v: float) -> float:\n    return max(0.0, v)\n",
            encoding="utf-8",
        )

        res_push = runner.invoke(cli_app, ["push", str(proj_dir), "--note", "Multi-file sync"])
        assert res_push.exit_code == 0, res_push.stdout
        assert "2 files" in res_push.stdout

        manifest = json.loads((proj_dir / ".quantloom.json").read_text(encoding="utf-8"))
        project_id = manifest["project_id"]
        assert project_id

        res_list = runner.invoke(cli_app, ["projects", "list"])
        assert res_list.exit_code == 0, res_list.stdout
        assert project_id in res_list.stdout or "multi_proj" in res_list.stdout

        pulled_dir = tmp_path / "pulled_multi"
        res_pull = runner.invoke(cli_app, ["pull", project_id, "--dir", str(pulled_dir)])
        assert res_pull.exit_code == 0, res_pull.stdout
        assert (pulled_dir / "strategy.py").exists()
        assert (pulled_dir / "indicators" / "filters.py").exists()
        assert (pulled_dir / ".quantloom.json").exists()

        res_watch = runner.invoke(cli_app, ["watch", str(proj_dir), "--once"])
        assert res_watch.exit_code == 0, res_watch.stdout
        assert "Synced" in res_watch.stdout

        async def fake_candles(*_args: Any, **_kwargs: Any):
            bars = [
                OHLCVBar(
                    timestamp=1700000000 + i * 3600,
                    open=100.0 + i * 0.25,
                    high=101.0 + i * 0.25,
                    low=99.5 + i * 0.25,
                    close=100.2 + i * 0.25,
                    volume=1200.0,
                )
                for i in range(60)
            ]
            return (
                "binance",
                bars,
                ProviderStatus(provider="binance", label="Mock Binance", configured=True),
                False,
            )

        monkeypatch.setattr(main.market_registry, "get_candles", fake_candles)
        res_bt = runner.invoke(
            cli_app,
            ["backtest", str(proj_dir), "--symbol", "BTCUSDT", "--trials", "3"],
        )
        assert res_bt.exit_code == 0, res_bt.stdout
        assert "Deflated Sharpe Ratio (DSR)" in res_bt.stdout

        act_rows = api_client.get("/api/activity/recent").json()
        assert any(row["action"] == "BACKTEST_RUN" for row in act_rows)
