# QuantLoom Scripts & Tooling

Operational, security, database, and QA utilities for QuantLoom:

| Script | Purpose |
|---|---|
| `preflight_check.py` | Pre-flight production readiness verifier (MultiFernet keys, sandbox mode, DB, static IPv4, Binance clock drift). |
| `rotate_master_key.py` | Zero-downtime MultiFernet credential re-encryption tool for vault rotation. |
| `backup_db.sh` / `restore_db.sh` | Hot SQLite / PostgreSQL snapshot backup and restore helpers with 7-day rolling retention. |
| `docker_ops.sh` | Cross-platform Docker Compose dev/prod/test/backup entrypoint invoked by `Makefile`. |
| `publish_github.sh` | Pre-publish hygiene, secret pattern, root Markdown, and Docker Compose validation gate. |
| `e2e_binance_testnet.py` | Optional live integration harness against Binance Spot Testnet with `RiskManager` validation. |
| `seed_demo_showcase.py` | Idempotent isolated demo workspace seeder (`--demo-db`). |
| `capture_showcase_media.mjs` | Headless Playwright full-route QA crawler and dual-theme media generator. |
| `check_docs.py` | Validates Markdown links, balanced fenced code blocks, and referenced local media assets. |
| `check_mojibake.py` | Detects text-encoding corruption (UTF-8/CP1252 mojibake) across tracked source and doc files. |
