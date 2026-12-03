#!/bin/bash
# Bring the server to the latest code on GitHub. A backup is taken first.
set -euo pipefail
cd /opt/bioaide
./deploy/backup.sh
git pull --ff-only
docker compose up -d --build
docker image prune -f
echo "Update finished"
