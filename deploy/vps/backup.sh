#!/usr/bin/env bash
# Daily PostgreSQL backup (scheduled by setup.sh). Keeps the last 14 days.
# Restore: gunzip -c backups/<file>.sql.gz | docker compose -f docker-compose.vps.yml exec -T postgres psql -U karyawan karyawan
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
cd "$ROOT"
mkdir -p backups
chmod 700 backups

user="$(grep -E '^POSTGRES_USER=' .env | cut -d= -f2-)"
db="$(grep -E '^POSTGRES_DB=' .env | cut -d= -f2-)"
file="backups/karyawan-$(date +%Y%m%d-%H%M%S).sql.gz"

docker compose -f docker-compose.vps.yml exec -T postgres pg_dump -U "${user:-karyawan}" "${db:-karyawan}" | gzip > "$file"
find backups -name 'karyawan-*.sql.gz' -mtime +14 -delete
echo "$(date -Is) backup written: $file ($(du -h "$file" | cut -f1))"
