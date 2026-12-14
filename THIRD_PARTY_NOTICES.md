# Third-Party Notices & Open-Source Attributions

QuantLoom is clean-room open-source software built on top of open-source libraries. We gratefully acknowledge the authors and maintainers of the following components:

## Frontend Dependencies

| Component | License | Copyright / Author | Attribution & Compliance Notes |
|---|---|---|---|
| **TradingView Lightweight Charts** (`lightweight-charts`) | Apache License 2.0 | TradingView, Inc. | Used strictly with the required attribution notice enabled (`attributionLogo: true`) on all chart instances in compliance with Apache-2.0 NOTICE terms. |
| **Monaco Editor** (`@monaco-editor/react`, `monaco-editor`) | MIT License | Microsoft Corporation & Suren Atoyan | Embedded Python strategy IDE editor. |
| **Next.js** (`next`) | MIT License | Vercel, Inc. | App Router React framework. |
| **React & React DOM** (`react`, `react-dom`) | MIT License | Meta Platforms, Inc. | UI rendering engine. |
| **Tailwind CSS** (`tailwindcss`) | MIT License | Tailwind Labs, Inc. | Utility-first styling system. |
| **Lucide React** (`lucide-react`) | ISC License | Lucide Contributors | Open-source vector iconography. |
| **Google Fonts** (`Space Grotesk`, `Inter`, `JetBrains Mono`) | SIL OFL 1.1 | Google Fonts & Font Authors | Display, UI sans-serif, and tabular monospace typography. |

## Backend Dependencies

| Component | License | Attribution Notes |
|---|---|---|
| **FastAPI** (`fastapi`) | MIT License | Sebastián Ramírez (`tiangolo`) — async REST & WebSocket API framework. |
| **SlowAPI** (`slowapi`) | MIT License | LaurentS — rate-limiting integration for FastAPI / Starlette endpoints. |
| **py_webauthn** (`webauthn`) | BSD-3-Clause | Duo Labs — FIDO2 / WebAuthn passkey registration and assertion verification. |
| **Starlette** (`starlette`) | BSD-3-Clause | Encode OSS — ASGI toolkit powering FastAPI. |
| **Uvicorn** (`uvicorn`) | BSD-3-Clause | Encode OSS — ASGI server. |
| **Pydantic & Pydantic Settings** (`pydantic`, `pydantic-settings`) | MIT License | Pydantic Services Inc. — strict schema & environment validation. |
| **SQLAlchemy** (`sqlalchemy`) | MIT License | Michael Bayer & SQLAlchemy Contributors — async ORM persistence. |
| **aiosqlite** (`aiosqlite`) | MIT License | Amethyst Reese — async SQLite driver. |
| **NumPy** (`numpy`) | BSD-3-Clause | NumPy Developers — numerical analytics. |
| **SciPy** (`scipy`) | BSD-3-Clause | SciPy Developers — exact statistical distributions & optimization for Deflated Sharpe Ratio and Black-Scholes Greeks / IV. |
| **DEAP** (`deap`) | LGPL-3.0 | François-Michel De Rainville et al. — Distributed Evolutionary Algorithms in Python for genetic strategy optimization. |
| **Pandas** (`pandas`) | BSD-3-Clause | PyData Development Team — time-series tear-sheet analytics. |
| **PyArrow** (`pyarrow`) | Apache License 2.0 | Apache Software Foundation — columnar Apache Parquet dataset exports. |
| **Authlib** (`authlib`) | BSD-3-Clause | Hsiaoming Yang / Authlib — Starlette/FastAPI OAuth2 & OpenID Connect client. |
| **ItsDangerous** (`itsdangerous`) | BSD-3-Clause | Pallets Projects — cryptographically signed Starlette session cookies. |
| **Typer** (`typer`) | MIT License | Sebastián Ramírez (`tiangolo`) — local `ql` command-line workflow. |
| **Rich** (`rich`) | MIT License | Will McGugan / Textualize — terminal tables, progress bars, and formatted diagnostics. |
| **Watchdog** (`watchdog`) | Apache License 2.0 | Yesudeep Mangalapilly & Watchdog Contributors — local filesystem watcher for `ql watch`. |
| **HTTPX** (`httpx`) | BSD-3-Clause | Encode OSS — async HTTP client. |
| **websockets** (`websockets`) | BSD-3-Clause | Aymeric Augustin — async WebSocket client/server library. |
| **cryptography** (`cryptography`) | Apache-2.0 / BSD-3-Clause | PyCA — Fernet symmetric encryption for BYOK vault. |
| **ARQ** (`arq`) | MIT License | Samuel Colvin — async Redis/Valkey job queue and background worker runtime. |
| **redis-py** (`redis`) | MIT License | Redis Ltd. & Contributors — async RESP client powering ARQ/Valkey worker queues. |
| **PyOTP** (`pyotp`) | MIT License | Mark Percival & PyOTP Contributors — RFC 6238 TOTP generation. |
| **nh3** (`nh3`) | MIT / Apache-2.0 | Rust-backed Ammonia HTML/XSS sanitizer for user-submitted content. |
| **Kotak Neo Python SDK** (`kotakneoapi` / `neo_api_client`) | MIT License | Kotak Neo API SDK integration using user-supplied BYOK credentials. |

## Trademark Notice

All product names, broker names, and exchange marks (including **Binance**, **Alpaca**, **Finnhub**, **Kotak Securities / Kotak Neo**, **TradingView**, **QuantConnect**, **Interactive Brokers**, **Zerodha Kite**, **NSE**, and **BSE**) are trademarks or registered trademarks of their respective owners. QuantLoom is an independent open-source project and is not affiliated with, endorsed by, or sponsored by any of these entities.
