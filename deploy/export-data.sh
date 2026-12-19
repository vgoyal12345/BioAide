#!/bin/bash
# Export everything this server holds into one file: the whole database and every uploaded report.
# Usage: sudo /opt/bioaide/deploy/export-data.sh
# The file is stored in this account's S3 bucket under exports/, and a temporary download link is
# printed. Use the link to save a copy on your own computer and to import into another server
# with deploy/import-data.sh. Nothing on this server is changed.
set -euo pipefail
cd /opt/bioaide
setting() { grep "^$1=" .env | cut -d= -f2- || true; }
S3_BUCKET=$(setting S3_BUCKET)
DB_HOST=$(setting DB_HOST)
export AWS_DEFAULT_REGION=$(setting AWS_REGION)
[ -n "$S3_BUCKET" ] || { echo "S3_BUCKET is not set in .env; this script needs the S3 bucket." >&2; exit 1; }

# Run a PostgreSQL tool against the database, wherever it lives (Docker here, or Amazon RDS).
pg() {
  local tool=$1; shift
  if [ -n "$DB_HOST" ]; then
    docker run --rm -i -e PGPASSWORD="$(setting DB_PASSWORD)" -e PGSSLMODE=require postgres:16-alpine \
      "$tool" -h "$DB_HOST" -U "$(setting DB_USER)" -d "$(setting DB_NAME)" "$@"
  else
    docker compose exec -T db "$tool" -U bioaide -d bioaide "$@"
  fi
}

STAMP=$(date +%F-%H%M)
WORK=$(mktemp -d /tmp/bioaide-export.XXXXXX)
trap 'rm -rf "$WORK"' EXIT
mkdir -p "$WORK/bundle/reports"

echo "1/4 Exporting the database..."
pg pg_dump --no-owner --no-privileges > "$WORK/bundle/database.sql"
[ "$(stat -c %s "$WORK/bundle/database.sql")" -gt 1000 ] || { echo "The database export is empty; stopping." >&2; exit 1; }

echo "2/4 Copying uploaded report files..."
aws s3 sync "s3://$S3_BUCKET/reports/" "$WORK/bundle/reports/" --only-show-errors

# Record counts, so the import can confirm that everything arrived.
pg psql -At -F= -c "select 'patients', count(*) from patients union all select 'leads', count(*) from leads union all select 'users', count(*) from users union all select 'reports', count(*) from reports order by 1" > "$WORK/bundle/counts.txt"
echo "report_files=$(find "$WORK/bundle/reports" -type f | wc -l)" >> "$WORK/bundle/counts.txt"

echo "3/4 Packing into one file..."
NAME=bioaide-export-$STAMP.tar.gz
tar -czf "$WORK/$NAME" -C "$WORK/bundle" .

echo "4/4 Storing it in S3..."
aws s3 cp "$WORK/$NAME" "s3://$S3_BUCKET/exports/$NAME" --only-show-errors
URL=$(aws s3 presign "s3://$S3_BUCKET/exports/$NAME" --expires-in 21600)

echo
echo "Export finished: $NAME ($(du -h "$WORK/$NAME" | cut -f1))"
echo "Contents:"
sed 's/^/  /' "$WORK/bundle/counts.txt"
echo
echo "Stored at: s3://$S3_BUCKET/exports/$NAME"
echo
echo "Download link, valid for a few hours. Treat it like a password: anyone with it can download the data."
echo
echo "$URL"
echo
echo "If the link has expired, get a fresh one with:"
echo "  sudo sh -c 'cd /opt/bioaide && AWS_DEFAULT_REGION=$AWS_DEFAULT_REGION aws s3 presign s3://$S3_BUCKET/exports/$NAME --expires-in 21600'"
