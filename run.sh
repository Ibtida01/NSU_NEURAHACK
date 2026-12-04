#!/usr/bin/env bash
# Update dependencies and run backend + frontend together.
#   ./run.sh          sync deps, start both
#   ./run.sh --pull   git pull (fast-forward only) first
# Ctrl+C stops both.
set -euo pipefail

ROOT="$(cd "$(dirname "$0")" && pwd)"
BACKEND="$ROOT/code/backend"
FRONTEND="$ROOT/code/frontend"

if [[ "${1:-}" == "--pull" ]]; then
  echo "==> git pull"
  git -C "$ROOT" pull --ff-only
fi

# Env: .env (gitignored) overrides defaults
if [[ -f "$ROOT/.env" ]]; then
  set -a; source "$ROOT/.env"; set +a
fi
export BACKEND_PORT="${BACKEND_PORT:-8000}" FRONTEND_PORT="${FRONTEND_PORT:-3000}"
export NEXT_PUBLIC_API_URL="${NEXT_PUBLIC_API_URL:-http://localhost:$BACKEND_PORT}"

echo "==> backend deps"
[[ -d "$BACKEND/.venv" ]] || python3 -m venv "$BACKEND/.venv"
"$BACKEND/.venv/bin/pip" install -q -r "$BACKEND/requirements.txt"

echo "==> frontend deps"
(cd "$FRONTEND" && npm install --silent --no-audit --no-fund)

cleanup() { echo; echo "==> stopping"; kill 0 2>/dev/null || true; }
trap cleanup EXIT INT TERM

echo "==> backend  http://localhost:$BACKEND_PORT  (docs: /docs, health: /health)"
(cd "$BACKEND" && exec .venv/bin/uvicorn app.main:app --reload --port "$BACKEND_PORT") &

echo "==> frontend http://localhost:$FRONTEND_PORT"
(cd "$FRONTEND" && exec npm run dev -- --port "$FRONTEND_PORT") &

wait
