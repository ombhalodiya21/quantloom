---
title: Self-Hosting (Docker, PostgreSQL, MultiFernet Key Rotation, OCI ARM64)
category: Operations & SDK
order: 7
slug: self-hosting
summary: Deploying QuantLoom in Docker Compose with PostgreSQL, key rotation, container sandboxing, and Oracle Cloud ARM64 notes.
---

## Production Topology

QuantLoom ships cleanly as decoupled Next.js frontend and FastAPI backend containers backed by PostgreSQL (`asyncpg`):

```bash
docker compose -f docker-compose.prod.yml up -d --build
```

## MultiFernet Credential Encryption & Key Rotation

Exchange API keys, secrets, and TOTP seeds are stored encrypted via `cryptography.fernet.MultiFernet`:

- Configure `QUANTLOOM_VAULT_KEYS` with comma-separated Fernet keys (newest key first).
- Rotating keys never breaks existing stored broker sessions—older ciphertext decrypts seamlessly and re-encrypts onto the primary key.
- `SecretScrubberFilter` redacts Bearer headers, API keys, and tokens across all structured logs and tracebacks.

## Container Sandbox & OCI ARM64 Compatibility

- Set `QUANTLOOM_SANDBOX_MODE=CONTAINER` in production so untrusted user strategies execute with `--network none`, `--read-only`, `--cap-drop ALL`, `--pids-limit 64`, and explicit CPU/RAM limits.
- Self-contained HTML & `@media print` SVG reports require zero headless Chromium or WeasyPrint binary dependencies, ensuring instant zero-error builds on both `linux/amd64` and **Oracle Cloud `linux/arm64` Ampere** hosts.
