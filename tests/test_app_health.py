"""Health, mode, and baseline route contract tests for QuantLoom."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from app import app
from core.config import APP_VERSION, Settings


def _make_settings(**overrides: object) -> Settings:
    return Settings(_env_file=None, **overrides)


def test_health_endpoint_contract() -> None:
    with TestClient(app) as client:
        response = client.get("/api/health")

    assert response.status_code == 200
    payload = response.json()
    assert payload["status"] == "ok"
    assert payload["version"] == APP_VERSION == "3.0.0"
    assert payload["mode"] in {"local", "public"}
    assert payload["auth_required"] is False
    assert isinstance(payload["broker_execution_enabled"], bool)


def test_public_mode_forces_broker_execution_disabled(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("QUANTLOOM_MODE", "public")
    monkeypatch.setenv("QUANTLOOM_BROKER_EXECUTION_ENABLED", "true")
    settings = Settings(_env_file=None)

    assert settings.mode == "public"
    assert settings.broker_execution_enabled is False

    # Even explicit construction or later mutation cannot enable execution in public mode.
    explicit = _make_settings(mode="public", broker_execution_enabled=True)
    assert explicit.broker_execution_enabled is False
    explicit.broker_execution_enabled = True
    assert explicit.broker_execution_enabled is False


def test_invalid_mode_is_rejected() -> None:
    with pytest.raises(ValidationError):
        _make_settings(mode="staging")


def test_public_app_health_reports_broker_execution_disabled(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from app import create_app

    monkeypatch.setenv("QUANTLOOM_MODE", "public")
    monkeypatch.setenv("QUANTLOOM_BROKER_EXECUTION_ENABLED", "true")
    public_app = create_app(Settings(_env_file=None))

    with TestClient(public_app) as client:
        response = client.get("/api/health")

    assert response.status_code == 200
    payload = response.json()
    assert payload["mode"] == "public"
    assert payload["auth_required"] is False
    assert payload["broker_execution_enabled"] is False


def test_route_surface_is_minimal() -> None:
    route_paths = {str(getattr(route, "path", "")) for route in app.routes}
    assert "/api/health" in route_paths
    # Plus the optional built-frontend mount, market/system routes, calendar and
    # contract-master routes, macro/news/filings/calendar routes, fundamentals/
    # peers routes, Indian F&O chain plus cash-market flow routes, and payoff
    # presets plus simulation routes.
    assert route_paths <= {
        "/api/health",
        "/api/state/watchlists",
        "/api/state/watchlists/{canonical_id}",
        "/api/market/instruments",
        "/api/market/bars",
        "/api/system/feed-mode",
        "/api/calendar/status",
        "/api/calendar/expiries",
        "/api/calendar/contract-lot",
        "/api/fno/chain",
        "/api/fno/snapshots",
        "/api/fno/payoff/presets",
        "/api/fno/payoff/simulate",
        "/api/india/flow/delivery",
        "/api/india/flow/fii-dii",
        "/api/macro/pulse",
        "/api/macro/news",
        "/api/macro/calendar",
        "/api/macro/refresh",
        "/api/fundamentals/{canonical_id}",
        "/api/fundamentals/{canonical_id}/peers",
        "/ws/market",
        "",
    }
