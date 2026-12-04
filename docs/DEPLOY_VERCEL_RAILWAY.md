# Deploy: Vercel (frontend) + Railway (backend)

This guide deploys the Next.js app to Vercel and the FastAPI API to Railway. Vercel
cannot run the FastAPI/Celery backend, and the API needs PostgreSQL. Redis/worker/beat
are optional for manual operation but required for scheduled autonomy.

> The deployment itself requires your own Vercel and Railway accounts. This repository
> was prepared and verified locally; the cloud steps below were not executed here because
> no accounts/tokens were available.

## Topology

```
Browser
  │
  ├── https://<project>.vercel.app     → Next.js frontend (Vercel)
  └── https://<api>.up.railway.app     → FastAPI (Railway)
                                           ├── PostgreSQL
                                           ├── Redis (optional for manual use)
                                           └── media volume /app/data/media
```

Set the Vercel production domain in the backend CORS and frontend URL variables.

## 1. Backend on Railway

1. Push this repository to GitHub.
2. In Railway: **New Project → Deploy from GitHub repo**.
3. Open the API service settings:
   - **Root Directory:** `backend`
   - **Builder:** Dockerfile (`backend/Dockerfile` when root is the repo)
   - **Healthcheck Path:** `/health`
   - **Custom Start Command:**
     ```bash
     sh -c "alembic upgrade head && uvicorn app.main:app --host 0.0.0.0 --port $PORT"
     ```
4. Add **PostgreSQL** and **Redis** services to the project.
5. Add these variables to the API service:

| Variable | Value |
| --- | --- |
| `APP_ENV` | `production` |
| `APP_DEBUG` | `false` |
| `APP_SECRET_KEY` | long random string |
| `APP_ENCRYPTION_KEY` | generated Fernet key |
| `DATABASE_URL` | `${{Postgres.DATABASE_URL}}` |
| `REDIS_URL` | `${{Redis.REDIS_URL}}` |
| `APP_BASE_URL` | `https://<api>.up.railway.app` |
| `APP_FRONTEND_URL` | `https://<project>.vercel.app` |
| `APP_CORS_ORIGINS` | `https://<project>.vercel.app` |
| `FIRST_OWNER_EMAIL` | your login email |
| `FIRST_OWNER_PASSWORD` | strong password |
| `FIRST_OWNER_NAME` | your name |
| `STORAGE_LOCAL_DIR` | `/app/data/media` |
| `CELERY_TASK_ALWAYS_EAGER` | `false` |
| `AUTONOMY_ENABLED` | `false` until configured |
| `OPENAI_API_KEY` | optional, or set later in the UI |

The backend normalizes managed `postgres://` / `postgresql://` URLs to the installed
`psycopg` driver automatically.

Generate the encryption key locally:

```bash
python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
```

6. Attach a Railway volume to the API service mounted at `/app/data/media`.
7. Deploy. Check the public API:
   - `https://<api>.up.railway.app/health`
   - `https://<api>.up.railway.app/docs`
8. The API creates the first owner on startup and applies migrations through the start
   command.

### Optional: worker and beat

Create two more services from the same repository/root (`backend`) with the same database,
Redis and provider variables.

| Service | Start command |
| --- | --- |
| worker | `celery -A app.workers.celery_app.celery_app worker --loglevel=info` |
| beat | `celery -A app.workers.celery_app.celery_app beat --loglevel=info` |

Add **only one** beat service. Set `CELERY_TASK_ALWAYS_EAGER=false`.

Railway volumes are not shared across separate services. This build only supports local
media storage, so media-heavy tasks should run in the API service (manual execution
works synchronously). Worker/beat add scheduled publishing and autonomous ticks; add
shared object storage before relying on them for media generation.

## 2. Frontend on Vercel

1. Sign in at <https://vercel.com> with your real email or GitHub account. Do not use the
   local placeholder `owner@example.com`.
2. **Add New → Project → Import** the GitHub repository.
3. Configure the project:
   - **Root Directory:** `frontend`
   - **Framework Preset:** Next.js
   - **Build Command:** `npm run build`
   - **Output Directory:** leave default (`.next`)
4. Add the production environment variable:

| Variable | Value |
| --- | --- |
| `NEXT_PUBLIC_API_URL` | `https://<api>.up.railway.app/api/v1` |

5. Deploy.
6. Copy the production domain (`https://<project>.vercel.app`) back into Railway:
   - `APP_FRONTEND_URL`
   - `APP_CORS_ORIGINS`
7. Redeploy/restart the Railway API after changing CORS.
8. Open the Vercel app and log in with `FIRST_OWNER_EMAIL` / `FIRST_OWNER_PASSWORD`.

`NEXT_PUBLIC_API_URL` is baked at build time. If the backend URL changes, update the
Vercel environment variable and redeploy the frontend.

### CLI alternative

```bash
cd frontend
npx vercel login
npx vercel link
npx vercel env add NEXT_PUBLIC_API_URL production
npx vercel --prod
```

## 3. OAuth callbacks

After both domains are live, update provider redirect URIs:

| Provider | Redirect URI |
| --- | --- |
| YouTube | `https://<api>/api/v1/integrations/youtube/callback` |
| Meta | `https://<api>/api/v1/integrations/meta/callback` |
| TikTok | `https://<api>/api/v1/integrations/tiktok/callback` |
| X | `https://<api>/api/v1/integrations/x/callback` |
| Pinterest | `https://<api>/api/v1/integrations/pinterest/callback` |

Set the matching client IDs/secrets in Railway, then restart the API.

## 4. Verification

```bash
curl https://<api>.up.railway.app/health
```

In the UI:

1. Log in.
2. Create or select a business.
3. Set a monthly AI budget.
4. Run **Command Center → "Give me an executive report"** (deterministic, no AI key
   needed).
5. Add an AI key in **Settings → Integrations** and run a content task.
6. Check **Settings → Audit trail** and **Approvals**.

## 5. Troubleshooting

| Symptom | Cause | Fix |
| --- | --- | --- |
| API 500 on boot | migrations not running | verify custom start command includes `alembic upgrade head` |
| CORS error in browser | Vercel origin missing | set `APP_CORS_ORIGINS` and restart API |
| Login works but API calls fail | wrong `NEXT_PUBLIC_API_URL` | set it to `https://<api>/api/v1`, redeploy frontend |
| `table ... already exists` | schema created without Alembic | reset the database and run migrations first |
| Media publish rejected | URL not public | `APP_BASE_URL` must be the public API domain and `/media` reachable |
| AI 503 | no provider key | add `OPENAI_API_KEY` or use Settings → Integrations |
| No scheduled work | no worker/beat/Redis | manual execution works; add worker/beat for schedules |

## 6. Production notes

- Change the owner password immediately after first login.
- Vercel preview deployments have different domains; add each preview origin to
  `APP_CORS_ORIGINS` or test against the production domain.
- Frontend tokens are stored in `localStorage`; this is a known limitation for a hardened
  deployment (see `docs/SECURITY.md`).
- Back up Railway PostgreSQL and the media volume.
- Local media storage is the only supported driver in this build; S3 is reserved.
