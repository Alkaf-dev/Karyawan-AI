#!/usr/bin/env bash
# Build and (re)start Karyawan AI on the VPS. Also the update command:
#   cd /opt/karyawan-ai && bash deploy/vps/deploy.sh
# Pulls the latest commit from GitHub first unless --no-pull is given.
set -euo pipefail

[ "${EUID}" -eq 0 ] || exec sudo -E bash "$0" "$@"

ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
cd "$ROOT"
COMPOSE=(docker compose -f docker-compose.vps.yml)

if [ ! -f .env ]; then
  echo "Missing .env. Run: sudo bash deploy/vps/setup.sh" >&2
  exit 1
fi
if grep -q "CHANGE_ME" .env; then
  echo "Refusing to deploy: .env still contains CHANGE_ME values:" >&2
  grep -n "CHANGE_ME" .env | cut -d= -f1 >&2
  exit 1
fi

if [ "${1:-}" != "--no-pull" ] && [ -d .git ]; then
  echo "==> Pulling latest code"
  git pull --ff-only
fi

echo "==> Building images (first build takes several minutes)"
"${COMPOSE[@]}" build api web

echo "==> Starting services"
"${COMPOSE[@]}" up -d --remove-orphans

echo "==> Waiting for the API to become healthy"
for _ in $(seq 1 60); do
  if "${COMPOSE[@]}" exec -T api curl -fsS http://localhost:8000/health >/dev/null 2>&1; then
    healthy=1
    break
  fi
  sleep 5
done
if [ "${healthy:-0}" != 1 ]; then
  echo "API did not become healthy. Logs:" >&2
  "${COMPOSE[@]}" logs --tail=80 api >&2
  exit 1
fi

docker image prune -f >/dev/null || true
"${COMPOSE[@]}" ps

domain="$(grep -E '^DOMAIN=' .env | cut -d= -f2-)"
echo
echo "Karyawan AI is running: https://${domain}"
echo "HTTPS certificates are issued on the first visit; allow up to a minute."
