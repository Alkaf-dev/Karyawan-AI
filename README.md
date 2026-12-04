# Karyawan AI — Autonomous Business Operating System

Karyawan AI is a full-stack, multi-business platform for running a workforce of AI
employees. A human owner creates a business, assigns an AI org chart, runs research and
content workflows, connects social channels, and tracks revenue. High-risk actions
(spending, publishing, outreach) remain approval-gated.

The system is built around one non-negotiable rule: **never fabricate success**. Missing
provider keys, unapproved platform scopes, unavailable tools, and absent analytics data are
reported honestly as `awaiting_credentials`, `not_configured`, or `estimated` — never as
fake numbers or simulated publishes.

## Stack

| Layer | Technology |
| --- | --- |
| Frontend | Next.js 16 (App Router, Turbopack), React 19, TypeScript, Tailwind CSS v4, TanStack Query, Recharts |
| Backend | FastAPI, SQLAlchemy 2, Pydantic v2, Alembic |
| AI orchestration | LangGraph task state machine, provider-agnostic LLM layer (OpenAI, Anthropic, Gemini) |
| Queue | Celery + Redis (worker + beat); synchronous execution fallback for local development |
| Database | PostgreSQL 16 (+ pgvector image in Docker), SQLite fallback for local dev and tests |
| Auth | JWT access/refresh tokens, Argon2 password hashing, Fernet-encrypted integration tokens |
| Media | FFmpeg / FFprobe, provider image + TTS generation, local filesystem storage |

## Repository layout

```
karyawan-ai/
  backend/            FastAPI app, agents, integrations, workers, migrations, tests
  frontend/           Next.js operator dashboard
  docs/               Architecture, schema, agent, workflow, API, security and ops docs
  docker-compose.yml  Postgres + Redis + API + worker + beat + web
  .env.example        Every supported environment variable
```

## Quickstart (local, no Docker)

Requirements: Python 3.11+ (3.12 recommended), Node.js 20+.

### 1. Backend

```powershell
cd backend
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
Copy-Item ..\.env.example ..\.env
# Edit ..\.env: for SQLite quickstart leave DATABASE_URL empty.
alembic upgrade head
python -m app.seeds.bootstrap
uvicorn app.main:app --reload --port 8000
```

On macOS/Linux use `python3 -m venv .venv`, `source .venv/bin/activate`, and
`cp ../.env.example ../.env`.

Important: `.env.example` ships with a PostgreSQL URL. For the zero-dependency SQLite
path, set `DATABASE_URL=` (blank). The database file is created at
`backend/data/karyawan.db`.

If you ever start the API before running migrations, the startup routine creates tables
without an Alembic version. A later `alembic upgrade head` then fails with
"table ... already exists". For local SQLite, stop the API, back up or delete
`backend/data/karyawan.db`, and re-run `alembic upgrade head` before starting the API.
PostgreSQL deployments should apply migrations before the first API start.

Verify:

```powershell
Invoke-RestMethod http://localhost:8000/health
```

- API docs: http://localhost:8000/docs
- Default owner (from `.env`): `owner@example.com` / `ChangeMe123!`
- The API startup routine creates tables and reconciles reference data (roles,
  departments, 44 agents, platform registry, integrations). Change the owner password
  before exposing the API.

Optional demo data (business + budget + goals + brand):

```powershell
python -m app.seeds.bootstrap --demo
```

### 2. Frontend

```powershell
cd frontend
npm install
Copy-Item .env.local.example .env.local
npm run dev
```

Open http://localhost:3000. The dashboard expects the API at
`http://localhost:8000/api/v1` (configurable through `NEXT_PUBLIC_API_URL`).

### 3. Tests and checks

```powershell
cd backend
.\.venv\Scripts\python.exe -m pytest

cd ..\frontend
npm run lint
npm run build
```

## Docker Compose

Docker is **not required for local development**, but a production-oriented topology is
provided. Docker was not available in the environment where this repository was built, so
the compose stack is delivered as configuration and not claimed as executed there.

```bash
cp .env.example .env
# Set real secrets: APP_SECRET_KEY, APP_ENCRYPTION_KEY, FIRST_OWNER_PASSWORD,
# and any provider keys. Compose overrides DATABASE_URL/REDIS_URL internally.
docker compose up --build
```

Services: `postgres` (pgvector), `redis`, `api`, `worker`, `beat`, `web`.
The API container runs `alembic upgrade head` before starting. The frontend image is
built with `NEXT_PUBLIC_API_URL`, so rebuild the `web` image if the public API URL changes.

## Making money: SaaS billing and storefront

Karyawan AI can earn money two ways, both settled only by a verified payment or an explicit
human confirmation:

- **SaaS subscriptions**: public sign-up at `/register` (14-day trial), Free/Starter/Pro plans
  that limit businesses, AI budget and the daily autopilot. Manage everything at `/billing`.
- **Digital product store**: every business can open a public store
  (`/store/?b=<business-slug>`). Paid orders automatically create a sale and an `actual`
  revenue record, and unlock the product download for the buyer.

Payments are either `manual` (free: bank transfer / static QRIS + "Confirm paid") or
`midtrans` (Snap checkout + signature-verified webhook). See
[docs/GO_LIVE.md](docs/GO_LIVE.md) for setup, automation schedules and the go-live checklist.

**Production on one VPS** (frontend + API + worker + beat + Postgres + Redis + HTTPS):
`sudo bash deploy/vps/setup.sh`. See [docs/DEPLOY_NEVALITE.md](docs/DEPLOY_NEVALITE.md).

## What works without external credentials

- Authentication, tenancy, RBAC, audit logging, notifications.
- Business creation with the full AI org chart, goals, budgets, brands, settings.
- Task and workflow lifecycle (including approvals, retries, cancellation, logs).
- Deterministic operations: budget checks, finance math, profitability, revenue and
  expense reports, executable reports, compliance/policy checklists.
- Finance ledger, projections only from recorded data, affiliate/product/sponsorship
  records, approval-gated outreach.
- Social account registry, capability reporting, post drafting, scheduling records.
- Research project scaffolding with explicit assumptions when web search is unavailable.
- Content project scaffolding; AI generation, image, TTS and rendering require providers
  or FFmpeg.

## What requires configuration

| Capability | Requirement |
| --- | --- |
| LLM research, strategy, scripts, calendars | `OPENAI_API_KEY`, `ANTHROPIC_API_KEY`, or `GOOGLE_GEMINI_API_KEY` |
| Web research | `WEB_SEARCH_PROVIDER` + `WEB_SEARCH_API_KEY` (Tavily or Serper) |
| YouTube upload / analytics | Google OAuth client + YouTube Data/Analytics scopes |
| Facebook/Instagram publishing | Meta app + review of required permissions |
| TikTok publishing | TikTok Content Posting API audit |
| X / Pinterest publishing | Developer app + approved scopes |
| Video assembly | `ffmpeg`/`ffprobe` installed or available in container |
| Public media delivery | `APP_BASE_URL` (see `docs/ENVIRONMENT_VARIABLES.md`) |
| Scheduled autonomy | Redis + Celery worker + beat, `AUTONOMY_ENABLED=true` |

## Documentation

- [Architecture](docs/ARCHITECTURE.md)
- [Database schema](docs/DATABASE_SCHEMA.md)
- [Agent system](docs/AGENT_SYSTEM.md)
- [Workflow design](docs/WORKFLOW_DESIGN.md)
- [API reference](docs/API_DOCUMENTATION.md)
- [Integration guide](docs/INTEGRATION_GUIDE.md)
- [Security model](docs/SECURITY.md)
- [Deployment guide](docs/DEPLOYMENT.md)
- [Deploy frontend to Vercel + backend on your own hosting](docs/DEPLOY_VPS_VERCEL.md)
- [Deploy frontend to cPanel as static files](docs/DEPLOY_CPANEL_FRONTEND.md)
- [Deploy backend on Railway Free without a VPS](docs/DEPLOY_RAILWAY_FREE.md)
- [Deploy frontend to Vercel + backend to Railway](docs/DEPLOY_VERCEL_RAILWAY.md)
- [Environment variables](docs/ENVIRONMENT_VARIABLES.md)
- [Development roadmap](docs/DEVELOPMENT_ROADMAP.md)
- [Project status](docs/PROJECT_STATUS.md)
- [Phase 0 audit](docs/AUDIT.md)

## Human-in-the-loop guarantees

- Level 3 actions (spend, publish, delete, outreach, external commitments) require an
  approval request unless an explicit business policy and platform capability permit it.
- AI budget policy is enforced before provider calls; monthly caps notify at 50/75/90/100%.
- Every privileged action is recorded in `audit_logs`; integration calls are recorded in
  `integration_logs`; AI calls are recorded in `ai_usage_logs`.
- Revenue is only reported from recorded ledger rows. Estimates and projections are
  labelled and excluded from "actual" totals.
