# Contributing to QuantLoom

**QuantLoom** is solely authored and copyrighted by **Om Bhalodiya** (`Copyright (c) 2026 Om Bhalodiya`) under the [MIT License](LICENSE). Community bug reports, documentation fixes, strategy templates, and broker adapter pull requests are welcome.

## Branch Naming Convention

Create feature or fix branches from `main` (or the active release branch):

- `feat/<short-scope>` — new engine features, UI capabilities, or broker adapters
- `fix/<short-scope>` — reproducible bug fixes or stability patches
- `security/<short-scope>` — sandbox hardening, secret redaction, or risk control improvements
- `docs/<short-scope>` — documentation updates and guides
- `release/vX.Y.Z` — release verification and stabilization branches

Keep commits clean, scoped, and free of any `.env`, `*.db`, API credentials, or AI attribution trailers.

## Mandatory Local Checks Before Opening a PR

All pull requests must pass both backend and frontend CI gates:

### Backend (`backend/`)
```bash
ruff check .
mypy app --ignore-missing-imports --strict-optional
pytest -v
python scripts/preflight_check.py --dry-run
```

### Frontend (`frontend/`)
```bash
npx knip --no-exit-code
npm run type-check
npm run lint
npm run build
```

### Containers & Docs (Repo Root)
```bash
docker compose config -q
docker compose -f docker-compose.prod.yml config -q
```

### Core Engineering Rules
- **Exact Financial Math:** Keep ledger, commission, slippage, tax, and PnL accounting in `Decimal` — never introduce binary float drift in fill or balance calculations.
- **Zero Look-Ahead:** Historical backtesting and AI validation pipelines must strictly execute `t` signals on `t+1` fills without peeking ahead.
- **No Fabricated Metrics:** Validation scorecards (`PAPER-READY` vs `REJECTED`) must report true Walk-Forward Optimization, stress-test, and Monte Carlo figures.

## Broker Plugin PR Checklist

All new live brokers must implement `BaseBroker` (`backend/app/brokers/base.py`) and register in `broker_plugin_registry` (`backend/app/brokers/__init__.py`). Before submitting a broker PR, verify:

- [ ] **Interface Parity:** Implements `connect`, `disconnect`, `get_balances`, `get_positions`, `place_order`, `modify_order`, `cancel_order`, `get_order_book`, and `health_check`.
- [ ] **Mandatory `RiskManager` Routing:** Live order routes never bypass `RiskManager` pre-trade limits (max qty, max notional, daily loss circuit breaker, rate cap, duplicate debounce).
- [ ] **Emergency Kill Switch Integration:** Connected broker cleans up open orders reliably when Kill Switch is triggered.
- [ ] **Regulatory & Rate Controls:** Documents static IPv4 requirements (`requires_static_ip`), API weight/rate limits, and statutory fee/tax behavior cleanly.
- [ ] **Secret Hygiene:** Reads credentials strictly from the encrypted Fernet vault / settings, never logs secrets, and preserves `SecretScrubberFilter` redaction.
- [ ] **Isolated Tests:** Adds `pytest` coverage using mocked HTTP/WebSocket transports (no live network keys required in CI).
- [ ] **License Compliance:** Updates `THIRD_PARTY_NOTICES.md` if any new SDK or package dependency is introduced.
