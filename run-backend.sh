#!/usr/bin/env bash
# Update backend deps and run the API.   ./run-backend.sh [--pull]
set -euo pipefail
ROOT="$(cd "$(dirname "$0")" && pwd)"
BACKEND="$ROOT/code/backend"

[[ "${1:-}" == "--pull" ]] && git -C "$ROOT" pull --ff-only
[[ -f "$ROOT/.env" ]] && { set -a; source "$ROOT/.env"; set +a; }
PORT="${BACKEND_PORT:-8000}"

[[ -d "$BACKEND/.venv" ]] || python3 -m venv "$BACKEND/.venv"
"$BACKEND/.venv/bin/pip" install -q -r "$BACKEND/requirements.txt"

python3 "$ROOT/intelligence/verify_engine.py" "$ROOT/intelligence"

echo "==> backend http://localhost:$PORT  (docs: /docs, health: /health)"
cd "$BACKEND" && exec .venv/bin/uvicorn app.main:app --reload --port "$PORT"
