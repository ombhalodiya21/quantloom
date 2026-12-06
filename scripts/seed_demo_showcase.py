#!/usr/bin/env python3
"""Idempotent dev-only showcase seeder creating realistic demo data on an isolated SQLite DB."""

from __future__ import annotations

import argparse
import asyncio
import json
import sys
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parents[1]
BACKEND_DIR = ROOT_DIR / "backend"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.accounts.models import Subscription, User
from app.backtest.engine import run_event_driven_backtest
from app.backtest.strategy import BarEvent, Strategy, StrategyContext
from app.education.samples import SAMPLE_ALGORITHMS
from app.market_data.hub import generate_fallback_candles
from app.paper.models import (
    PaperFill,
    PaperOrder,
    PaperPortfolio,
    PaperPosition,
    PaperStrategyRun,
    create_paper_engine,
    create_paper_session_factory,
    init_paper_db,
)
from app.projects.models import (
    BacktestRun,
    OnboardingProgress,
    OptimizationJob,
    OptimizationTrial,
    Project,
    ProjectFile,
    ResearchIdea,
    ResearchNotebook,
)
from app.quant.optimizer import (
    ParamRangeSpec,
    build_trial_param_sets,
    compute_objective_score,
)
from app.quant.reports import compute_statutory_tax_breakdown
from app.research.notebooks import DEFAULT_NOTEBOOK_CELLS
from argon2 import PasswordHasher
from sqlalchemy import select

DEMO_EMAIL = "demo@quantloom.dev"
DEMO_PASSWORD = "QuantLoomDemo!2026"


class _ShowcaseEmaStrategy(Strategy):
    def __init__(self, fast: int = 9, slow: int = 21) -> None:
        self.fast_period = fast
        self.slow_period = slow
        self.fast_ema: float | None = None
        self.slow_ema: float | None = None

    def initialize(self, context: StrategyContext) -> None:
        context.log(f"Showcase EMA({self.fast_period}/{self.slow_period}) initialized")

    def _ema(self, prev: float | None, px: float, p: int) -> float:
        alpha = 2.0 / (p + 1)
        return px if prev is None else (px - prev) * alpha + prev

    def on_bar(self, context: StrategyContext, bar: BarEvent) -> None:
        self.fast_ema = self._ema(self.fast_ema, bar.close, self.fast_period)
        self.slow_ema = self._ema(self.slow_ema, bar.close, self.slow_period)
        if len(context.history) < self.slow_period:
            return
        held = context.positions.get(context.symbol, 0.0)
        if self.fast_ema > self.slow_ema and held <= 0.0:
            qty = round((context.cash * 0.85) / max(bar.close, 1e-6), 4)
            if qty > 0:
                self.buy(context.symbol, qty, order_type="MARKET")
        elif self.fast_ema < self.slow_ema and held > 0.0:
            self.sell(context.symbol, held, order_type="MARKET")


async def seed_demo(db_path: Path, manifest_path: Path | None = None) -> dict[str, object]:
    db_url = f"sqlite+aiosqlite:///{db_path.resolve().as_posix()}"
    engine = create_paper_engine(db_url)
    await init_paper_db(engine)
    session_factory = create_paper_session_factory(engine)
    hasher = PasswordHasher()

    async with session_factory() as session:
        user = await session.scalar(select(User).where(User.email == DEMO_EMAIL))
        if user is None:
            user = User(
                id="demo-user-01",
                email=DEMO_EMAIL,
                password_hash=hasher.hash(DEMO_PASSWORD),
                full_name="Om Bhalodia (Demo Desk)",
                email_verified=True,
                timezone="Asia/Kolkata",
                theme_pref="dark",
            )
            session.add(user)
            session.add(
                Subscription(
                    id="demo-sub-01",
                    user_id=user.id,
                    plan="pro",
                    status="active",
                )
            )
            session.add(
                OnboardingProgress(
                    user_id=user.id,
                    steps={
                        "create_project": True,
                        "run_backtest": True,
                        "validate_4_gate": True,
                        "deploy_paper_live": True,
                    },
                )
            )

        projects_spec = [
            (
                "demo-proj-crypto",
                "Binance BTC/ETH Momentum",
                "Zero-lookahead EMA 9/21 trend follower calibrated on BTCUSDT 1h spot.",
                "CRYPTO",
                SAMPLE_ALGORITHMS[0]["code"],
                "BTCUSDT",
                "binance_spot",
                None,
                1.84,
                7.2,
            ),
            (
                "demo-proj-india",
                "Kotak Neo Nifty ORB MIS",
                "SEBI April-2026 compliant Nifty intraday breakout with freeze-qty slicing.",
                "INDIA_NSE_NFO",
                SAMPLE_ALGORITHMS[7]["code"],
                "^NSEI",
                "kotak_neo_equity",
                "NSE_EQ_MIS",
                1.56,
                5.8,
            ),
            (
                "demo-proj-us",
                "US Equities Dual Momentum",
                "Dual-window regime momentum strategy on SPY daily equities.",
                "US_EQUITIES",
                SAMPLE_ALGORITHMS[14]["code"],
                "SPY",
                "custom",
                None,
                1.42,
                6.4,
            ),
        ]

        backtest_ids = []
        notebook_ids = []
        now = datetime.now(UTC)

        for idx, (pid, name, desc, preset, code, sym, comm_model, seg, sharpe, mdd) in enumerate(
            projects_spec
        ):
            proj = await session.get(Project, pid)
            if proj is None:
                proj = Project(
                    id=pid,
                    org_id=None,
                    owner_id=user.id,
                    name=name,
                    description=desc,
                    market_preset=preset,
                    language="python",
                    last_sharpe=sharpe,
                    last_max_drawdown=mdd,
                )
                session.add(proj)
                session.add(
                    ProjectFile(
                        id=f"{pid}-file-strat",
                        project_id=pid,
                        path="strategy.py",
                        content=code,
                    )
                )

            nb_id = f"demo-nb-{idx + 1}"
            notebook_ids.append(nb_id)
            if await session.get(ResearchNotebook, nb_id) is None:
                session.add(
                    ResearchNotebook(
                        id=nb_id,
                        project_id=pid,
                        title=f"{name} — Research",
                        cells_json=DEFAULT_NOTEBOOK_CELLS,
                    )
                )

            run_id = f"demo-run-{idx + 1}"
            backtest_ids.append(run_id)
            if await session.get(BacktestRun, run_id) is None:
                bars = generate_fallback_candles(sym, timeframe="1h", limit=120)
                bt = run_event_driven_backtest(
                    strategy=_ShowcaseEmaStrategy(fast=7 + idx * 2, slow=19 + idx * 2),
                    bars=bars,
                    symbol=sym,
                    timeframe="1h",
                    initial_capital=100000.0,
                    slippage_bps=5.0,
                    commission_model=comm_model,
                    commission_pct=0.1,
                    india_segment=seg,
                )
                dumped = bt.model_dump()
                taxes = compute_statutory_tax_breakdown(
                    fills=list(dumped.get("fills") or []),
                    commission_model=comm_model,
                    india_segment=seg,
                    slippage_bps=5,
                )
                session.add(
                    BacktestRun(
                        id=run_id,
                        user_id=user.id,
                        project_id=pid,
                        symbol=sym,
                        timeframe="1h",
                        commission_model=comm_model,
                        india_segment=seg,
                        status="COMPLETED",
                        sharpe=bt.metrics.sharpe_ratio,
                        max_drawdown=bt.metrics.max_drawdown_pct,
                        params_json={"fast_period": 7 + idx * 2, "slow_period": 19 + idx * 2},
                        metrics_json=dumped["metrics"],
                        equity_curve_json=dumped["equity_curve"],
                        drawdown_series_json=dumped["drawdown_series"],
                        trades_json=dumped["trades"],
                        tax_breakdown_json=taxes,
                        logs_json=dumped["logs"],
                        created_at=now - timedelta(hours=idx * 3),
                    )
                )

        # Completed 2D OptimizationJob on demo-proj-crypto
        opt_id = "demo-opt-btc"
        if await session.get(OptimizationJob, opt_id) is None:
            specs = [
                ParamRangeSpec(name="fast_period", min_val=Decimal(5), max_val=Decimal(11), step=Decimal(2)),
                ParamRangeSpec(name="slow_period", min_val=Decimal(18), max_val=Decimal(26), step=Decimal(4)),
            ]
            trial_sets, _ = build_trial_param_sets(param_space=specs, mode="GRID", max_trials=12)
            bars = generate_fallback_candles("BTCUSDT", timeframe="1h", limit=120)
            best_id = None
            best_score = -999999.0
            opt_job = OptimizationJob(
                id=opt_id,
                project_id="demo-proj-crypto",
                user_id=user.id,
                symbol="BTCUSDT",
                timeframe="1h",
                mode="GRID",
                objective="sharpe",
                param_space_json=[s.model_dump(mode="json") for s in specs],
                config_json={"initial_capital": "100000", "slippage_bps": "5"},
                code=SAMPLE_ALGORITHMS[0]["code"],
                total_runs=len(trial_sets),
                completed_runs=len(trial_sets),
                failed_runs=0,
                status="COMPLETED",
            )
            session.add(opt_job)
            for t_idx, pset in enumerate(trial_sets):
                bt = run_event_driven_backtest(
                    strategy=_ShowcaseEmaStrategy(fast=int(pset["fast_period"]), slow=int(pset["slow_period"])),
                    bars=bars,
                    symbol="BTCUSDT",
                    timeframe="1h",
                    initial_capital=100000.0,
                )
                m_dict = bt.metrics.model_dump()
                score = float(compute_objective_score(m_dict, "sharpe"))
                tid = f"demo-trial-{t_idx + 1}"
                if score > best_score:
                    best_score = score
                    best_id = tid
                session.add(
                    OptimizationTrial(
                        id=tid,
                        job_id=opt_id,
                        trial_idx=t_idx,
                        params_json=pset,
                        metrics_json=m_dict,
                        objective_score=score,
                        logs_json=bt.logs,
                        status="SUCCEEDED",
                    )
                )
            opt_job.best_run_id = best_id

        # Parallel Research Pipeline Kanban Cards across stages
        pipeline_ideas = [
            ("idea-1", "SOL Funding Rate Basis Fade", "Short perp basis extremes > +0.08% 8h.", "CRYPTO", "IDEATION", "HIGH", None, None, None),
            ("idea-2", "BTC/ETH Cointegration Spread", "Dynamic OLS hedge ratio 48h z-score.", "CRYPTO", "RESEARCH", "CRITICAL", "demo-proj-crypto", "demo-nb-1", None),
            ("idea-3", "Nifty 15m ORB + VWAP Trend", "SEBI MPP protected breakout above VWAP.", "INDIA_NSE_NFO", "BACKTESTING", "HIGH", "demo-proj-india", "demo-nb-2", "PAPER-READY"),
            ("idea-4", "SPY Dual-Window Volatility Parity", "Target 15% annualized vol allocation.", "US_EQUITIES", "VALIDATION", "MEDIUM", "demo-proj-us", "demo-nb-3", "PAPER-READY"),
            ("idea-5", "BTCUSDT EMA 9/21 Live Shadow", "Paper-live tick matching with 5 bps slip.", "CRYPTO", "PAPER", "HIGH", "demo-proj-crypto", "demo-nb-1", "PAPER-READY"),
            ("idea-6", "BankNifty Overnight Gamma Filter", "Halted when India VIX spikes > 24.", "INDIA_NSE_NFO", "ARCHIVED", "LOW", None, None, "REJECTED"),
        ]
        for iid, title, hyp, asset, stage, prio, pid, nbid, verdict in pipeline_ideas:
            if await session.get(ResearchIdea, iid) is None:
                session.add(
                    ResearchIdea(
                        id=iid,
                        owner_id=user.id,
                        project_id=pid,
                        title=title,
                        hypothesis=hyp,
                        asset_class=asset,
                        stage=stage,
                        priority=prio,
                        linked_notebook_id=nbid,
                        latest_backtest_id=backtest_ids[0] if pid else None,
                        scorecard_verdict=verdict,
                        notes="Seeded showcase hypothesis",
                    )
                )

        # Paper Portfolio, Position, Order, Fill & Live Suite Deployment
        if await session.get(PaperPortfolio, "default") is None:
            session.add(
                PaperPortfolio(
                    id="default",
                    name="QuantLoom Prop-Desk Demo",
                    broker_mode="quantloom_local",
                    currency="USD",
                    initial_cash=100000.0,
                    cash_balance=86420.5,
                    realized_pnl=4820.5,
                    slippage_bps=5.0,
                )
            )
            session.add(
                PaperPosition(
                    portfolio_id="default",
                    symbol="BTCUSDT",
                    side="LONG",
                    qty=0.25,
                    avg_entry_price=92400.0,
                    realized_pnl=1820.0,
                )
            )
            session.add(
                PaperOrder(
                    id="demo-ord-1",
                    portfolio_id="default",
                    broker_mode="quantloom_local",
                    symbol="BTCUSDT",
                    side="BUY",
                    order_type="BRACKET",
                    qty=0.1,
                    filled_qty=0.0,
                    limit_price=94500.0,
                    take_profit_price=99500.0,
                    stop_loss_price=91800.0,
                    bracket_group_id="brk-demo-01",
                    status="OPEN",
                )
            )
            session.add(
                PaperFill(
                    id="demo-fill-1",
                    order_id="demo-ord-0",
                    portfolio_id="default",
                    symbol="BTCUSDT",
                    side="BUY",
                    order_type="MARKET",
                    qty=0.25,
                    fill_price=92400.0,
                    commission=23.1,
                    slippage_cost=11.55,
                    realized_pnl=1820.0,
                    broker_mode="quantloom_local",
                )
            )

        dep_id = "demo-paper-run-btc"
        if await session.get(PaperStrategyRun, dep_id) is None:
            session.add(
                PaperStrategyRun(
                    id=dep_id,
                    portfolio_id="default",
                    symbol="BTCUSDT",
                    timeframe="1h",
                    broker_mode="quantloom_local",
                    code=SAMPLE_ALGORITHMS[0]["code"],
                    status="RUNNING",
                )
            )

        await session.commit()

    await engine.dispose()
    manifest = {
        "email": DEMO_EMAIL,
        "password": DEMO_PASSWORD,
        "project_ids": ["demo-proj-crypto", "demo-proj-india", "demo-proj-us"],
        "backtest_ids": backtest_ids,
        "optimization_id": opt_id,
        "deployment_id": dep_id,
    }
    if manifest_path is not None:
        manifest_path.write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    return manifest


def main() -> None:
    parser = argparse.ArgumentParser(description="Seed QuantLoom showcase demo workspace.")
    parser.add_argument(
        "--demo-db",
        default=str(BACKEND_DIR / "demo_showcase.db"),
        help="Path to isolated SQLite database file.",
    )
    parser.add_argument(
        "--manifest-out",
        default="",
        help="Optional JSON manifest file path for Playwright capture script.",
    )
    args = parser.parse_args()
    manifest_p = Path(args.manifest_out) if args.manifest_out else None
    manifest = asyncio.run(seed_demo(Path(args.demo_db), manifest_p))
    print(json.dumps(manifest))


if __name__ == "__main__":
    main()
