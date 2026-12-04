# Phase 0 — Repository Audit Report

Date: 2026-12-01
Repository: `C:\project\karyawan-ai`
Auditor: opencode (Principal AI Engineer)

## 1. Findings

| Item | Result |
| --- | --- |
| Repository contents | **Empty** (0 files before scaffold, no `.git`) |
| Existing technology stack | None |
| Existing dependencies | None |
| Existing functionality | None |
| Reusable components | None |
| Existing deployment configuration | None |
| Existing bugs / security issues | None (nothing to audit) |
| Git history | None — initialized fresh during Phase 0 |

The project is a **greenfield build**. No existing functionality exists to preserve,
so no destructive changes were necessary.

## 2. Local Environment Constraints

| Tool | Version / Status |
| --- | --- |
| OS | Windows (PowerShell 5.1) |
| Node.js | v24.19.0 |
| npm | 11.17.0 |
| Python | 3.12.10 |
| Git | 2.55.0 |
| Docker | **Not installed** on this machine |
| Redis | Not running locally (assumed absent) |
| FFmpeg | Checked at runtime; media pipeline reports `not_configured` when missing |

Implications:

- The full production topology (PostgreSQL + Redis + Celery + Docker) is configured
  in `docker-compose.yml` for environments that have Docker.
- For local development on this machine, the backend supports a **SQLite fallback**
  (`DATABASE_URL` unset) so APIs/tests are runnable immediately. PostgreSQL remains
  the documented production database.
- Celery workers require Redis. Where Redis is unavailable, the API exposes
  synchronous "execute now" paths so the business logic and tests still work, while
  scheduled autonomy requires Redis workers in production.
- FFmpeg-dependent steps (video assembly) fail with an explicit
  `MediaToolNotConfigured` error rather than fabricating output.

## 3. Architecture Recommendation

Adopt the requested architecture:

- **Frontend:** Next.js 16 (App Router) + TypeScript + Tailwind + TanStack Query + Recharts.
- **Backend:** FastAPI + SQLAlchemy 2 + Alembic + Pydantic v2.
- **Orchestration:** LangGraph state machines per task, provider-agnostic LLM layer.
- **Queue:** Celery + Redis (beat schedule) with honest `not_configured` behaviour when absent.
- **DB:** PostgreSQL 16 + pgvector in production; SQLite-compatible models for tests/dev.
- **Media:** FFmpeg + provider image/TTS generation; local filesystem storage driver.
  S3 fields are reserved and the S3 driver is not implemented in this build.
- **Security:** JWT auth, Argon2 password hashing, Fernet-encrypted integration tokens,
  per-business RBAC scoping, audit logs, rate limiting.

## 4. Monorepo Layout

```
karyawan-ai/
  backend/            FastAPI application, agents, integrations, workers, tests
  frontend/           Next.js business operating dashboard
  docs/               architecture, schema, security, integration and ops docs
  docker-compose.yml  full stack (Postgres, Redis, API, worker, beat, web)
  .env.example        all supported environment variables
```

## 5. Initial Technical Risks

1. **External platform approvals** — YouTube upload, TikTok Content Posting, Meta
   publishing, X and Pinterest posting all require developer apps, approved scopes
   and (for TikTok) audit approval. Adapters are implemented against official
   endpoints and report `awaiting_credentials` / `awaiting_platform_approval`
   truthfully; no simulated success is permitted.
2. **AI provider keys** — no keys are present. All AI-dependent execution fails
   with a clear `ProviderNotConfigured` error and is recorded; deterministic
   internal operations (budget checks, finance math, analytics aggregation) work
   without providers.
3. **No Docker/Redis/Postgres locally** — production runbooks documented; local
   dev uses SQLite + synchronous execution + eager Celery mode.
4. **Autonomy vs. safety** — all Level 3 actions (spend, publish where not
   policy-enabled, delete, commitments) are gated by approval checks and budgets.
5. **AI content policy risk** — platform rules against mass-produced low-value AI
   content are encoded in the policy registry and QA checks; monetization is never
   promised, only tracked against live-read requirements documentation.

## 6. Decision

Proceed with phased implementation. No blockers. Docker absence is documented, not
worked around with fake infrastructure.
