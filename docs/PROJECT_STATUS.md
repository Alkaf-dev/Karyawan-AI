# Project Status

Date: 2026-12-03
Build: Karyawan AI 0.1.0 (phases 0-11 delivered)

## Summary

The repository contains a working full-stack implementation: FastAPI backend with a
multi-tenant data model, 44-agent AI org chart, LangGraph task execution, workflow and
approval engine, research/content/social/monetization/finance domains, provider and
platform adapters, and a Next.js operator dashboard covering every major workflow.

Phase 11 adds AI Business City: a persisted isometric virtual office with 16 database
tables, a real employee projection, task commands, meetings, movement, expansion, an
append-only event log and an authenticated WebSocket stream consumed by a PixiJS canvas.
Every office view is derived from real records; procedural art is explicitly labelled as a
placeholder.

Core behavior runs locally without external credentials. AI generation, social publishing
and media rendering are implemented but honestly blocked until keys, platform approvals
and FFmpeg are configured.

## Phase 12: Go-live, billing and storefront (2026-12-04)

- Public sign-up (`/register`) with trial; Free/Starter/Pro plans enforced server-side
  (business count, AI budget ceiling, autopilot). Plans editable by superuser.
- Orders for SaaS subscriptions and public digital-product stores; manual (free) and
  Midtrans (signature-verified webhook) payment providers. Paid product orders book a
  completed sale and `actual` revenue; paid subscriptions extend the plan. Idempotent.
- Hourly beat task expires stale orders and subscriptions and sends renewal reminders;
  autopilot planning skips businesses whose owner plan excludes it.
- Production startup refuses weak `APP_SECRET_KEY`, default owner password, or Midtrans
  without keys. Production env templates enable `AUTONOMY_ENABLED`.
- Alembic head `bc856e8ea46e` (plans, subscriptions, orders). Pytest: 35 passed.
- Frontend routes: `/register`, `/billing`, `/store`, `/order`, and a *Store & orders* tab.
- Runbook: `docs/GO_LIVE.md`.

## Delivered

### Backend

- 145 OpenAPI paths / 183 operations, including the virtual-office router.
- SQLAlchemy models for identity, tenancy, agents, tasks/workflows, research, content,
  social publishing, YouTube, monetization/finance, AI cost, notifications, audit and the
  virtual office.
- Alembic head `a02d2b34e0a6` (initial `944e60506dad` plus office schema) with no drift.
- JWT auth + refresh, Argon2 hashing, Fernet-encrypted provider/OAuth secrets.
- RBAC (system roles + business membership) and scoped audit logs.
- 44 agents in 9 departments, 4 workflow templates, platform capability registry.
- LangGraph task graph with deterministic and LLM-backed paths, approval gates,
  cancellation/retry, execution logs and performance metrics.
- Budget enforcement before provider calls; 50/75/90/100% threshold notifications.
- Research reports with sources and explicit assumptions; content factory (ideas, scripts,
  SEO, QA, calendars, thumbnail/voiceover/render); YouTube sync and monetization status.
- Social OAuth adapters for YouTube, Meta (Facebook/Instagram), TikTok, X (PKCE),
  Pinterest; encrypted token storage; publishing jobs and approval-gated publishing.
- Finance ledger with actual/pending/estimated/projected statuses; affiliate tracking,
  digital products, sponsorship pipeline, outreach approvals.
- Celery app with worker/beat schedules and synchronous fallbacks for local use.
- Seed/bootstrap with roles, permissions, providers/models, integrations, platforms,
  owner, optional demo business.
- Virtual office: 16 tables, lazy idempotent office seed (15 rooms, walkable tile grid,
  objects, 120 workstations), real employee sync from assigned agents, snapshot builder,
  task/pause/move/meeting/expansion workflows, persisted event log and authenticated
  WebSocket with reconnect replay.
- Office events wired into task execution, approvals, social publishing, agent, task and
  business mutations. Event payloads are normalized to JSON-safe values.

### Frontend

Routes built and type-checked:

| Route | Features |
| --- | --- |
| `/login` | JWT login |
| `/` | Mission control metrics, business summary, activity |
| `/office` | AI Business City: PixiJS isometric office, live roster, employee/room inspectors, commands, movement, meetings, expansion, event feed |
| `/businesses` | Create/edit/switch business, budget, goals |
| `/command` | COO command console, history, auto-execute |
| `/agents` | Org chart by department, search/filter, agent detail, edit provider/model/prompt, pause/resume, create |
| `/tasks` | Tasks, execution/retry/cancel, logs; workflows and runs; scheduled jobs |
| `/approvals` | Pending/history, approve/reject with note |
| `/research` | Projects, run/rerun, reports with findings/sources/assumptions |
| `/content` | Projects, idea/script/QA/thumbnail generation, workspace, calendar |
| `/social` | Capability matrix, OAuth connect, accounts, analytics, drafts, publish |
| `/monetization` | Finance summary, revenue/expenses, affiliates, products, sponsorships |
| `/settings` | Profile/password, team members, superuser users, audit trail |
| `/settings/integrations` | Provider keys/status/test, integrations, channels, media tools, AI usage |

Shared UI primitives, toast/query/auth/business providers, API client with refresh and
error envelope handling, and an authenticated app shell with responsive navigation.
The office adds a PixiJS v8 canvas, Zustand snapshot/event store, A* pathfinding, an
authenticated WebSocket hook with replay and reconnect, and the `/office` route.

### Documentation

- `docs/VIRTUAL_OFFICE_ARCHITECTURE.md`
- `docs/OFFICE_DATABASE_SCHEMA.md`
- `docs/OFFICE_EVENT_SCHEMA.md`
- `docs/CHARACTER_ASSET_GUIDE.md`
- `docs/VIRTUAL_OFFICE_ROADMAP.md`

### Packaging

- `backend/Dockerfile` (FFmpeg + healthcheck), `frontend/Dockerfile` (Next standalone).
- `docker-compose.yml`: PostgreSQL + pgvector, Redis, API, worker, beat, web.
- Root `.env.example`, `frontend/.env.local.example`, `.dockerignore` files.
- Documentation suite in `docs/`.

## Verification results

| Check | Result |
| --- | --- |
| Backend compile/import | Pass |
| Alembic migration + drift | Pass; head `a02d2b34e0a6`, `alembic check` clean |
| Seed/bootstrap | Pass (idempotent) |
| Pytest suite | **22 passed** (7 virtual-office tests) |
| Frontend ESLint | **Pass, 0 warnings/errors** |
| Frontend production build | **Pass**, `/office` among 15 prerendered routes, standalone output |
| Office snapshot | Pass: 15 rooms, 44 employees, 946 tiles, 36 objects, 120 workstations |
| Office WebSocket | Pass: authenticated snapshot, reconnect replay, movement event received |
| Office browser smoke test | Pass: headless Chrome loaded `/office` with live snapshot and Pixi canvas |
| Docker Compose execution | **Not run** (Docker unavailable in build environment) |
| Live AI provider calls | **Not run** (no keys) |
| Live social OAuth/publishing | **Not run** (no app credentials/platform approvals) |
| Media rendering | **Not run** (FFmpeg not installed locally) |

## Known limitations

1. External integrations must be validated in provider sandboxes; the code reports real
   errors rather than simulating success.
2. TikTok public posting requires app audit; X media upload and native scheduling on some
   platforms are not implemented.
3. AI tasks, image generation and TTS require provider keys; research without web search
   returns assumption-labelled output.
4. Video assembly and duration probing require FFmpeg/FFprobe.
5. Scheduled autonomy requires Redis + worker + beat. Without them, synchronous/manual
   endpoints work but no background schedule runs.
6. Frontend tokens are stored in `localStorage`; migrate to HttpOnly cookies + CSRF for a
   hardened deployment.
7. pgvector is available in the Docker database image, but semantic memory indexing is not
   enabled yet (embedding is stored as JSON).
8. Media storage is local-filesystem only. S3 configuration fields are reserved; selecting
   `STORAGE_BACKEND=s3` fails explicitly until a driver is implemented.
9. The Docker topology has not been executed in this environment; verify it on a
   Docker-enabled host before production.
10. Emails (verification, invites, password reset) are not implemented; users are created by
    a superuser with a temporary password.
11. Multi-currency finance is stored per record; no FX normalization layer.
12. Virtual-office art is procedural placeholder art; final employee/tile/furniture assets
    are not installed and the UI states this explicitly.
13. The office event broker is process-local. Multiple API workers require a Redis-backed
    transport; reconnect replay from `office_events` still works per process.
14. Keyboard `E` contextual interaction, mobile touch gestures and workstation reassignment
    are pending. Click selection, click-to-dispatch, drag/scroll camera and WASD/arrows work.
15. Office event retention is unbounded and WebSocket replay is capped at 200 events; a
    deeper client resyncs from a fresh snapshot.
16. Live employee performance aggregates are refreshed from snapshots rather than recomputed
    from every event; no synthetic values are shown.
17. Office browser coverage is a manual/headless smoke check, not Playwright CI coverage.

## Ready for

- Local development and demos with deterministic workflows, including AI Business City.
- Staging deployments with real AI keys and social app sandboxes.
- Frontend QA and UI iteration.
- Security review, observability hardening and E2E test authoring.

## Immediate next steps

1. Configure AI provider keys and run a staging smoke test (generation + budget limits);
   verify office task events reflect real execution outcomes.
2. Register OAuth apps and validate each platform callback/publish path; verify
   `publishing.completed` is emitted only after a real publish.
3. Run `docker compose up --build` on a Docker-enabled host; verify migrations, workers,
   health checks and media volume behavior.
4. Add Playwright E2E tests for login/business/approval/publish and office flows
   (snapshot, command, move, meeting, expand, reconnect).
5. Produce and integrate final office art using `CHARACTER_ASSET_GUIDE.md`, then update the
   snapshot capability flags and remove the placeholder notice.
6. Add the Redis event transport and retention plan before scaling to multiple API workers.
7. Add CSP/HSTS at the reverse proxy; evaluate cookie-based auth.
