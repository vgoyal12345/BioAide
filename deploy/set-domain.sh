#!/bin/bash
# Put the site on a domain with https.   Usage: sudo ./deploy/set-domain.sh app.yourclinic.in
# Run it after the domain's A record points at this server. Safe to run again with another domain.
# The data is not touched: the database and uploaded files stay where they are.
set -euo pipefail
DOMAIN="${1:-}"
if ! [[ "$DOMAIN" =~ ^[a-z0-9]([a-z0-9.-]*[a-z0-9])?\.[a-z]{2,}$ ]]; then
  echo "Give the domain in lower case without http://, for example: $0 app.yourclinic.in" >&2
  exit 1
fi
cd /opt/bioaide

put() {  # set KEY=VALUE in .env, replacing any existing line
  if grep -q "^$1=" .env; then sed -i "s|^$1=.*|$1=$2|" .env; else echo "$1=$2" >> .env; fi
}

# Servers on Amazon RDS already use the production file; the rest move to the one with the https front door.
if grep -q '^DB_HOST=' .env; then put COMPOSE_FILE docker-compose.prod.yml; else put COMPOSE_FILE docker-compose.aws.yml; fi
put SITE_ADDRESS "$DOMAIN"

# The old setup published the website directly on port 80; stop it so the front door can take over.
docker compose -f docker-compose.yml stop web 2>/dev/null || true
docker compose up -d --build --remove-orphans
echo
echo "Done. Open https://$DOMAIN in a minute or two."
echo "If it does not open, check that the domain points at this server, then run:"
echo "  sudo sh -c 'cd /opt/bioaide && docker compose logs --tail 30 proxy'"
