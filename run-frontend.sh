#!/usr/bin/env bash
# Update frontend deps and run the dev server.   ./run-frontend.sh [--pull]
set -euo pipefail
ROOT="$(cd "$(dirname "$0")" && pwd)"
FRONTEND="$ROOT/code/frontend"

[[ "${1:-}" == "--pull" ]] && git -C "$ROOT" pull --ff-only
[[ -f "$ROOT/.env" ]] && { set -a; source "$ROOT/.env"; set +a; }
PORT="${FRONTEND_PORT:-3000}"
export NEXT_PUBLIC_API_URL="${NEXT_PUBLIC_API_URL:-http://localhost:${BACKEND_PORT:-8000}}"

cd "$FRONTEND"
npm install --silent --no-audit --no-fund

echo "==> frontend http://localhost:$PORT  (API: $NEXT_PUBLIC_API_URL)"
exec npm run dev -- --port "$PORT"
