#!/bin/sh
# Container entrypoint: api | worker | migrate | seed [TICKERS...] | any command.
set -e

case "${1:-api}" in
  api)
    if [ "${RUN_MIGRATIONS:-1}" = "1" ]; then
      echo "Applying database migrations…"
      alembic upgrade head
    fi
    exec uvicorn app.api.main:app \
      --host 0.0.0.0 --port "${PORT:-8000}" \
      --workers "${WEB_CONCURRENCY:-1}" \
      --proxy-headers --forwarded-allow-ips "${FORWARDED_ALLOW_IPS:-127.0.0.1}" \
      --timeout-graceful-shutdown 60 \
      --no-server-header
    ;;
  worker)
    exec python -m app.worker
    ;;
  migrate)
    exec alembic upgrade head
    ;;
  seed)
    shift
    exec python -m app.ingestion "$@"
    ;;
  *)
    exec "$@"
    ;;
esac
