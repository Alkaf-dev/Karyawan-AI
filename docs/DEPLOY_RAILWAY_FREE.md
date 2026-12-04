# Deploy backend on Railway Free (SQLite, no VPS)

This is the lowest-friction path when you only have cPanel shared hosting and no VPS.
It runs one API service with SQLite on a Railway volume, while cPanel serves the static
frontend.

## What works and what does not

Works:

- Login, dashboard, businesses, agents, tasks, approvals, research, content
- AI providers configured through environment variables or the UI
- Manual task execution (synchronous)
- Local media storage on the Railway volume
- FFmpeg is included in the backend Docker image

Limits on the Railway Free plan:

- Service sleeps after a few minutes idle; the next request takes time to wake it
- 0.5 GB RAM, 1 vCPU, 0.5 GB volume, 1 project / 3 services
- `$1` usage credit per month; new accounts also get a 30-day trial with `$5`
- No custom domain after the trial; use the generated `*.up.railway.app` domain
- No Redis/Celery worker/beat; scheduled autonomy does not run
- No backups; 0.5 GB is shared by SQLite and media
- Free plan is for demos/hobby use, not production

For always-on service, a custom domain, PostgreSQL, Redis, and background workers, use
the Railway Hobby plan (`$5/month` minimum) or a VPS later. The app can be migrated from
SQLite to PostgreSQL when needed.

## 1. Create the Railway service

1. Sign up/log in at <https://railway.com>.
2. **New Project → Deploy from GitHub repo**.
3. Select this repository.
4. In the service settings:
   - **Root Directory:** `backend`
   - **Builder:** Dockerfile (the `backend/Dockerfile` is detected)
   - **Healthcheck Path:** `/health`
5. Add a **Volume**:
   - Mount path: `/app/data`

The volume stores `karyawan.db` and `/app/data/media`.

## 2. Set the start command

Railway **Settings → Deploy → Custom Start Command**:

```bash
sh -c "alembic upgrade head && uvicorn app.main:app --host 0.0.0.0 --port $PORT"
```

This runs migrations before the API starts. The Dockerfile already listens on `$PORT`.

## 3. Set variables

Add these in **Variables**:

```dotenv
APP_ENV=production
APP_DEBUG=false
APP_SECRET_KEY=<long-random-string>
APP_ENCRYPTION_KEY=<fernet-key>
APP_FRONTEND_URL=https://app.example.com
APP_CORS_ORIGINS=https://app.example.com
FIRST_OWNER_EMAIL=<your-email>
FIRST_OWNER_PASSWORD=<strong-password>
FIRST_OWNER_NAME=<your-name>
CELERY_TASK_ALWAYS_EAGER=true
AUTONOMY_ENABLED=false
STORAGE_LOCAL_DIR=/app/data/media
APP_RATE_LIMIT_PER_MINUTE=120
APP_LOG_LEVEL=INFO
```

Important:

- **Do not set `DATABASE_URL`.** Empty/absent means SQLite at `/app/data/karyawan.db`.
- **Do not set `REDIS_URL`.** Manual tasks run synchronously; no broker is needed.
- Do not set `CELERY_TASK_ALWAYS_EAGER=false`; there is no worker on this plan.
- Generate the Fernet key locally:
  ```bash
  python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
  ```
- Add provider keys later if needed:
  `OPENAI_API_KEY`, `ANTHROPIC_API_KEY`, `GOOGLE_GEMINI_API_KEY`, etc.

## 4. Generate the public API domain

In **Settings → Networking → Public Networking**, generate a Railway domain, for example:

```text
https://karyawan-api-production.up.railway.app
```

Set:

```dotenv
APP_BASE_URL=https://karyawan-api-production.up.railway.app
```

Redeploy/restart after adding it. Health check:

```bash
curl https://karyawan-api-production.up.railway.app/health
curl https://karyawan-api-production.up.railway.app/docs
```

## 5. Deploy the frontend to cPanel

Build the static frontend against the Railway API:

```powershell
cd frontend
$env:NEXT_PUBLIC_API_URL = "https://karyawan-api-production.up.railway.app/api/v1"
npm run build:static
```

Upload the contents of `frontend/out/` to your cPanel document root. See
[Deploy frontend to cPanel](DEPLOY_CPANEL_FRONTEND.md).

Set `APP_FRONTEND_URL` and `APP_CORS_ORIGINS` to the exact cPanel origin, for example:

```dotenv
APP_FRONTEND_URL=https://app.example.com
APP_CORS_ORIGINS=https://app.example.com
```

Redeploy the API after changing CORS. Then open the cPanel site and log in.

## 6. Verify

1. `/health` returns `status: ok`.
2. Login succeeds with the owner credentials.
3. Run **Command Center → executive report** (works without AI keys).
4. Add an AI key and run a content task.
5. Check that data survives a Railway restart/redeploy.

## 7. Updating the deployment

- Push to the connected Git branch, or run `railway up` from `backend` with the Railway
  CLI.
- The custom start command runs `alembic upgrade head` on each deploy.
- Back up the SQLite file before upgrades if the data matters; free Railway volumes do
  not have managed backups.

## 8. Upgrade path

When the demo is no longer enough:

1. Move to Railway Hobby or a VPS.
2. Switch from SQLite to PostgreSQL.
3. Add Redis + Celery worker + beat for scheduled publishing/autonomy.
4. Move media to object storage (not implemented yet; local volume only).
5. Add a custom API domain and update the frontend build + CORS.

The production Docker Compose stack for a VPS is in `docker-compose.prod.yml`.
