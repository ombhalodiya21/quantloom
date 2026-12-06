---
title: Quickstart & Architecture
category: Foundations
order: 1
slug: quickstart
summary: Platform topology, AST/container sandboxes, Decimal ledger architecture, and local development workflow.
---

## Architecture Overview

QuantLoom separates quantitative research, deterministic event-driven simulation, and live capital execution across strict security and precision boundaries:

- **Frontend (`frontend/`)**: Next.js 15 App Router workspace with semantic Dual-Theme (`Obsidian Dark` & `Brushed-Aluminum Light`) CSS variables, Monaco Strategy IDE, Research Notebooks (`.ipynb`), and Lightweight Charts tear sheets.
- **Core Engine (`backend/app/`)**: FastAPI + async SQLAlchemy supporting SQLite for local research and PostgreSQL in production.
- **Sandboxed Execution**: Strategy backtests (`app/backtest/worker.py`) and research notebooks (`app/research/sandbox_worker.py`) validate Python ASTs before running inside isolated subprocesses or Docker `--network none --read-only` containers.

## Running QuantLoom Locally

```powershell
# 1. Start FastAPI backend
cd backend
.\.venv\Scripts\python.exe -m uvicorn app.main:app --reload --port 8000

# 2. Start Next.js 15 frontend
cd frontend
npm run dev
```

## Workspace Flow

1. Capture hypotheses on the **Parallel Research Pipeline** (`/pipeline`).
2. Explore factor correlations in **Sandboxed Notebooks** (`/research/[projectId]`) using `ql_data.ohlcv()`.
3. Implement clean-room strategies in the **Monaco IDE** (`/lab/[projectId]`).
4. Stress-test parameters (`/projects/[id]/optimize`), compare equity curves (`/backtests/compare`), and promote only `PAPER-READY` systems to **Paper** or **Live** trading.
