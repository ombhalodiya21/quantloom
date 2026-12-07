---
title: quantloom-cli & Genetic DSR Optimizer
category: Research & Optimization
order: 9
summary: Sync local IDE workspaces using quantloom-cli and validate multi-trial sweeps with Bailey & López de Prado Deflated Sharpe Ratio.
---

# quantloom-cli & Genetic DSR Optimizer

Work seamlessly between your local editor (`VS Code`, `Cursor`, or `Neovim`) and the QuantLoom Web IDE using `quantloom-cli`, and guard strategy sweeps against overfitting using the Genetic Optimizer and Deflated Sharpe Ratio (DSR).

## Installing & Authenticating `quantloom-cli`

Install the local CLI package from `cli/` in editable mode and generate a short-lived API token under **Settings → API Tokens**:

```bash
pip install -e ./cli
ql login --url http://127.0.0.1:8000 --token ql_live_...
```

## Core Sync & Backtest Workflow

Pull a workspace locally, run headless cloud/local backtests, and push clean revisions with automatic file history:

```bash
ql pull <project_id>
ql backtest strategy.py --symbol BTCUSDT --timeframe 1h
ql push strategy.py --note "Tuned ATR breakout filter"
ql watch strategy.py
```

## Combating Multiple-Testing Bias with DSR & PBO

Running dozens of parameter combinations inflates raw Sharpe ratios purely by chance. QuantLoom's Genetic Optimizer computes:

- **Deflated Sharpe Ratio (DSR)**: Adjusts observed Sharpe by skewness, kurtosis, sample length, and the effective number of independent trials evaluated (`scipy.stats.norm`).
- **Probability of Backtest Overfitting (PBO)**: Measures the likelihood that the highest in-sample parameter set underperforms the median out-of-sample combinatorially.

Require `DSR >= 0.85`, `PBO < 0.25`, and at least `30` out-of-sample trades before publishing to the **Strategy Explorer Leaderboard**.
