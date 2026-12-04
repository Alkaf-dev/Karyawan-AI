#!/usr/bin/env bash
set -euo pipefail

cd "$(dirname "$0")/../.."

if [ ! -f .env ]; then
  echo "Missing .env. Copy deploy/oracle/env.production.example to .env and fill it first." >&2
  exit 1
fi

if grep -q "CHANGE_ME" .env; then
  echo "Refusing to deploy: .env still contains CHANGE_ME placeholders." >&2
  exit 1
fi

docker compose -f docker-compose.prod.yml --profile caddy up -d --build
docker compose -f docker-compose.prod.yml ps
