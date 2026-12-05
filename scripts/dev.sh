#!/usr/bin/env bash
# One-command local start: database, migrations, then API (:8000, auto-reload), ingestion worker
# and web app (:3000) together with prefixed logs. Ctrl-C stops all three.
#   API_PORT=8010 WEB_PORT=3010 scripts/dev.sh     # if 8000/3000 are taken
set -euo pipefail
cd "$(dirname "$0")/.."
API_PORT="${API_PORT:-8000}"
WEB_PORT="${WEB_PORT:-3000}"

make -s db-up
(cd backend && uv run alembic upgrade head)

pids=()
run() {  # run NAME COLOR DIR CMD... — prefix every output line with the service name
  local name=$1 color=$2 dir=$3; shift 3
  (cd "$dir" && "$@" 2>&1 | while IFS= read -r line; do printf '\033[%sm%-6s\033[0m %s\n' "$color" "$name" "$line"; done) &
  pids+=($!)
}
killtree() {  # children first, so nothing is orphaned
  local child
  for child in $(pgrep -P "$1" 2>/dev/null); do killtree "$child"; done
  kill -TERM "$1" 2>/dev/null || true
}
stop() {
  trap - INT TERM EXIT
  echo "stopping…"
  for pid in ${pids[@]+"${pids[@]}"}; do killtree "$pid"; done
  wait 2>/dev/null || true
}
trap stop INT TERM EXIT

run api 36 backend env CORS_ORIGINS="[\"http://localhost:$WEB_PORT\"]" uv run uvicorn app.api.main:app --reload --port "$API_PORT"
run worker 35 backend uv run python -m app.worker
run web 32 frontend env VITE_API_BASE_URL="http://localhost:$API_PORT" npm run dev -- --port "$WEB_PORT" --strictPort

echo "FinRAG: web http://localhost:$WEB_PORT · API http://localhost:$API_PORT/docs · Ctrl-C to stop"
wait -n 2>/dev/null || wait   # bash 3.2 (macOS) has no wait -n: wait for all
