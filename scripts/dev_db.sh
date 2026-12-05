#!/usr/bin/env bash
# Project-local Postgres for development when Docker isn't available.
#   scripts/dev_db.sh start   # init (first run) + start on :5433, data in data/pg
#   scripts/dev_db.sh stop
#   scripts/dev_db.sh status
# Needs Postgres 16+ and the pgvector extension installed (brew install postgresql@17 pgvector).
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
PGDATA="$ROOT/data/pg"
PORT="${FINRAG_PG_PORT:-5433}"
LOG="$ROOT/data/pg.log"

init() {
  mkdir -p "$ROOT/data"
  initdb -D "$PGDATA" -U finrag --auth=trust --encoding=UTF8 >/dev/null
  echo "port = $PORT" >> "$PGDATA/postgresql.conf"
  echo "listen_addresses = 'localhost'" >> "$PGDATA/postgresql.conf"
}

start() {
  [ -f "$PGDATA/PG_VERSION" ] || init
  if pg_ctl -D "$PGDATA" status >/dev/null 2>&1; then echo "already running on :$PORT"; else
    pg_ctl -D "$PGDATA" -l "$LOG" -w start >/dev/null && echo "started on :$PORT"; fi
  for db in finrag finrag_test; do
    psql -h localhost -p "$PORT" -U finrag -d postgres -tAc "SELECT 1 FROM pg_database WHERE datname='$db'" | grep -q 1 \
      || createdb -h localhost -p "$PORT" -U finrag "$db"
    psql -h localhost -p "$PORT" -U finrag -d "$db" -qc "CREATE EXTENSION IF NOT EXISTS vector" >/dev/null
  done
  echo "DATABASE_URL=postgresql+psycopg://finrag@localhost:$PORT/finrag"
}

case "${1:-start}" in
  start) start ;;
  stop) pg_ctl -D "$PGDATA" -w stop ;;
  status) pg_ctl -D "$PGDATA" status ;;
  *) echo "usage: $0 start|stop|status"; exit 1 ;;
esac
