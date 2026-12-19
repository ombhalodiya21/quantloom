#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"

echo "[QuantLoom] Installing Python backend and building the web workspace..."

if [ ! -x ".venv/bin/python" ]; then
  if command -v python3.12 >/dev/null 2>&1; then
    python3.12 -m venv .venv
  elif command -v python3 >/dev/null 2>&1; then
    python3 -m venv .venv
  else
    echo "[QuantLoom] ERROR: Python 3.12+ is required." >&2
    exit 1
  fi
fi

.venv/bin/python -m pip install --upgrade pip >/dev/null
.venv/bin/python -m pip install -e ".[dev]"

cd web
if [ ! -d node_modules ]; then
  npm install
else
  npm install --prefer-offline --no-audit --no-fund
fi
npm run build
cd ..

echo "[QuantLoom] Installation complete. Run ./run.sh to launch http://127.0.0.1:8000"
