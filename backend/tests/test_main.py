from fastapi.testclient import TestClient

from app.main import app

client = TestClient(app)


def test_health_endpoint() -> None:
    response = client.get("/health")
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "ok"
    assert body["engine"] == "quantloom-core"
    assert body["sandbox_mode"] in {"CONTAINER", "DEV_SUBPROCESS_MODE"}


def test_cors_allows_localhost_3000() -> None:
    response = client.options(
        "/health",
        headers={
            "Origin": "http://localhost:3000",
            "Access-Control-Request-Method": "GET",
        },
    )
    assert response.status_code == 200
    assert response.headers.get("access-control-allow-origin") == "http://localhost:3000"


def test_screener_and_candles_endpoints() -> None:
    screener_res = client.get("/api/v1/screener")
    assert screener_res.status_code == 200
    items = screener_res.json()
    assert len(items) >= 5

    candles_res = client.get("/api/v1/candles/NVDA")
    assert candles_res.status_code == 200
    bars = candles_res.json()
    assert len(bars) == 90
    assert {"time", "open", "high", "low", "close", "ema21"}.issubset(bars[0].keys())


def test_workspace_and_kill_switch_flow() -> None:
    ws_before = client.get("/api/v1/workspace/paper?symbol=NVDA")
    assert ws_before.status_code == 200
    assert ws_before.json()["kill_switch_engaged"] is False

    halt = client.post(
        "/api/v1/kill-switch",
        json={"environment": "paper", "reason": "Automated pytest verification"},
    )
    assert halt.status_code == 200
    assert halt.json()["halted"] is True

    ws_after = client.get("/api/v1/workspace/paper?symbol=NVDA")
    assert ws_after.status_code == 200
    assert ws_after.json()["kill_switch_engaged"] is True
    assert ws_after.json()["positions"] == []

    reset = client.post("/api/v1/kill-switch/reset/paper")
    assert reset.status_code == 200
    assert reset.json()["halted"] is False
