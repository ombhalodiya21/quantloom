from __future__ import annotations

import asyncio
import logging
import math
from pathlib import Path
from typing import Any
from unittest.mock import AsyncMock

import httpx
import numpy as np
import pytest
from cryptography.fernet import Fernet
from fastapi.testclient import TestClient
from quantloom_cli.main import app as cli_app
from scipy import stats
from typer.testing import CliRunner

from app import main as main_mod
from app.auth import oauth as oauth_mod
from app.config import settings
from app.logging_security import SecretScrubberFilter, scrub_secrets
from app.market_data.base import OHLCVBar
from app.market_data.hub import ProviderStatus
from app.notifications.inbox import clear_dev_inbox_messages
from app.paper import create_paper_engine, create_paper_session_factory
from app.quant_math import (
    compute_black_scholes_greeks,
    compute_deflated_sharpe_ratio,
    solve_implied_volatility,
)
from app.risk import FernetCredentialVault, RiskManager


def _isolate_db(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, name: str) -> Any:
    db_engine = create_paper_engine(f"sqlite+aiosqlite:///{(tmp_path / name).as_posix()}")
    session_factory = create_paper_session_factory(db_engine)
    vault = FernetCredentialVault(
        session_factory=session_factory,
        master_key=Fernet.generate_key().decode("utf-8"),
    )
    monkeypatch.setattr(main_mod, "paper_db_engine", db_engine)
    monkeypatch.setattr(main_mod, "paper_session_factory", session_factory)
    monkeypatch.setattr(main_mod, "credential_vault", vault)
    monkeypatch.setattr(main_mod, "risk_manager", RiskManager(session_factory=session_factory))
    monkeypatch.setattr(main_mod, "_paper_db_initialized", False)
    return db_engine


def _mock_market_candles(monkeypatch: pytest.MonkeyPatch, count: int = 80) -> None:
    bars = [
        OHLCVBar(
            timestamp=1_700_000_000 + i * 3600,
            open=100.0 + i * 0.25,
            high=101.0 + i * 0.25,
            low=99.5 + i * 0.25,
            close=100.5 + i * 0.25 + (1.2 if i % 5 == 0 else -0.3),
            volume=500.0,
        )
        for i in range(count)
    ]

    async def fake_get_candles(
        symbol: str,
        *,
        timeframe: str = "1h",
        provider_name: str = "auto",
        limit: int = 250,
    ) -> tuple[str, list[OHLCVBar], ProviderStatus, bool]:
        status = ProviderStatus(provider="binance", label="Binance Public", configured=True)
        return "binance", bars[:limit], status, False

    monkeypatch.setattr(main_mod.market_registry, "get_candles", fake_get_candles)


def test_oauth_providers_dev_login_cookie_and_social_callback(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    db_engine = _isolate_db(tmp_path, monkeypatch, "oauth_test.db")
    monkeypatch.setattr(settings, "auth_dev_mock", True)
    monkeypatch.setattr(settings, "google_client_id", "")
    monkeypatch.setattr(settings, "google_client_secret", "")
    monkeypatch.setattr(settings, "github_client_id", "")
    monkeypatch.setattr(settings, "github_client_secret", "")
    monkeypatch.setattr(settings, "quantloom_api_token", "")

    with TestClient(main_mod.app) as client:
        # 1. Providers status
        prov_resp = client.get("/api/v1/auth/providers")
        assert prov_resp.status_code == 200
        assert prov_resp.json()["dev_mock"] is True
        assert prov_resp.json()["google"] is False

        # 2. Dev-mock login sets HttpOnly cookie & resolves /api/v1/auth/me
        dev_resp = client.post("/api/v1/auth/dev-login", json={"issue_cli_token": True})
        assert dev_resp.status_code == 200
        body = dev_resp.json()
        assert body["user"]["email"] == "local@quantloom.dev"
        assert body["cli_token"].startswith("ql_")
        assert "quantloom_session" in client.cookies

        me_resp = client.get("/api/v1/auth/me")
        assert me_resp.status_code == 200
        assert me_resp.json()["user"]["full_name"] == "Om Bhalodiya"

        cli_headers = {"Authorization": f"Bearer {body['cli_token']}"}
        cli_me = client.get("/api/v1/auth/me", headers=cli_headers)
        assert cli_me.status_code == 200

        # 3. Logout clears & revokes session
        out_resp = client.post("/api/v1/auth/logout")
        assert out_resp.status_code == 200
        assert out_resp.json()["logged_out"] is True

        # 4. Simulated GitHub OAuth2 callback through Authlib registry
        monkeypatch.setattr(settings, "github_client_id", "gh-id-test")
        monkeypatch.setattr(settings, "github_client_secret", "gh-secret-test")

        class FakeOAuthClient:
            async def authorize_access_token(self, _req: Any) -> dict[str, Any]:
                return {"access_token": "gho_fake_token_123"}

            async def get(self, endpoint: str, token: dict[str, Any]) -> httpx.Response:
                req = httpx.Request("GET", f"https://api.github.com/{endpoint}")
                if endpoint == "user":
                    return httpx.Response(
                        200,
                        request=req,
                        json={"id": 42, "login": "ombhalodiya21", "name": "Om Bhalodiya"},
                    )
                return httpx.Response(
                    200,
                    request=req,
                    json=[{"email": "om.social@quantloom.dev", "primary": True, "verified": True}],
                )

        class FakeOAuthRegistry:
            def create_client(self, name: str) -> FakeOAuthClient | None:
                return FakeOAuthClient() if name == "github" else None

        monkeypatch.setattr(oauth_mod, "get_oauth_registry", lambda: FakeOAuthRegistry())
        cb_resp = client.get("/api/v1/auth/callback/github?format=json")
        assert cb_resp.status_code == 200
        cb_json = cb_resp.json()
        assert cb_json["user"]["email"] == "om.social@quantloom.dev"
        assert cb_json["cli_token"].startswith("ql_")

    oauth_mod.build_oauth_registry.cache_clear()
    asyncio.run(db_engine.dispose())


def test_deflated_sharpe_ratio_properties_and_endpoint(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    rng = np.random.default_rng(2026)
    base_rets = rng.normal(loc=0.0025, scale=0.012, size=180)

    # 1. N=1 matches standard Probabilistic Sharpe Ratio (SR_0 == 0)
    dsr_1 = compute_deflated_sharpe_ratio(base_rets, n_trials=1, periods_per_year=252.0)
    assert dsr_1.expected_max_sharpe_sr0 == 0.0
    skew = float(stats.skew(base_rets, bias=False))
    kurt = float(stats.kurtosis(base_rets, fisher=False, bias=False))
    sr = float(np.mean(base_rets) / np.std(base_rets, ddof=1))
    z_psr = (sr * math.sqrt(len(base_rets) - 1)) / math.sqrt(
        1.0 - skew * sr + ((kurt - 1.0) / 4.0) * sr**2
    )
    assert math.isclose(dsr_1.deflated_sharpe_ratio, float(stats.norm.cdf(z_psr)), abs_tol=1e-5)

    # 2. Increasing n_trials strictly reduces DSR probability
    dsr_10 = compute_deflated_sharpe_ratio(base_rets, n_trials=10, trial_sharpe_variance=0.01)
    dsr_100 = compute_deflated_sharpe_ratio(base_rets, n_trials=100, trial_sharpe_variance=0.01)
    assert (
        dsr_1.deflated_sharpe_ratio > dsr_10.deflated_sharpe_ratio > dsr_100.deflated_sharpe_ratio
    )

    # 3. Negative skew / fat tails penalize DSR vs normal series of same mean/std
    normal_rets = np.array([0.005, 0.015] * 40, dtype=float)
    skewed_rets = np.array(([0.012] * 9 + [-0.036]) * 8, dtype=float)
    # Center skewed_rets mean/std roughly close to test penalty of skew/kurtosis
    skewed_norm = (
        (skewed_rets - np.mean(skewed_rets)) / np.std(skewed_rets, ddof=1)
    ) * np.std(normal_rets, ddof=1) + np.mean(normal_rets)
    res_norm = compute_deflated_sharpe_ratio(normal_rets, n_trials=1)
    res_skew = compute_deflated_sharpe_ratio(skewed_norm, n_trials=1)
    assert res_skew.skewness < 0.0
    assert res_skew.deflated_sharpe_ratio < res_norm.deflated_sharpe_ratio

    # 4. API endpoint & backtest tear-sheet integration
    db_engine = _isolate_db(tmp_path, monkeypatch, "dsr_api.db")
    _mock_market_candles(monkeypatch, count=80)
    monkeypatch.setattr(settings, "quantloom_api_token", "")
    with TestClient(main_mod.app) as client:
        api_res = client.post(
            "/api/v1/quant/dsr",
            json={"returns": base_rets.tolist(), "n_trials": 15, "periods_per_year": 252},
        )
        assert api_res.status_code == 200
        assert api_res.json()["n_trials"] == 15

        strategy_code = (
            "from app.backtest.strategy import BarEvent, Strategy, StrategyContext\n\n"
            "class Momentum(Strategy):\n"
            "    def on_bar(self, context: StrategyContext, bar: BarEvent) -> None:\n"
            "        if len(context.history) == 5:\n"
            "            self.buy(context.symbol, 1.0)\n"
            "        elif len(context.history) == 40 and context.position() > 0:\n"
            "            self.sell(context.symbol, context.position())\n"
        )
        bt_res = client.post(
            "/api/v1/backtest/run",
            json={
                "symbol": "BTCUSDT",
                "timeframe": "1h",
                "limit": 100,
                "trials": 8,
                "code": strategy_code,
            },
        )
        assert bt_res.status_code == 200
        bt_json = bt_res.json()
        assert bt_json["dsr"]["n_trials"] == 8
        assert bt_json["metrics"]["n_trials"] == 8
        assert bt_json["metrics"]["deflated_sharpe_ratio"] is not None

    asyncio.run(db_engine.dispose())


def test_black_scholes_parity_greeks_and_implied_volatility() -> None:
    S, K, r, q, sigma, days = 105.0, 100.0, 0.05, 0.02, 0.28, 45.0
    T = days / 365.0
    call = compute_black_scholes_greeks(
        spot=S,
        strike=K,
        rate=r,
        dividend_yield=q,
        volatility=sigma,
        days_to_expiry=days,
        option_type="call",
    )
    put = compute_black_scholes_greeks(
        spot=S,
        strike=K,
        rate=r,
        dividend_yield=q,
        volatility=sigma,
        days_to_expiry=days,
        option_type="put",
    )

    # Put-Call Parity: C - P = S * e^{-qT} - K * e^{-rT}
    parity_lhs = call.price - put.price
    parity_rhs = S * math.exp(-q * T) - K * math.exp(-r * T)
    assert math.isclose(parity_lhs, parity_rhs, abs_tol=1e-4)

    # Greeks signs & bounds
    assert 0.0 <= call.delta <= 1.0
    assert -1.0 <= put.delta <= 0.0
    assert call.gamma > 0.0 and math.isclose(call.gamma, put.gamma, abs_tol=1e-6)
    assert call.vega > 0.0 and math.isclose(call.vega, put.vega, abs_tol=1e-6)
    assert call.theta < 0.0

    # Round-trip Brentq Implied Volatility recovery within 1e-5
    iv_call = solve_implied_volatility(
        market_price=call.price,
        spot=S,
        strike=K,
        rate=r,
        dividend_yield=q,
        days_to_expiry=days,
        option_type="call",
    )
    assert iv_call.converged is True
    assert math.isclose(iv_call.implied_volatility, sigma, abs_tol=1e-5)

    # T -> 0 edge handling
    exp_call = compute_black_scholes_greeks(
        spot=110.0, strike=100.0, rate=0.05, volatility=0.25, days_to_expiry=0.0, option_type="call"
    )
    assert math.isclose(exp_call.price, 10.0, abs_tol=1e-5)
    assert exp_call.gamma == 0.0

    with TestClient(main_mod.app) as client:
        g_resp = client.post(
            "/api/v1/quant/options/greeks",
            json={
                "option_type": "call",
                "spot": S,
                "strike": K,
                "rate": r,
                "volatility": sigma,
                "days_to_expiry": days,
            },
        )
        assert g_resp.status_code == 200
        m_px = g_resp.json()["price"]
        iv_resp = client.post(
            "/api/v1/quant/options/iv",
            json={
                "option_type": "call",
                "market_price": m_px,
                "spot": S,
                "strike": K,
                "rate": r,
                "days_to_expiry": days,
            },
        )
        assert iv_resp.status_code == 200
        assert math.isclose(iv_resp.json()["implied_volatility"], sigma, abs_tol=1e-5)


def test_notifications_dev_mock_fallback_and_secret_scrubber(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    db_engine = _isolate_db(tmp_path, monkeypatch, "notif_test.db")
    monkeypatch.setattr(settings, "telegram_bot_token", "123456:SECRET_TG_BOT_TOKEN")
    monkeypatch.setattr(settings, "telegram_chat_id", "")
    monkeypatch.setattr(settings, "smtp_host", "")
    monkeypatch.setattr(settings, "google_client_secret", "GOCSPX-supersecretgoogle")
    monkeypatch.setattr(settings, "session_secret_key", "super-session-secret-xyz")
    asyncio.run(clear_dev_inbox_messages())

    # Scrubbing check
    raw_log = (
        "Authorization: Bearer ql_abc1234567890 "
        "token=123456:SECRET_TG_BOT_TOKEN "
        "client_secret=GOCSPX-supersecretgoogle "
        "session_secret_key=super-session-secret-xyz"
    )
    clean = scrub_secrets(raw_log)
    assert "ql_abc1234567890" not in clean
    assert "SECRET_TG_BOT_TOKEN" not in clean
    assert "GOCSPX-supersecretgoogle" not in clean
    assert "super-session-secret-xyz" not in clean

    f = SecretScrubberFilter()
    rec = logging.LogRecord("test", logging.INFO, __file__, 1, raw_log, (), None)
    assert f.filter(rec) is True
    assert "GOCSPX-supersecretgoogle" not in rec.getMessage()

    monkeypatch.setattr(settings, "telegram_bot_token", "")
    with TestClient(main_mod.app) as client:
        t_resp = client.post(
            "/api/v1/notifications/test",
            json={"channel": "all", "event_type": "ORDER_FILL", "message": "Filled 0.5 BTCUSDT"},
        )
        assert t_resp.status_code == 200
        assert t_resp.json()["sent"] is True
        modes = {d["mode"] for d in t_resp.json()["deliveries"]}
        assert modes == {"dev_mock"}

        inbox_resp = client.get("/api/v1/notifications/inbox")
        assert inbox_resp.status_code == 200
        assert inbox_resp.json()["count"] >= 2

    asyncio.run(db_engine.dispose())


def test_quantloom_cli_commands_end_to_end(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    db_engine = _isolate_db(tmp_path, monkeypatch, "cli_test.db")
    _mock_market_candles(monkeypatch, count=80)
    monkeypatch.setattr(settings, "auth_dev_mock", True)
    monkeypatch.setattr(settings, "quantloom_api_token", "")
    monkeypatch.setenv("QUANTLOOM_CLI_CONFIG", str(tmp_path / "cli_config.json"))
    runner = CliRunner()

    with TestClient(main_mod.app) as api_client:
        # Route CLI httpx.Client requests cleanly into FastAPI TestClient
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

        proj_dir = tmp_path / "demo_strat"
        res_init = runner.invoke(cli_app, ["init", str(proj_dir), "--symbol", "BTCUSDT"])
        assert res_init.exit_code == 0
        assert (proj_dir / "strategy.py").exists()

        res_login = runner.invoke(cli_app, ["login", "--url", "http://127.0.0.1:8000"])
        assert res_login.exit_code == 0
        assert "Authenticated" in res_login.stdout

        res_push = runner.invoke(cli_app, ["push", str(proj_dir)])
        assert res_push.exit_code == 0
        assert "Pushed successfully" in res_push.stdout

        res_pull = runner.invoke(cli_app, ["pull", "--dir", str(tmp_path / "pulled_strat")])
        assert res_pull.exit_code == 0
        assert (tmp_path / "pulled_strat" / "strategy.py").exists()

        res_bt = runner.invoke(
            cli_app,
            ["backtest", str(proj_dir / "strategy.py"), "--symbol", "BTCUSDT", "--trials", "4"],
        )
        assert res_bt.exit_code == 0, res_bt.stdout
        assert "Deflated Sharpe Ratio (DSR)" in res_bt.stdout

        res_greeks = runner.invoke(
            cli_app,
            [
                "greeks",
                "--spot",
                "100",
                "--strike",
                "105",
                "--rate",
                "0.05",
                "--vol",
                "0.25",
                "--days",
                "30",
                "--type",
                "call",
            ],
        )
        assert res_greeks.exit_code == 0
        assert "Delta" in res_greeks.stdout

        res_status = runner.invoke(cli_app, ["status"])
        assert res_status.exit_code == 0
        assert "Engine Health" in res_status.stdout

        res_kill_abort = runner.invoke(cli_app, ["kill"])
        assert res_kill_abort.exit_code != 0

        res_kill_ok = runner.invoke(cli_app, ["kill", "--confirm"])
        assert res_kill_ok.exit_code == 0
        assert "EMERGENCY KILL SWITCH ENGAGED" in res_kill_ok.stdout

    # Silence unused import warning cleanly while keeping async mock test helpers intact
    assert AsyncMock is not None
    asyncio.run(db_engine.dispose())
