#!/bin/bash
# Nightly database backup: dump PostgreSQL, compress, copy to the S3 bucket.
# Backups older than 30 days are removed by the bucket's own rule.
# Works for both setups: the database in Docker on this server, or on Amazon RDS.
set -euo pipefail
cd /opt/bioaide
setting() { grep "^$1=" .env | cut -d= -f2-; }
S3_BUCKET=$(setting S3_BUCKET)
DB_HOST=$(setting DB_HOST || true)
STAMP=$(date +%F-%H%M)
FILE=/tmp/bioaide-$STAMP.sql.gz
trap 'rm -f "$FILE"' EXIT

if [ -n "$DB_HOST" ]; then
  # RDS: run pg_dump from a throwaway PostgreSQL container against the database.
  docker run --rm -e PGPASSWORD="$(setting DB_PASSWORD)" -e PGSSLMODE=require postgres:16-alpine \
    pg_dump -h "$DB_HOST" -U "$(setting DB_USER)" -d "$(setting DB_NAME)" --no-owner --no-privileges | gzip > "$FILE"
else
  docker compose exec -T db pg_dump -U bioaide bioaide | gzip > "$FILE"
fi
# An empty dump means the backup failed; do not upload it.
[ "$(stat -c %s "$FILE")" -gt 1000 ]
aws s3 cp "$FILE" "s3://$S3_BUCKET/backups/bioaide-$STAMP.sql.gz" --only-show-errors
echo "$(date -Is) backup uploaded: backups/bioaide-$STAMP.sql.gz"
