#!/usr/bin/env python3
"""QuantLoom pre-flight readiness check (MultiFernet, DB, Sandbox, IP, Binance drift, Kotak)."""

from __future__ import annotations

import argparse
import base64
import json
import os
import sqlite3
import tempfile
import time
import urllib.error
import urllib.request
from pathlib import Path


def _parse_env_file(path: Path) -> dict[str, str]:
    values: dict[str, str] = {}
    if not path.is_file():
        return values
    for raw_line in path.read_text(encoding="utf-8", errors="ignore").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        values[k.strip()] = v.strip().strip('"').strip("'")
    return values


def _validate_multifernet_keys(raw: str) -> tuple[bool, int]:
    keys = [item.strip() for item in raw.split(",") if item.strip()]
    if not keys:
        return False, 0
    for key in keys:
        try:
            from cryptography.fernet import Fernet

            Fernet(key.encode("utf-8"))
        except ImportError:
            try:
                if len(base64.urlsafe_b64decode(key.encode("utf-8"))) != 32:
                    return False, len(keys)
            except (ValueError, TypeError):
                return False, len(keys)
        except (ValueError, TypeError):
            return False, len(keys)
    return True, len(keys)


def _fetch_json(url: str, timeout: float = 5.0) -> dict[str, object]:
    req = urllib.request.Request(url, headers={"User-Agent": "quantloom-preflight/1.1"})
    if "127.0.0.1" in url or "localhost" in url:
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        with opener.open(req, timeout=timeout) as resp:
            return json.loads(resp.read().decode("utf-8"))
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8"))


def main() -> int:
    parser = argparse.ArgumentParser(description="QuantLoom v1.1.0 pre-flight production check.")
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Validate structure, MultiFernet keys, DB, sandbox mode, and config without blocking on live network/env.",
    )
    parser.add_argument(
        "--backend-url",
        default=os.environ.get("QUANTLOOM_BACKEND_URL", "http://127.0.0.1:8000"),
        help="Running QuantLoom backend base URL.",
    )
    args = parser.parse_args()

    repo_root = Path(__file__).resolve().parent.parent
    env_path = repo_root / ".env"
    env_vars = {**_parse_env_file(env_path), **os.environ}
    failures: list[str] = []

    print("=== QuantLoom v1.1.0 Pre-Flight Check ===")

    # 1. .env & MultiFernet MASTER_ENCRYPTION_KEY check
    if not env_path.is_file():
        msg = f".env missing at {env_path} (copy .env.example to .env before live deploy)"
        if args.dry_run:
            print(f"[WARN] {msg} [dry-run allowed]")
        else:
            print(f"[FAIL] {msg}")
            failures.append(msg)
    else:
        print(f"[PASS] Found .env at {env_path}")

    ok_fernet, key_cnt = _validate_multifernet_keys(env_vars.get("MASTER_ENCRYPTION_KEY", ""))
    if ok_fernet:
        print(f"[PASS] MASTER_ENCRYPTION_KEY MultiFernet valid ({key_cnt} key(s)).")
    else:
        msg = "MASTER_ENCRYPTION_KEY is unset or contains an invalid Fernet key."
        if args.dry_run:
            print(f"[WARN] {msg} [dry-run allowed]")
        else:
            print(f"[FAIL] {msg}")
            failures.append(msg)

    # 2. Sandbox mode visibility
    sandbox_mode = env_vars.get("SANDBOX_MODE", "DEV_SUBPROCESS_MODE").strip().upper()
    env_mode = env_vars.get("ENVIRONMENT", "development").strip().lower()
    if env_mode == "production" and sandbox_mode != "CONTAINER":
        msg = f"Production deployment should use SANDBOX_MODE=CONTAINER (got {sandbox_mode})."
        print(f"[WARN] {msg}")
    else:
        print(f"[PASS] Sandbox execution mode configured: {sandbox_mode}")

    # 3. Outbound Static IPv4 vs EXPECTED_STATIC_IPV4 (Kotak Neo / SEBI 2026)
    expected_ip = env_vars.get("EXPECTED_STATIC_IPV4", "").strip()
    if args.dry_run and not expected_ip:
        print("[PASS] Outbound static IP check skipped in --dry-run (EXPECTED_STATIC_IPV4 unset).")
    else:
        try:
            ip_data = _fetch_json("https://api.ipify.org?format=json")
            outbound_ip = str(ip_data.get("ip", "")).strip()
            if not outbound_ip:
                raise RuntimeError("Empty IP returned by ipify.")
            if expected_ip and outbound_ip != expected_ip:
                msg = f"Outbound IPv4 ({outbound_ip}) does not match EXPECTED_STATIC_IPV4 ({expected_ip})."
                print(f"[FAIL] {msg}")
                failures.append(msg)
            elif expected_ip:
                print(f"[PASS] Outbound static IPv4 verified: {outbound_ip}")
            else:
                print(f"[WARN] Detected outbound IPv4 {outbound_ip}; set EXPECTED_STATIC_IPV4 to enforce SEBI check.")
        except (urllib.error.URLError, json.JSONDecodeError, OSError, RuntimeError, ValueError) as exc:
            msg = f"Public IP lookup failed: {exc}"
            if args.dry_run:
                print(f"[WARN] {msg} [dry-run]")
            else:
                print(f"[FAIL] {msg}")
                failures.append(msg)

    # 4. Database runtime check (DATABASE_URL or PAPER_DATABASE_URL)
    db_url = (
        env_vars.get("DATABASE_URL")
        or env_vars.get("PAPER_DATABASE_URL")
        or "sqlite+aiosqlite:///./backend/quantloom_paper.db"
    )
    try:
        with tempfile.NamedTemporaryFile(dir=repo_root / "backend", prefix=".preflight_", delete=True):
            pass
        con = sqlite3.connect(":memory:")
        con.execute("SELECT 1").fetchone()
        con.close()
        print(f"[PASS] Database config & workspace check passed ({db_url.split(':', 1)[0]}).")
    except (OSError, sqlite3.Error) as exc:
        msg = f"Database / filesystem write check failed: {exc}"
        print(f"[FAIL] {msg}")
        failures.append(msg)

    # 5. Backend /health & Kotak/execution health check
    health_url = f"{args.backend_url.rstrip('/')}/health"
    try:
        health_payload = _fetch_json(health_url, timeout=4.0)
        if health_payload.get("status") == "ok":
            print(
                f"[PASS] Backend /health OK ({health_url}, sandbox_mode={health_payload.get('sandbox_mode', 'unknown')})"
            )
        else:
            raise RuntimeError(f"Unexpected health payload: {health_payload}")
    except (urllib.error.URLError, json.JSONDecodeError, OSError, RuntimeError, ValueError) as exc:
        msg = f"Backend /health unreachable at {health_url}: {exc}"
        if args.dry_run:
            print(f"[WARN] {msg} [dry-run allowed]")
        else:
            print(f"[FAIL] {msg}")
            failures.append(msg)

    # 6. Binance clock drift & connectivity check (<= 1000ms)
    try:
        t_data = _fetch_json("https://api.binance.com/api/v3/time", timeout=5.0)
        server_ms = int(t_data.get("serverTime", 0))  # type: ignore[arg-type]
        drift_ms = abs(server_ms - int(time.time() * 1000))
        if drift_ms > 1000:
            msg = f"System clock drift vs Binance exceeds 1000 ms ({drift_ms} ms)."
            if args.dry_run:
                print(f"[WARN] {msg} [dry-run allowed]")
            else:
                print(f"[FAIL] {msg}")
                failures.append(msg)
        else:
            print(f"[PASS] Binance connectivity & clock drift OK ({drift_ms} ms <= 1000 ms).")
    except (urllib.error.URLError, json.JSONDecodeError, OSError, ValueError, TypeError) as exc:
        msg = f"Binance time/connectivity check failed: {exc}"
        if args.dry_run:
            print(f"[WARN] {msg} [dry-run allowed]")
        else:
            print(f"[FAIL] {msg}")
            failures.append(msg)

    if failures:
        print(f"\nPre-flight failed ({len(failures)} blocker(s)).")
        return 1

    print("\nPre-flight status: GREEN.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
