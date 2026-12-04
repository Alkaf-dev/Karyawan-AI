#!/usr/bin/env bash
# One-time setup of a fresh Ubuntu/Debian VPS for Karyawan AI.
#   git clone https://github.com/Alkaf-dev/Karyawan-AI.git /opt/karyawan-ai
#   cd /opt/karyawan-ai && sudo bash deploy/vps/setup.sh
# Safe to re-run: existing swap, Docker, .env and cron entries are kept.
set -euo pipefail

[ "${EUID}" -eq 0 ] || exec sudo -E bash "$0" "$@"

ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
cd "$ROOT"

say() { printf '\n\033[1;36m==> %s\033[0m\n' "$*"; }

# ---------------------------------------------------------------- swap (builds need memory)
if ! swapon --show | grep -q .; then
  say "Creating 2 GB swap file"
  fallocate -l 2G /swapfile || dd if=/dev/zero of=/swapfile bs=1M count=2048
  chmod 600 /swapfile
  mkswap /swapfile >/dev/null
  swapon /swapfile
  grep -q '^/swapfile' /etc/fstab || echo '/swapfile none swap sw 0 0' >> /etc/fstab
  sysctl -q vm.swappiness=10
  grep -q '^vm.swappiness' /etc/sysctl.conf || echo 'vm.swappiness=10' >> /etc/sysctl.conf
fi

# ---------------------------------------------------------------- base packages + Docker
say "Installing base packages"
export DEBIAN_FRONTEND=noninteractive
apt-get update -qq
apt-get install -y -qq ca-certificates curl git openssl cron >/dev/null

if ! command -v docker >/dev/null 2>&1; then
  say "Installing Docker"
  curl -fsSL https://get.docker.com | sh
fi
systemctl enable --now docker >/dev/null
docker compose version >/dev/null

# ---------------------------------------------------------------- .env with generated secrets
if [ ! -f .env ]; then
  say "Creating .env with generated secrets"
  cp deploy/vps/env.example .env
  chmod 600 .env

  rand_hex() { openssl rand -hex "$1"; }
  set_env() {  # set_env KEY VALUE: replace the KEY= line verbatim (no escaping needed)
    local key="$1" value="$2" tmp line
    tmp="$(mktemp)"
    while IFS= read -r line || [ -n "$line" ]; do
      if [[ "$line" == "$key="* ]]; then
        printf '%s=%s\n' "$key" "$value"
      else
        printf '%s\n' "$line"
      fi
    done < .env > "$tmp"
    cat "$tmp" > .env
    rm -f "$tmp"
  }

  public_ip="$(curl -4 -fsS --max-time 10 https://api.ipify.org || true)"
  default_domain=""
  [ -n "$public_ip" ] && default_domain="${public_ip//./-}.sslip.io"

  read -rp "Domain (Enter = ${default_domain:-none}): " domain || true
  domain="${domain:-$default_domain}"
  [ -n "$domain" ] || { echo "A domain is required." >&2; exit 1; }

  owner_email=""
  while [[ ! "$owner_email" =~ ^[^@[:space:]]+@[^@[:space:]]+\.[^@[:space:]]+$ ]]; do
    read -rp "Owner (superuser) login email: " owner_email
  done
  owner_password="$(openssl rand -base64 24 | tr -dc 'A-Za-z0-9' | head -c 20)"

  read -rp "Manual payment instructions (Enter = set later): " pay_text || true
  pay_text="$(printf '%s' "${pay_text:-}" | tr -d '\\"')"  # value is written inside double quotes

  set_env DOMAIN "$domain"
  set_env APP_SECRET_KEY "$(rand_hex 32)"
  set_env APP_ENCRYPTION_KEY "$(openssl rand -base64 32 | tr '+/' '-_')"
  set_env POSTGRES_PASSWORD "$(rand_hex 24)"
  set_env REDIS_PASSWORD "$(rand_hex 24)"
  set_env FIRST_OWNER_EMAIL "$owner_email"
  set_env FIRST_OWNER_PASSWORD "$owner_password"
  set_env MANUAL_PAYMENT_INSTRUCTIONS "\"$pay_text\""

  cat > "$ROOT/.owner-credentials" <<EOF
URL:      https://$domain
Email:    $owner_email
Password: $owner_password
EOF
  chmod 600 "$ROOT/.owner-credentials"
fi

# ---------------------------------------------------------------- daily database backup
chmod +x deploy/vps/*.sh
cron_line="30 2 * * * root bash $ROOT/deploy/vps/backup.sh >> /var/log/karyawan-backup.log 2>&1"
if [ ! -f /etc/cron.d/karyawan-ai ] || ! grep -qF "$ROOT/deploy/vps/backup.sh" /etc/cron.d/karyawan-ai; then
  say "Scheduling daily database backup (02:30)"
  echo "$cron_line" > /etc/cron.d/karyawan-ai
  chmod 644 /etc/cron.d/karyawan-ai
fi

# ---------------------------------------------------------------- deploy
bash deploy/vps/deploy.sh --no-pull

if [ -f "$ROOT/.owner-credentials" ]; then
  say "Owner login (also saved in $ROOT/.owner-credentials; delete it after you sign in)"
  cat "$ROOT/.owner-credentials"
fi
echo
echo "Next: add an AI key (OPENAI_API_KEY=...) with 'nano .env', then: bash deploy/vps/deploy.sh"
