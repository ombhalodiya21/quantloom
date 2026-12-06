# Security Policy

QuantLoom is designed and maintained by **Om Bhalodiya** ([@ombhalodiya21](https://github.com/ombhalodiya21)). Security of user credentials, sandbox isolation, and pre-trade financial guardrails is a first-class requirement.

## Supported Versions

| Version / Branch | Security Updates |
|---|---|
| `v1.1.x` (`release/v1.1.0` / `main`) | Supported |
| `v1.0.x` (`v1.0.0`) | Critical fixes only |

## Reporting a Vulnerability

- **Do NOT** open public GitHub issues, pull requests, or discussions for security vulnerabilities, secret leaks, sandbox escapes, or risk-bypass defects.
- Report suspected vulnerabilities privately via **[GitHub Security Advisories](https://github.com/ombhalodiya21/quantloom/security/advisories/new)**.
- Never attach or paste `.env` files, `MASTER_ENCRYPTION_KEY`, API keys/secrets, TOTP seeds, MPINs, Bearer tokens, or live database snapshots (`*.db`, `*.sqlite*`).
- Please include exact reproduction steps, affected component (`backend`, `frontend`, `docker`, or broker adapter), and scrubbed diagnostic logs.

## Security Architecture & Boundaries

### 1. Fernet Credential Vault & Log Redaction
- User-supplied broker API keys, secrets, TOTP keys, and MPINs (BYOK) are encrypted at rest using `cryptography.fernet` keyed by `MASTER_ENCRYPTION_KEY` in `backend/app/risk/vault.py` (`FernetCredentialVault`).
- Secret fields are never returned in plain text from backend HTTP responses.
- Keep `MASTER_ENCRYPTION_KEY` (32-byte URL-safe base64 Fernet key) exclusively in local `.env` or secret managers—never in source files or Docker build arguments. Rotating or losing `MASTER_ENCRYPTION_KEY` invalidates previously stored encrypted credentials.
- `SecretScrubberFilter` and the global HTTP 500 exception handler (`backend/app/logging_security.py`) mask Bearer tokens, `AIza...` / `sk-or-v1-...` keys, Fernet `gAAAA...` blobs, and credential fields from logs and error payloads.

### 2. Strategy Execution Sandbox Boundaries
- Submitted Python strategy code is validated before execution via `validate_strategy_ast` (`backend/app/backtest/sandbox.py`):
  - **Allow-listed imports only:** `math`, `statistics`, `dataclasses`, `typing`, `collections`, `enum`, `numpy`, `pandas`, and `app.backtest.strategy`.
  - **Blocked imports & builtins:** `os`, `subprocess`, `socket`, `sys`, `pathlib`, `ctypes`, `importlib`, `open`, `eval`, `exec`, `compile`, `__import__`, `getattr`/`setattr`/`delattr`, and dunder reflection attributes (`__subclasses__`, `__globals__`, `__code__`, etc.).
- Approved strategies execute inside an isolated Python worker subprocess (`python -m app.backtest.worker`) with a stripped environment (`PATH`, `SYSTEMROOT`, `PYTHONDONTWRITEBYTECODE`, `PYTHONUNBUFFERED`) and bounded execution timeouts.
- The AST sandbox assumes **untrusted strategy syntax**, while the underlying FastAPI/OS host assumes trusted operator configuration (API tokens, `.env`, and container runtime isolation via non-root users and `quantloom_internal` bridge networking).

### 3. Live Execution Risk Guardrails
- Every live broker order must route through `RiskManager` (`backend/app/risk/manager.py`) before hitting an external exchange adapter.
- Kotak Neo live sessions verify `EXPECTED_STATIC_IPV4` pre-flight alignment and enforce `< 10 orders/s` token-bucket throttling.
- The top-bar **Emergency Kill Switch** (`POST /api/v1/risk/kill-switch`) halts strategy execution, cancels working orders, and persists immutable audit records.
