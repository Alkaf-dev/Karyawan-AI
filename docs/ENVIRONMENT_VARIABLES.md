# Environment Variables

The backend reads configuration from process environment variables plus `.env` files at
the repository root and in `backend/`; process environment variables take precedence.
`.env.example` documents every supported variable. The frontend only exposes
`NEXT_PUBLIC_*` variables to the browser.

> Never commit real secrets. Keep `.env` out of version control.

## Core application

| Variable | Default | Description |
| --- | --- | --- |
| `APP_NAME` | `Karyawan AI` | Display name used in API metadata |
| `APP_ENV` | `development` | `development`, `staging`, `production` |
| `APP_DEBUG` | `true` | Enables debug behavior; set `false` in production |
| `APP_SECRET_KEY` | insecure dev value | JWT signing secret; set a long random value |
| `APP_ENCRYPTION_KEY` | empty | Fernet key for provider keys and OAuth tokens |
| `APP_CORS_ORIGINS` | `http://localhost:3000` | Comma-separated exact frontend origins |
| `APP_BASE_URL` | `http://localhost:8000` | Public API base; used for OAuth callbacks and public media URLs |
| `APP_FRONTEND_URL` | `http://localhost:3000` | Frontend base used for OAuth result redirects |
| `APP_RATE_LIMIT_PER_MINUTE` | `120` | Per-client request limit |
| `APP_LOG_LEVEL` | `INFO` | Python log level |
| `ACCESS_TOKEN_EXPIRE_MINUTES` | `720` | Access token lifetime (12 hours) |
| `REFRESH_TOKEN_EXPIRE_DAYS` | `7` | Refresh token lifetime |

Generate an encryption key:

```bash
python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
```

## Database

| Variable | Default | Description |
| --- | --- | --- |
| `DATABASE_URL` | empty → SQLite | SQLAlchemy URL; empty uses `backend/data/karyawan.db` |
| `SQL_ECHO` | `false` | Log SQL statements |

Examples:

```dotenv
# PostgreSQL (production)
DATABASE_URL=postgresql+psycopg://karyawan:karyawan@localhost:5432/karyawan

# SQLite quickstart
DATABASE_URL=
```

## Queue and autonomy

| Variable | Default | Description |
| --- | --- | --- |
| `REDIS_URL` | `redis://localhost:6379/0` | Celery broker/result backend |
| `CELERY_TASK_ALWAYS_EAGER` | `false` | Execute tasks synchronously (local/testing) |
| `AUTONOMY_ENABLED` | `false` | Master switch for scheduled autonomous operations |

Scheduled autonomy requires a running worker and beat, plus `AUTONOMY_ENABLED=true` and
eligible business policy.

## Bootstrap owner

| Variable | Default | Description |
| --- | --- | --- |
| `FIRST_OWNER_EMAIL` | `owner@example.com` | First owner account email |
| `FIRST_OWNER_PASSWORD` | `ChangeMe123!` | First owner password; change before exposure |
| `FIRST_OWNER_NAME` | `Business Owner` | Display name |

Bootstrap is idempotent and runs at API startup (and via `python -m app.seeds.bootstrap`).

## AI providers

| Variable | Default | Description |
| --- | --- | --- |
| `OPENAI_API_KEY` | empty | OpenAI API key |
| `OPENAI_BASE_URL` | `https://api.openai.com/v1` | OpenAI-compatible base URL |
| `ANTHROPIC_API_KEY` | empty | Anthropic API key |
| `GOOGLE_GEMINI_API_KEY` | empty | Gemini API key |
| `DEFAULT_LLM_PROVIDER` | `openai` | Fallback provider |
| `DEFAULT_LLM_MODEL` | `gpt-4o-mini` | Fallback model |
| `STRATEGY_LLM_MODEL` | `gpt-4o` | Strategy-quality model |
| `CHEAP_LLM_MODEL` | `gpt-4o-mini` | Low-cost model |
| `IMAGE_PROVIDER` | `openai` | Image generation provider |
| `IMAGE_MODEL` | `gpt-image-1` | Image model |
| `TTS_PROVIDER` | `openai` | Text-to-speech provider |
| `TTS_MODEL` | `gpt-4o-mini-tts` | TTS model |
| `VIDEO_PROVIDER` | empty | Optional video generation provider |

Provider keys can also be stored encrypted via the superuser API
(`PUT /ai/providers/{key}/key`). Environment keys take precedence in status reporting.

## Media and storage

| Variable | Default | Description |
| --- | --- | --- |
| `FFMPEG_BINARY` | `ffmpeg` | FFmpeg executable name/path |
| `STORAGE_BACKEND` | `local` | `local` supported; `s3` reserved (fails explicitly) |
| `STORAGE_LOCAL_DIR` | `./data/media` | Local media directory |
| `S3_ENDPOINT` | empty | Reserved for a future S3 driver |
| `S3_BUCKET` | empty | Reserved for a future S3 driver |
| `S3_ACCESS_KEY` | empty | Reserved for a future S3 driver |
| `S3_SECRET_KEY` | empty | Reserved for a future S3 driver |
| `S3_REGION` | empty | Reserved for a future S3 driver |

`APP_BASE_URL` is used to build public media URLs. For platforms that fetch remote
media, `APP_BASE_URL` must be publicly reachable and `/media` must serve generated assets.
No separate public-media variable exists in this build.

## YouTube

| Variable | Description |
| --- | --- |
| `YOUTUBE_CLIENT_ID` | Google OAuth client id |
| `YOUTUBE_CLIENT_SECRET` | Google OAuth client secret |
| `YOUTUBE_REDIRECT_URI` | `…/api/v1/integrations/youtube/callback` |

## Meta (Facebook + Instagram)

| Variable | Description |
| --- | --- |
| `META_APP_ID` | Meta app id |
| `META_APP_SECRET` | Meta app secret |
| `META_REDIRECT_URI` | `…/api/v1/integrations/meta/callback` |
| `META_GRAPH_VERSION` | Graph API version, default `v21.0` |

## TikTok

| Variable | Description |
| --- | --- |
| `TIKTOK_CLIENT_KEY` | TikTok client key |
| `TIKTOK_CLIENT_SECRET` | TikTok client secret |
| `TIKTOK_REDIRECT_URI` | `…/api/v1/integrations/tiktok/callback` |

## X

| Variable | Description |
| --- | --- |
| `X_CLIENT_ID` | X OAuth2 client id |
| `X_CLIENT_SECRET` | X OAuth2 client secret |
| `X_REDIRECT_URI` | `…/api/v1/integrations/x/callback` |

## Pinterest

| Variable | Description |
| --- | --- |
| `PINTEREST_CLIENT_ID` | Pinterest app id |
| `PINTEREST_CLIENT_SECRET` | Pinterest app secret |
| `PINTEREST_REDIRECT_URI` | `…/api/v1/integrations/pinterest/callback` |

## Web research

| Variable | Default | Description |
| --- | --- | --- |
| `WEB_SEARCH_PROVIDER` | empty | `tavily`, `serper`, or `none` |
| `WEB_SEARCH_API_KEY` | empty | Provider API key |

Without these, research reports explicitly mark assumptions and lower confidence.

## Frontend

| Variable | Default | Description |
| --- | --- | --- |
| `NEXT_PUBLIC_API_URL` | `http://localhost:8000/api/v1` | Browser-visible API base, including `/api/v1` |

Set in `frontend/.env.local` for development. It is baked into the Next.js build; rebuild
the web image/container when changing it. Server-side rendering of dashboard pages does
not require API access because pages load data client-side.

## Precedence and safety

1. Process environment variables override `.env` file values.
2. The backend loads `.env` from the repository root and `backend/`; keep one canonical
   file per environment to avoid confusion.
3. Production should inject secrets through the orchestrator/secret manager rather than
   committing `.env`.
4. Changing `APP_SECRET_KEY` invalidates all JWTs. Changing `APP_ENCRYPTION_KEY` without
   re-encrypting secrets makes stored provider/OAuth credentials unreadable.
