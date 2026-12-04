# Deploy: Vercel frontend + backend on your own hosting

Use this when the backend runs on a VPS/own server with Docker and the frontend runs on
Vercel. The backend compose stack includes PostgreSQL, Redis, API, Celery worker, beat,
and an optional Caddy reverse proxy with automatic HTTPS.

## 1. Prerequisites

On the server:

- Docker Engine + Docker Compose plugin
- Ports `80` and `443` open (Caddy) or an existing Nginx/Traefik reverse proxy
- A DNS record for the API, e.g. `api.example.com → <server-ip>`
- At least 2 GB RAM (4 GB recommended for builds and media/FFmpeg)
- Disk space for PostgreSQL and `/app/data/media`

Do not use the local `.env` from your Windows machine. Create a fresh production `.env`
on the server.

## 2. Upload and configure

```bash
sudo mkdir -p /opt/karyawan-ai
sudo chown "$USER":"$USER" /opt/karyawan-ai
git clone <your-repository-url> /opt/karyawan-ai
cd /opt/karyawan-ai
cp .env.production.example .env
```

Edit `.env`:

```bash
nano .env
```

Required values:

- `API_DOMAIN=api.example.com`
- `APP_BASE_URL=https://api.example.com`
- `APP_FRONTEND_URL=https://your-app.vercel.app`
- `APP_CORS_ORIGINS=https://your-app.vercel.app`
- `APP_SECRET_KEY` — long random string
- `APP_ENCRYPTION_KEY` — Fernet key
- `POSTGRES_PASSWORD` — 32+ URL-safe characters
- `REDIS_PASSWORD` — 32+ URL-safe characters
- `FIRST_OWNER_EMAIL` / `FIRST_OWNER_PASSWORD` — real login, strong password

Generate secrets:

```bash
openssl rand -base64 48
python3 -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
```

Use URL-safe passwords for `POSTGRES_PASSWORD` and `REDIS_PASSWORD` because they are
embedded in connection URLs. Avoid `@`, `:`, `/`, and spaces.

## 3. Start the backend

### Option A — bundled Caddy (automatic TLS)

Make sure nothing else uses ports 80/443, then:

```bash
docker compose -f docker-compose.prod.yml --profile caddy up -d --build
```

Caddy obtains a certificate for `API_DOMAIN` automatically.

### Option B — existing Nginx/Traefik

Run without Caddy:

```bash
docker compose -f docker-compose.prod.yml up -d --build
```

The API is bound to `127.0.0.1:8000`; proxy your existing HTTPS endpoint to
`http://127.0.0.1:8000`. Ensure upload limits are high enough for media and pass
`Host`, `X-Real-IP`, `X-Forwarded-For`, and `X-Forwarded-Proto` headers.

Example Nginx location:

```nginx
location / {
    proxy_pass http://127.0.0.1:8000;
    proxy_set_header Host $host;
    proxy_set_header X-Real-IP $remote_addr;
    proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
    proxy_set_header X-Forwarded-Proto $scheme;
    client_max_body_size 50m;
}
```

## 4. Verify the backend

```bash
docker compose -f docker-compose.prod.yml ps
docker compose -f docker-compose.prod.yml logs -f api
curl https://api.example.com/health
```

Expected: health returns `status: ok`, API logs show
`Application startup complete`, and migrations ran through `alembic upgrade head`.

Check the public docs page:

```text
https://api.example.com/docs
```

## 5. Deploy the frontend to Vercel

1. Sign in at <https://vercel.com> with your real account. The local placeholder
   `owner@example.com` cannot receive login codes.
2. **Add New → Project → Import** the repository.
3. Set **Root Directory** to `frontend`.
4. Add the production environment variable:

```text
NEXT_PUBLIC_API_URL=https://api.example.com/api/v1
```

5. Deploy.
6. Copy the Vercel production domain into the server `.env`:

```dotenv
APP_FRONTEND_URL=https://your-app.vercel.app
APP_CORS_ORIGINS=https://your-app.vercel.app
```

7. Recreate the API, worker, and beat so the new environment is loaded:

```bash
docker compose -f docker-compose.prod.yml up -d --force-recreate api worker beat
```

8. Open the Vercel app and log in with `FIRST_OWNER_EMAIL` / `FIRST_OWNER_PASSWORD`.

`NEXT_PUBLIC_API_URL` is compiled into the frontend. If the API domain changes, update it
in Vercel and redeploy the frontend.

## 6. OAuth callbacks

Update each provider console to use the public API domain:

```text
https://api.example.com/api/v1/integrations/youtube/callback
https://api.example.com/api/v1/integrations/meta/callback
https://api.example.com/api/v1/integrations/tiktok/callback
https://api.example.com/api/v1/integrations/x/callback
https://api.example.com/api/v1/integrations/pinterest/callback
```

Then set the client IDs/secrets in `.env` and recreate the API.

## 7. Operations

Logs:

```bash
docker compose -f docker-compose.prod.yml logs -f api worker beat
```

Restart after env changes:

```bash
docker compose -f docker-compose.prod.yml up -d --force-recreate api worker beat
```

Deploy an update:

```bash
git pull
docker compose -f docker-compose.prod.yml up -d --build
```

PostgreSQL backup:

```bash
docker compose -f docker-compose.prod.yml exec -T postgres \
  pg_dump -U karyawan karyawan | gzip > "karyawan-$(date +%F).sql.gz"
```

Media backup:

```bash
docker run --rm -v karyawan-ai-prod_media_data:/media -v "$PWD":/backup \
  alpine tar czf /backup/media-$(date +%F).tar.gz -C /media .
```

Volume names may vary; confirm with `docker volume ls`.

## 8. Production checklist

- [ ] `APP_ENV=production`, `APP_DEBUG=false`
- [ ] strong owner password; change it after first login
- [ ] `APP_CORS_ORIGINS` is exactly the Vercel production domain
- [ ] HTTPS works and HTTP redirects to HTTPS
- [ ] `/health` and `/docs` reachable
- [ ] PostgreSQL and media volume backups scheduled
- [ ] upload limits configured in the reverse proxy
- [ ] worker and beat are running if autonomy/scheduling is enabled
- [ ] provider OAuth callbacks use the public API domain
- [ ] firewall exposes only 22/80/443 (and not PostgreSQL/Redis/8000)

## Notes

- Local media storage is the only supported driver in this build. The named
  `media_data` volume is shared by API and worker, so both see the same files.
- Disabling the `caddy` profile leaves ports 80/443 to your existing web server.
- Vercel preview deployments have different origins; add each preview origin to
  `APP_CORS_ORIGINS` or use the production domain for testing.
- Frontend tokens are stored in `localStorage`; see `docs/SECURITY.md` for the
  hardening backlog.
