#!/usr/bin/env bash
# Restore a backup into a database, then print row counts as a sanity check.
#
#   scripts/restore.sh backups/finrag-20261204T120000Z.dump finrag_restore   # a new database
#   scripts/restore.sh backups/… finrag --replace                               # overwrite (!)
#
# The server comes from DATABASE_URL (or the dev default); only the database name changes.
# Restoring into a new database first lets you check it before switching DATABASE_URL over.
set -euo pipefail

DUMP="${1:?usage: restore.sh DUMP TARGET_DB [--replace]}"
TARGET="${2:?usage: restore.sh DUMP TARGET_DB [--replace]}"
REPLACE="${3:-}"

URL="${DATABASE_URL:-postgresql://finrag@localhost:5433/finrag}"
URL="${URL/postgresql+psycopg:/postgresql:}"
BASE="${URL%/*}"            # server part, without the database name
QUERY=""
[[ "$URL" == *\?* ]] && QUERY="?${URL#*\?}"
ADMIN_URL="$BASE/postgres$QUERY"
TARGET_URL="$BASE/$TARGET$QUERY"

[ -f "$DUMP" ] || { echo "no such file: $DUMP" >&2; exit 1; }
pg_restore --list "$DUMP" >/dev/null

exists="$(psql "$ADMIN_URL" -tAc "SELECT 1 FROM pg_database WHERE datname = '$TARGET'")"
if [ "$exists" = "1" ]; then
  if [ "$REPLACE" != "--replace" ]; then
    echo "database $TARGET exists; pass --replace to overwrite it (stop the API and worker first)" >&2
    exit 1
  fi
  psql "$ADMIN_URL" -qc "DROP DATABASE \"$TARGET\" WITH (FORCE)"
fi
psql "$ADMIN_URL" -qc "CREATE DATABASE \"$TARGET\""
psql "$TARGET_URL" -qc "CREATE EXTENSION IF NOT EXISTS vector"

pg_restore --no-owner --no-privileges --exit-on-error --dbname="$TARGET_URL" "$DUMP" \
  2> >(grep -v 'extension "vector" already exists' >&2 || true)

echo "restored $DUMP → $TARGET"
psql "$TARGET_URL" -P pager=off -c "
  SELECT (SELECT version_num FROM alembic_version) AS migration,
         (SELECT count(*) FROM companies)  AS companies,
         (SELECT count(*) FROM documents)  AS documents,
         (SELECT count(*) FROM chunks)     AS chunks,
         (SELECT count(*) FROM financial_facts) AS facts,
         (SELECT count(*) FROM users)      AS users,
         (SELECT count(*) FROM sessions)   AS sessions,
         (SELECT count(*) FROM turns)      AS turns"
