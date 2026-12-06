#!/usr/bin/env bash
# Cross-platform QuantLoom Docker & Ops Toolkit
set -euo pipefail

CMD="${1:-help}"
PROD_COMPOSE=(docker compose -f docker-compose.prod.yml)
DEV_COMPOSE=(docker compose -f docker-compose.yml)

case "$CMD" in
  dev)
    "${DEV_COMPOSE[@]}" up --build
    ;;
  prod-up)
    "${PROD_COMPOSE[@]}" up -d --build
    ;;
  prod-down)
    "${PROD_COMPOSE[@]}" down
    ;;
  prod-pull)
    "${PROD_COMPOSE[@]}" pull
    "${PROD_COMPOSE[@]}" up -d --remove-orphans
    ;;
  logs)
    "${PROD_COMPOSE[@]}" logs -f --timestamps
    ;;
  test)
    echo "[QuantLoom] Running backend tests in disposable Python 3.11 container..."
    docker run --rm -v "$(pwd)/backend:/work" -w /work python:3.11.11-slim bash -c \
      "pip install -q -r requirements.txt && ruff check . && pytest -v"
    echo "[QuantLoom] Running frontend checks in disposable Node 22 container..."
    docker run --rm -v "$(pwd)/frontend:/work" -w /work node:22.15.0-alpine sh -c \
      "npm ci --no-audit --no-fund && npm run type-check && npm run lint && npm run build"
    ;;
  preflight)
    python3 scripts/preflight_check.py "${@:2}"
    ;;
  backup)
    bash scripts/backup_db.sh
    ;;
  restore)
    bash scripts/restore_db.sh "${@:2}"
    ;;
  clean)
    docker image prune -f
    docker builder prune -f
    ;;
  *)
    echo "Usage: ./scripts/docker_ops.sh {dev|prod-up|prod-down|prod-pull|logs|test|preflight|backup|restore <file>|clean}"
    exit 1
    ;;
esac
