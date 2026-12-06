from __future__ import annotations

from urllib.parse import parse_qs, urlparse
from uuid import uuid4

from fastapi.testclient import TestClient

from app import main
from app.accounts import router as accounts


def _signup_and_login(
    client: TestClient,
    links: list[str],
    label: str,
) -> dict[str, str]:
    email = f"{label}-{uuid4().hex[:8]}@example.com"
    password = "Phase6Strong!2026"
    signup = client.post(
        "/api/auth/signup",
        json={"email": email, "password": password, "full_name": label},
    )
    assert signup.status_code == 202
    token = parse_qs(urlparse(links[-1]).query)["token"][0]
    assert client.post("/api/auth/verify-email", json={"token": token}).status_code == 200
    login = client.post("/api/auth/login", json={"email": email, "password": password})
    assert login.status_code == 200
    return {"Authorization": f"Bearer {login.json()['access_token']}"}


def test_sandboxed_notebook_execution_ast_escape_df_and_ipynb(monkeypatch) -> None:
    links: list[str] = []

    async def capture(_kind: str, _email: str, link: str) -> None:
        links.append(link)

    monkeypatch.setattr(accounts, "_dispatch_link", capture)

    with TestClient(main.app) as client:
        owner_headers = _signup_and_login(client, links, "p6nbowner")
        outsider_headers = _signup_and_login(client, links, "p6nboutsider")

        proj_res = client.post(
            "/api/projects",
            headers=owner_headers,
            json={
                "name": "Phase 6 Quant Notebook",
                "description": "Exploratory alpha notebook",
                "market_preset": "CRYPTO",
            },
        )
        assert proj_res.status_code == 201
        project_id = proj_res.json()["id"]

        list_res = client.get(f"/api/notebooks?project_id={project_id}", headers=owner_headers)
        assert list_res.status_code == 200
        notebooks = list_res.json()
        assert len(notebooks) == 1
        nb_id = notebooks[0]["id"]

        # Outsider is blocked from accessing owner's notebook
        assert (
            client.get(f"/api/notebooks/{nb_id}", headers=outsider_headers).status_code == 404
        )

        # Execute valid NumPy/Pandas + ql_data + ql_chart cell returning DataFrame & stdout
        exec_1 = client.post(
            f"/api/notebooks/{nb_id}/execute-cell",
            headers=owner_headers,
            json={
                "cell_id": "cell-1",
                "symbol": "BTCUSDT",
                "timeframe": "1h",
                "source": "synthetic",
                "limit": 40,
                "code": (
                    'df = ql_data.ohlcv("BTCUSDT", timeframe="1h", source="synthetic", limit=40)\n'
                    'df["ret"] = df["close"].pct_change()\n'
                    'mean_ret = float(np.nanmean(df["ret"]))\n'
                    'print("BARS_OK", len(df))\n'
                    'ql_chart.line(df.dropna(), title="BTC Close", y_cols=["close"])\n'
                    'df.tail(5)[["timestamp", "close", "ret"]]'
                ),
            },
        )
        assert exec_1.status_code == 200, exec_1.text
        res_1 = exec_1.json()
        assert "BARS_OK 40" in res_1["stdout"]
        assert res_1["execution_count"] == 1
        out_types = [o["output_type"] for o in res_1["outputs"]]
        assert "chart_json" in out_types
        assert "dataframe" in out_types
        df_out = next(o for o in res_1["outputs"] if o["output_type"] == "dataframe")
        assert df_out["shape"] == [5, 3]
        assert df_out["columns"] == ["timestamp", "close", "ret"]

        # Execute cell 2 verifying persistent kernel state from cell 1 (JSON-safe DataFrame)
        exec_2 = client.post(
            f"/api/notebooks/{nb_id}/execute-cell",
            headers=owner_headers,
            json={
                "cell_id": "cell-2",
                "code": 'print("PERSISTED_ROWS", len(df), "MEAN", round(mean_ret, 6))',
            },
        )
        assert exec_2.status_code == 200, exec_2.text
        assert "PERSISTED_ROWS 40" in exec_2.json()["stdout"]

        # Blocked AST escape attempts inside notebook cell
        escape_attempts = [
            'import os\nos.system("echo pwned")',
            'open("/etc/passwd").read()',
            "(1).__class__.__base__.__subclasses__()",
        ]
        for bad_code in escape_attempts:
            bad_res = client.post(
                f"/api/notebooks/{nb_id}/execute-cell",
                headers=owner_headers,
                json={"cell_id": "cell-bad", "code": bad_code},
            )
            assert bad_res.status_code == 400
            assert "Blocked" in bad_res.json()["detail"]

        # Export valid nbformat v4 JSON and round-trip import it back
        exp_res = client.get(f"/api/notebooks/{nb_id}/export-ipynb", headers=owner_headers)
        assert exp_res.status_code == 200
        ipynb_doc = exp_res.json()
        assert ipynb_doc["nbformat"] == 4
        assert ipynb_doc["nbformat_minor"] == 5
        assert len(ipynb_doc["cells"]) >= 2

        imp_res = client.post(
            f"/api/notebooks/{nb_id}/import-ipynb",
            headers=owner_headers,
            json={"title": "Imported Alpha Study", "ipynb": ipynb_doc},
        )
        assert imp_res.status_code == 200
        assert imp_res.json()["title"] == "Imported Alpha Study"
        assert len(imp_res.json()["cells"]) == len(ipynb_doc["cells"])

        # Restart kernel clears execution state
        restart_res = client.post(f"/api/notebooks/{nb_id}/restart", headers=owner_headers)
        assert restart_res.status_code == 200
        assert restart_res.json()["restarted"] is True
        after_restart = client.post(
            f"/api/notebooks/{nb_id}/execute-cell",
            headers=owner_headers,
            json={"cell_id": "cell-1", "code": "df.shape"},
        )
        assert after_restart.status_code == 200
        assert "NameError" in after_restart.json()["stderr"]


def test_research_pipeline_crud_stage_transitions_and_spawn(monkeypatch) -> None:
    links: list[str] = []

    async def capture(_kind: str, _email: str, link: str) -> None:
        links.append(link)

    monkeypatch.setattr(accounts, "_dispatch_link", capture)

    with TestClient(main.app) as client:
        owner_headers = _signup_and_login(client, links, "p6pipeowner")
        outsider_headers = _signup_and_login(client, links, "p6pipeoutsider")

        created = client.post(
            "/api/pipeline/ideas",
            headers=owner_headers,
            json={
                "title": "Nifty Opening Range Breakout",
                "hypothesis": "First 15m range breakout with VWAP trend confirmation.",
                "asset_class": "INDIA_NSE_NFO",
                "stage": "IDEATION",
                "priority": "HIGH",
            },
        )
        assert created.status_code == 201, created.text
        idea = created.json()
        idea_id = idea["id"]
        assert idea["stage"] == "IDEATION"

        listed = client.get(
            "/api/pipeline/ideas?asset_class=INDIA_NSE_NFO",
            headers=owner_headers,
        )
        assert listed.status_code == 200
        assert any(item["id"] == idea_id for item in listed.json())

        # Outsider cannot see private user's pipeline idea
        assert (
            client.patch(
                f"/api/pipeline/ideas/{idea_id}",
                headers=outsider_headers,
                json={"stage": "PAPER"},
            ).status_code
            == 404
        )

        # Spawn Project & Notebook in 1 click (advances IDEATION -> RESEARCH)
        spawned = client.post(
            f"/api/pipeline/ideas/{idea_id}/spawn",
            headers=owner_headers,
        )
        assert spawned.status_code == 201, spawned.text
        spawn_data = spawned.json()
        assert spawn_data["project_id"]
        assert spawn_data["notebook_id"]
        assert spawn_data["idea"]["stage"] == "RESEARCH"

        # Verify spawned project & notebook exist and are accessible
        proj_files = client.get(
            f"/api/projects/{spawn_data['project_id']}/files",
            headers=owner_headers,
        )
        assert proj_files.status_code == 200
        assert any(f["path"] == "strategy.py" for f in proj_files.json())

        # Transition across stages & set 4-Gate verdict
        for next_stage in ("BACKTESTING", "VALIDATION", "PAPER"):
            patch_res = client.patch(
                f"/api/pipeline/ideas/{idea_id}",
                headers=owner_headers,
                json={
                    "stage": next_stage,
                    "scorecard_verdict": "PAPER-READY" if next_stage != "BACKTESTING" else None,
                },
            )
            assert patch_res.status_code == 200
            assert patch_res.json()["stage"] == next_stage

        del_res = client.delete(f"/api/pipeline/ideas/{idea_id}", headers=owner_headers)
        assert del_res.status_code == 200
        assert del_res.json()["deleted"] is True
