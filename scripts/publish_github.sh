#!/usr/bin/env bash
# Safe GitHub Pre-Publish & Release Gate ($0 CI/CD helper)
set -euo pipefail

CHECK_ONLY=0
TAG_NAME="${1:-v1.0.0}"
if [[ "${1:-}" == "--check-only" || "${2:-}" == "--check-only" ]]; then
  CHECK_ONLY=1
  if [[ "${1:-}" == "--check-only" ]]; then
    TAG_NAME="${2:-v1.0.0}"
  fi
fi

echo "=== QuantLoom Safe GitHub Pre-Publish Gate ==="

# 1. Verify no .env, DB, or private key files are tracked by Git
TRACKED_FORBIDDEN="$(git ls-files | grep -E '(^|/)\.env($|\.[^.]+$)|\.db$|\.sqlite|\.pem$|\.key$' | grep -v '\.env\.example$' || true)"
if [[ -n "$TRACKED_FORBIDDEN" ]]; then
  echo "[FAIL] Sensitive or runtime files are tracked by Git:"
  echo "$TRACKED_FORBIDDEN"
  exit 1
fi
echo "[PASS] Zero .env, database, or private key files tracked by Git."

# 2. Verify root documentation constraint (canonical root Markdown files)
ROOT_MDS="$(find . -maxdepth 1 -type f -name '*.md' -printf '%f\n' | sort)"
EXPECTED_MDS=$'CHANGELOG.md\nCONTRIBUTING.md\nDISCLAIMER.md\nREADME.md\nSECURITY.md\nTHIRD_PARTY_NOTICES.md'
if [[ "$ROOT_MDS" != "$EXPECTED_MDS" ]]; then
  echo "[FAIL] Unexpected root Markdown files found:"
  echo "$ROOT_MDS"
  exit 1
fi
echo "[PASS] Root Markdown structure strictly matches (README.md, LICENSE, DISCLAIMER.md, THIRD_PARTY_NOTICES.md, SECURITY.md, CONTRIBUTING.md, CHANGELOG.md)."

# 3. Check README brand lockup & banner PNGs
if [[ -f "docs/assets/quantloom-lockup-dark.png" && -f "docs/assets/quantloom-lockup-light.png" && -f "docs/assets/quantloom-banner-dark.png" && -f "docs/assets/quantloom-banner-light.png" ]]; then
  echo "[PASS] Brand lockup & banner PNG assets present in docs/assets/."
else
  echo "[WARN] Optional PNG assets missing in docs/assets/ (quantloom-lockup-*.png / quantloom-banner-*.png)."
fi

# 4. Validate Dev and Production Docker Compose schemas
docker compose config --quiet
docker compose -f docker-compose.prod.yml config --quiet
echo "[PASS] Both docker-compose.yml and docker-compose.prod.yml validated cleanly."

# 5. Scan staged (or tracked source) files for accidental API key patterns
SCAN_LIST="$(git diff --cached --name-only --diff-filter=ACM || true)"
if [[ -z "$SCAN_LIST" ]]; then
  SCAN_LIST="$(git ls-files backend/app frontend/src .env.example)"
fi

SECRET_REGEX='(AIza[0-9A-Za-z_-]{16,}|sk-or-v1-[0-9A-Za-z-]{16,}|gAAAA[A-Za-z0-9_=-]{20,}|-----BEGIN [A-Z ]*PRIVATE KEY-----|AKIA[0-9A-Z]{16})'
FOUND_SECRETS=""
while IFS= read -r file; do
  [[ -z "$file" || ! -f "$file" ]] && continue
  if grep -Ev 'AKIAIOSFODNN7EXAMPLE' "$file" | grep -Eq "$SECRET_REGEX"; then
    FOUND_SECRETS="${FOUND_SECRETS}\n${file}"
  fi
done <<< "$SCAN_LIST"

if [[ -n "$FOUND_SECRETS" ]]; then
  echo -e "[FAIL] Accidental secret pattern detected in:${FOUND_SECRETS}"
  exit 1
fi
echo "[PASS] Secret pattern scan clean across checked files."

echo ""
echo "=== Suggested Safe Publish Commands (${TAG_NAME}) ==="
echo "  git add ."
echo "  git commit -m \"chore(release): prepare QuantLoom ${TAG_NAME}\""
echo "  git tag -a ${TAG_NAME} -m \"QuantLoom ${TAG_NAME}\""
echo "  git push origin main --tags"

if [[ "$CHECK_ONLY" -eq 1 ]]; then
  echo ""
  echo "Pre-publish dry gate PASSED (--check-only)."
fi
