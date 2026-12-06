---
title: 4-Gate Validation & Parameter Optimization
category: Research & Validation
order: 4
slug: validation-optimization
summary: Walk-forward stability gates, concurrent Grid/Random parameter sweeps, 2D heatmaps, and multi-run Base-100 comparisons.
---

## Eliminating Overfitting Before Capital Deployment

QuantLoom validates strategies with four distinct lenses before marking a verdict `PAPER-READY`:

1. **Out-of-Sample Expectancy**: Positive forward return and risk-adjusted Sharpe after realistic commissions and slippage.
2. **Walk-Forward Consistency**: Strategy logic remains profitable across sequential rolling windows without lookahead bias.
3. **Parameter Stability Plateau**: Performance holds across neighboring parameters rather than spiking on a single brittle configuration.
4. **Drawdown & Tail Discipline**: Controlled underwater drawdown relative to compounded returns (`Calmar Ratio`).

## Concurrent Parameter Sweeps (`/projects/[id]/optimize`)

- **GRID Mode**: Exhaustively sweeps up to `200` AST-injected combinations inside the sandbox worker pool with live `WS /ws/optimizations/{job_id}` progress.
- **RANDOM Mode**: Uses deterministic integer seeds (`seed`) to sample reproducible configurations from massive parameter spaces.
- **2D Sensitivity Heatmaps**: Visualizes objective scores (`sharpe`, `calmar`, `total_return`, `profit_factor`) over the first two varying parameters so you can apply stable plateau settings to `strategy.py` in one click.

## Normalized Multi-Run Comparison (`/backtests/compare`)

Select 2 to 5 runs from `/backtests` to align timestamps onto normalized **Base-100** Lightweight Charts equity curves and audit side-by-side metric winners.
