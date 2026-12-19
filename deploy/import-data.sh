#!/bin/bash
# Load an export made by deploy/export-data.sh into THIS server, replacing what it holds.
# Usage: sudo /opt/bioaide/deploy/import-data.sh 'DOWNLOAD-LINK-OR-FILE' --replace-all-data
# The database on this server is emptied first, then filled from the export; report files are
# added to this server's S3 bucket. Works with the database in Docker or on Amazon RDS.
set -euo pipefail
SRC="${1:-}"
if [ -z "$SRC" ] || [ "${2:-}" != "--replace-all-data" ]; then
  echo "Usage: $0 'DOWNLOAD-LINK-OR-FILE' --replace-all-data" >&2
  echo "This replaces ALL data on this server with the export. The flag confirms you mean it." >&2
  exit 1
fi
cd /opt/bioaide
setting() { grep "^$1=" .env | cut -d= -f2- || true; }
S3_BUCKET=$(setting S3_BUCKET)
DB_HOST=$(setting DB_HOST)
export AWS_DEFAULT_REGION=$(setting AWS_REGION)
[ -n "$S3_BUCKET" ] || { echo "S3_BUCKET is not set in .env; this script needs the S3 bucket." >&2; exit 1; }

pg() {
  local tool=$1; shift
  if [ -n "$DB_HOST" ]; then
    docker run --rm -i -e PGPASSWORD="$(setting DB_PASSWORD)" -e PGSSLMODE=require postgres:16-alpine \
      "$tool" -h "$DB_HOST" -U "$(setting DB_USER)" -d "$(setting DB_NAME)" "$@"
  else
    docker compose exec -T db "$tool" -U bioaide -d bioaide "$@"
  fi
}
counts() {
  pg psql -At -F= -c "select 'patients', count(*) from patients union all select 'leads', count(*) from leads union all select 'users', count(*) from users union all select 'reports', count(*) from reports order by 1"
}

WORK=$(mktemp -d /tmp/bioaide-import.XXXXXX)
trap 'rm -rf "$WORK"' EXIT

echo "1/6 Getting the export file..."
case "$SRC" in
  http://*|https://*) curl -fL --silent --show-error -o "$WORK/export.tar.gz" "$SRC" ;;
  *) cp "$SRC" "$WORK/export.tar.gz" ;;
esac
mkdir "$WORK/bundle"
tar -xzf "$WORK/export.tar.gz" -C "$WORK/bundle"
[ -s "$WORK/bundle/database.sql" ] || { echo "This file is not a BioAide export (database.sql is missing)." >&2; exit 1; }
echo "The export contains:"
sed 's/^/  /' "$WORK/bundle/counts.txt"

echo "2/6 Checking the database connection..."
pg psql -At -c "select 1" > /dev/null

echo "3/6 Keeping a safety copy of what this server holds now..."
SAFETY=pre-import-$(date +%F-%H%M).sql.gz
pg pg_dump --no-owner --no-privileges | gzip > "$WORK/$SAFETY"
aws s3 cp "$WORK/$SAFETY" "s3://$S3_BUCKET/backups/$SAFETY" --only-show-errors
echo "  saved as backups/$SAFETY"

echo "4/6 Stopping the application and loading the database..."
docker compose stop backend
pg psql -q -v ON_ERROR_STOP=1 -c "SET client_min_messages = warning" -c "DROP SCHEMA public CASCADE" -c "CREATE SCHEMA public"
pg psql -q -v ON_ERROR_STOP=1 < "$WORK/bundle/database.sql" > /dev/null

echo "5/6 Copying report files into this server's S3 bucket..."
if [ -n "$(ls -A "$WORK/bundle/reports" 2>/dev/null)" ]; then
  aws s3 sync "$WORK/bundle/reports/" "s3://$S3_BUCKET/reports/" --only-show-errors
fi

echo "6/6 Starting the application..."
docker compose up -d

echo
echo "Import finished. This server now holds:"
counts | sed 's/^/  /' | tee "$WORK/now.txt"
echo "  report_files=$(aws s3 ls "s3://$S3_BUCKET/reports/" --recursive | wc -l)"
if diff <(grep -v report_files "$WORK/bundle/counts.txt") <(sed 's/^  //' "$WORK/now.txt") > /dev/null; then
  echo "The record counts match the export."
else
  echo "WARNING: the record counts differ from the export. Compare the two lists above." >&2
fi
echo
echo "Log in with the email and password you used on the OLD server: user accounts came across with the data."
