#!/usr/bin/env bash
# Back up the FinRAG database (custom-format pg_dump), keeping the last N days.
#
#   scripts/backup.sh                         # uses DATABASE_URL (or the dev default)
#   BACKUP_DIR=/backups KEEP_DAYS=14 scripts/backup.sh
#   docker compose exec -T db pg_dump -U finrag -Fc finrag > finrag.dump   # from the db container
#
# Schedule it (cron, systemd timer, your host's scheduled jobs) and copy BACKUP_DIR off the
# machine (S3/B2/rsync). Uploaded files live in the database; data/edgar is a re-downloadable cache.
set -euo pipefail

URL="${DATABASE_URL:-postgresql://finrag@localhost:5433/finrag}"
URL="${URL/postgresql+psycopg:/postgresql:}" # SQLAlchemy URL → libpq URL
BACKUP_DIR="${BACKUP_DIR:-$(cd "$(dirname "$0")/.." && pwd)/backups}"
KEEP_DAYS="${KEEP_DAYS:-7}"

mkdir -p "$BACKUP_DIR"
STAMP="$(date -u +%Y%m%dT%H%M%SZ)"
OUT="$BACKUP_DIR/finrag-$STAMP.dump"

pg_dump --format=custom --no-owner --no-privileges --file="$OUT.partial" "$URL"
mv "$OUT.partial" "$OUT"
# A dump that pg_restore can't list is not a backup.
pg_restore --list "$OUT" >/dev/null

echo "backup: $OUT ($(du -h "$OUT" | cut -f1))"
find "$BACKUP_DIR" -name 'finrag-*.dump' -type f -mtime +"$KEEP_DAYS" -print -delete | sed 's/^/pruned: /'
