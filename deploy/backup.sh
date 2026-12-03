#!/bin/bash
# Nightly database backup: dump PostgreSQL, compress, copy to the S3 bucket.
# Backups older than 30 days are removed by the bucket's own rule.
set -euo pipefail
cd /opt/bioaide
S3_BUCKET=$(grep '^S3_BUCKET=' .env | cut -d= -f2-)
STAMP=$(date +%F-%H%M)
FILE=/tmp/bioaide-$STAMP.sql.gz
trap 'rm -f "$FILE"' EXIT

docker compose exec -T db pg_dump -U bioaide bioaide | gzip > "$FILE"
# An empty dump means the backup failed; do not upload it.
[ "$(stat -c %s "$FILE")" -gt 1000 ]
aws s3 cp "$FILE" "s3://$S3_BUCKET/backups/bioaide-$STAMP.sql.gz" --only-show-errors
echo "$(date -Is) backup uploaded: backups/bioaide-$STAMP.sql.gz"
