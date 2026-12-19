#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"

if [ ! -x ".venv/bin/python" ]; then
  ./install.sh
fi

if [ ! -f "web/dist/index.html" ]; then
  (cd web && { [ -d node_modules ] || npm install; } && npm run build)
fi

echo "[QuantLoom] Starting Decision OS at http://127.0.0.1:8000 ..."
(
  sleep 2
  if command -v xdg-open >/dev/null 2>&1; then
    xdg-open "http://127.0.0.1:8000" >/dev/null 2>&1 || true
  elif command -v open >/dev/null 2>&1; then
    open "http://127.0.0.1:8000" >/dev/null 2>&1 || true
  fi
) &
exec .venv/bin/python -m uvicorn app:app --host 127.0.0.1 --port 8000
