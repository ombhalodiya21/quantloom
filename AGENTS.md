# QuantLoom — Codex Engineering & Design Guidelines

## Project Identity & Invariants
- Owner & sole copyright: **Om Bhalodia** (`ombhalodiya21/quantloom`, always lowercase in URLs, Docker, and GHCR paths).
- Stack: Next.js 15 (App Router, TypeScript, Tailwind) in `frontend/` + FastAPI (Python 3.11+, async SQLAlchemy, Alembic) in `backend/`.
- Financial math invariant: Use `Decimal` for all cash, price, quantity, PnL, slippage, fee, and tax math. Never introduce `float(` into `backend/app/quant` or `backend/app/execution`.
- Security invariant: Zero hardcoded secrets, no bare `except: pass`, preserve `MultiFernet` vault encryption, `SecretScrubberFilter`, AST/container sandbox limits, Binance 2026 WS API (`userDataStream.subscribe.signature`), Kotak Neo SEBI 2026 guardrails (static IPv4, `< 10 orders/s`, `algo_id`, MPP, IST hours), and Emergency Kill Switch.
- Live safety invariant: AI tools may never auto-deploy or place orders on LIVE real capital without explicit human step-up confirmation.

## Dual-Theme UI/UX System (Light & Dark)
- Every component must use semantic CSS variables (`frontend/src/styles/tokens.css`); zero hardcoded hex backgrounds inside TSX components.
- **Obsidian Dark (workspace default):** Canvas `#090B0E`, Surface `#101318`, Elevated `#161B22`, Hairline Border `#1E242D`, Primary Text `#F3F5F8`, Muted `#8A94A6`, Emerald `#10B981`, Crimson `#EF4444`, Cobalt `#3B82F6`, Amber `#F59E0B`.
- **Sunlit Brushed-Aluminum Light (marketing/docs/print default):** Canvas `#F7F8FA`, Surface `#FFFFFF`, Elevated `#EEF1F5`, Border `#DCE2EA`, Ink `#0F172A`, Slate `#475569`, Emerald `#059669`, Crimson `#DC2626`, Cobalt `#2563EB`, Amber `#D97706`.
- Enforce `tabular-nums` on every price, PnL, quantity, percentage, and timestamp.
- Preserve QuantLoom's woven-loom emblem, lockup geometry, and hero banner identity, evolving them into theme-adaptive Light/Dark SVG/React variants.

## Codex Execution & Windows PowerShell Rules
- Inspect existing files before editing; make surgical patches rather than duplicating architectures.
- Use non-interactive, Windows PowerShell-compatible commands (one command per line; avoid Unix-only `> /dev/null` or bash-only syntax).
- After edits, run all phase verification commands and fix every error until all checks exit `0`.
- Keep final task summaries compact: changed files list + Pass/Fail verification table.
