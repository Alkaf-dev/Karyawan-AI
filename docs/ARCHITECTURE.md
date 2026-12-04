# Architecture

## 1. System context

Karyawan AI is a multi-tenant control plane for AI-run businesses. A human owner uses a
Next.js dashboard; the FastAPI backend owns identity, tenancy, business state, agent
orchestration and integration adapters. Celery handles asynchronous and scheduled work
when Redis is available.

```
Browser (Next.js)
   │  JWT bearer, JSON
   ▼
FastAPI API  ──────────────►  PostgreSQL / SQLite
   │      │                        │
   │      │                        ├── business + agent + task state
   │      │                        ├── audit / integration / AI usage logs
   │      │                        └── finance, research, content, social records
   │      │
   │      ├── LangGraph task executor ──► LLM providers (OpenAI/Anthropic/Gemini)
   │      ├── WorkflowService ──────────► task graph + approval gates
   │      ├── AutonomyService ──────────► cron jobs, daily/weekly ticks
   │      ├── Platform adapters ────────► YouTube, Meta, TikTok, X, Pinterest
   │      └── Media pipeline ───────────► FFmpeg, image/TTS providers, storage
   │
   └── Celery worker + beat ◄──────────► Redis
```

## 2. Backend structure

```
backend/app/
  api/v1/            HTTP routers (one module per domain)
  core/              config, DB, security, deps, errors, rate limiting
  models/            SQLAlchemy ORM models
  schemas/           Pydantic request/response contracts
  services/          business logic (workflows, tasks, budgets, finance, content, …)
  agents/            LangGraph graph, state, prompts, tools
  integrations/      provider/platform HTTP adapters
  workers/           Celery app, tasks, beat schedule
  seeds/             RBAC, org chart, bootstrap reference data
  alembic/           migrations (under backend/alembic)
```

Key boundaries:

- Routers validate tenancy and delegate to services. Business-scoped routes call
  `require_business_access`; superuser checks guard system-wide user/provider admin.
- Services own transactions and audit records. Provider adapters raise explicit typed
  errors (`ProviderNotConfiguredError`, `MediaToolNotConfigured`, etc.) instead of
  returning fake payloads.
- Models use UUID primary keys and timezone-aware timestamps. SQLite and PostgreSQL are
  both supported by the same models.

## 3. Frontend structure

```
frontend/src/
  app/(app)/            authenticated dashboard routes
  app/login/            authentication screen
  components/           app shell, UI primitives, auth guard, providers
  lib/api.ts            fetch client with token refresh and error envelope parsing
  lib/types.ts          shared response types
  lib/utils.ts          formatting, tone mapping, helpers
```

Providers wrap the app with:

1. `QueryClientProvider` — server-state caching and retries.
2. `ToastProvider` — operator feedback.
3. `AuthProvider` — login/logout, `/auth/me`, token storage.
4. `BusinessProvider` — business list and active tenant selection (persisted in
   `localStorage`), rehydrated without render-time effects.

All dashboard pages are client components. Static prerendering is used; data loads after
hydration. OAuth callback parameters are read with `useSearchParams` inside a Suspense
boundary to remain compatible with static generation.

## 4. Task execution model

Each task is executed through a LangGraph state machine:

```
initialize → execute → validate → qa → approval_gate → finalize
                     ↘ fail / retry            ↘ pause (awaiting approval)
```

- **initialize** loads business, agent, policy and budget context.
- **execute** runs deterministic tools and/or provider-backed reasoning.
- **validate** checks structural correctness and required fields.
- **qa** applies quality/compliance checks for content tasks.
- **approval_gate** creates an approval request for Level 3 actions.
- **finalize** records results and performance; **fail** records error and retry state.

Deterministic task types (budget checks, finance reports, operations, compliance,
analytics review) never call an LLM. They compute from persisted data, which keeps core
operations usable without provider credentials.

## 5. Multi-tenancy and authorization

- `businesses.owner_id` and `business_members` define tenant access.
- Global system roles (`owner`, `admin`, `manager`, `editor`, `viewer`) gate feature
  areas; business membership roles (`owner`, `admin`, `manager`, `viewer`) gate tenant
  actions.
- Every business-scoped query is filtered by an accessible business id. Cross-tenant
  access returns `not_found` rather than leaking existence.
- Superusers administer users, provider keys and integration checks.

## 6. AI provider layer

- Providers are seeded (OpenAI, Anthropic, Gemini) with priority and model catalogs.
- Keys can come from environment variables or `PUT /ai/providers/{key}/key`; DB keys are
  Fernet-encrypted and never returned.
- Selection resolves the configured provider/model per agent, falling back to the default
  provider and model.
- Before any call, `BudgetService.check_can_spend` enforces the monthly AI cap. AI usage
  is recorded with tokens, latency, status and estimated cost.
- Without a key, calls fail with `ProviderNotConfiguredError` (HTTP 503) and are logged;
  UI surfaces the reason.

## 7. Approval and autonomy

- `approval_requests` are created for risky action types (`budget_override`,
  `social_publish`, `task_execution`, `content_generation`, `sponsorship_outreach`, …).
- Approving resumes the linked workflow run or task; rejecting records the decision and
  leaves the task failed/paused with the decision note.
- `AutonomyService` implements daily operations ticks, weekly executive reports,
  scheduled publishing and user-defined scheduled jobs via croniter.
- `AUTONOMY_ENABLED` is a master switch. Celery beat triggers scheduled work in
  production; without Redis the API exposes synchronous tick endpoints for manual runs.

## 8. Social publishing pipeline

1. Platform registry stores honest capabilities per platform.
2. OAuth connect creates an encrypted token record; callbacks return to the frontend.
3. Posts are drafted with target platforms; publishing creates `publishing_jobs`.
4. Publishing requires approval unless the business policy permits auto-publish *and* the
   platform adapter supports native publishing.
5. Each platform publish records `social_post_platforms` status and publishing logs.
6. Analytics are fetched from official APIs only; absent data is not synthesized.

## 9. Media and storage

- Image generation and TTS call configured providers; assets are persisted under the
  configured local media directory. S3 configuration fields are reserved; the S3 driver
  is not implemented in this build and fails explicitly if selected.
- Video assembly requires FFmpeg; missing binaries raise `MediaToolNotConfigured`.
- Public URLs require `APP_BASE_URL` for platforms that fetch media remotely.
- `/media` serves the local media directory in development.

## 10. Observability and auditability

- Request IDs are echoed in `X-Request-ID`.
- `integration_logs` record external calls and outcomes.
- `ai_usage_logs` record every provider request with cost estimates.
- `audit_logs` record privileged actions with actor, entity and details.
- `/health` reports database connectivity; provider/integration status is exposed via
  authenticated endpoints.
- Notifications are persisted per user/business and surfaced in the dashboard bell.
