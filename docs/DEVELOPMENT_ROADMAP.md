# Development Roadmap

The delivered build follows a phase-gated plan. Each phase was implemented with real
persistence and honest failure semantics; there are no mock data paths.

## Delivered phases

| Phase | Scope | Status |
| --- | --- | --- |
| 0 | Repository audit, environment constraints, architecture decision | Complete (`docs/AUDIT.md`) |
| 1 | Backend foundation: config, DB, security, errors, rate limiting, health | Complete |
| 2 | Data model: identity, tenancy, agents, tasks, workflows, content, social, finance | Complete + initial Alembic migration |
| 3 | RBAC, bootstrap data: roles/permissions, 44-agent org chart, platform and integration registries | Complete |
| 4 | Agent runtime: LangGraph task graph, deterministic tools, task routing, logs, performance | Complete |
| 5 | Workflow engine: templates, runs, steps, approvals, resume, scheduler jobs | Complete |
| 6 | Research + content factory: projects, reports, ideas, scripts, SEO, QA, calendar, media, YouTube analytics | Complete; AI/FFmpeg paths credential-gated |
| 7 | Social + publishing: OAuth adapters, encrypted tokens, capability registry, jobs, analytics | Complete; platform approval-gated |
| 8 | Monetization + finance: ledgers, summaries, affiliates, products, sponsorships, approvals | Complete |
| 9 | AI provider layer, encrypted keys, budget enforcement, usage tracking | Complete |
| 10 | Next.js operator dashboard, seed/demo data, tests, Docker configuration, documentation | Complete |

## Verified in this build

- `python -m compileall app` and app import succeed.
- `python -m app.seeds.bootstrap` is idempotent against SQLite.
- FastAPI TestClient smoke checks succeed.
- `pytest`: 15 tests pass (auth, tenancy, bootstrap, profile update, database URL normalization,
  content QA, provider failures,
  approvals, affiliate tracking, deterministic tasks, budget gating, research gating,
  executive workflow).
- Alembic initial revision applied with no model drift.
- `npm run lint` passes with no warnings.
- `npm run build` passes; 16 routes prerender; standalone output produced.
- External integrations were not live-tested because no credentials/Docker/FFmpeg were
  available in the build environment.

## Near-term hardening (production readiness)

1. **Provider smoke suite** — run a staging test with real OpenAI/Anthropic/Gemini keys and
   verify budget accounting and fallbacks.
2. **Platform sandboxes** — validate YouTube upload, Facebook page publishing and
   Pinterest pin creation with test accounts; document scope review outcomes.
3. **Docker verification** — build/run `docker-compose.yml` on a Docker-enabled host,
   verify health checks, migrations, worker/beat and media volumes.
4. **E2E browser tests** — Playwright coverage for login, business creation, command
   center, approval decisions, content generation and publishing.
5. **Observability** — structured JSON logs, metrics endpoint, Celery queue dashboards,
   error tracking integration.
6. **Security headers** — CSP/HSTS at the proxy; consider HttpOnly cookie auth with CSRF.
7. **Database** — enable pgvector indexing for agent memory; tune indexes for analytics.

## Product expansion backlog

| Area | Opportunity |
| --- | --- |
| Research | More source providers, citation quality scoring, scheduled competitor monitoring |
| Content | Long-form/video pipeline depth, brand asset library, variant testing |
| Social | Comments/webhooks, native scheduling where APIs allow, approval workflows per team |
| Monetization | Stripe/payment integrations, affiliate network APIs, sponsorship CRM |
| Finance | Invoicing, tax categories, multi-currency FX normalization, cohort revenue |
| Agents | Semantic memory retrieval, agent-to-agent negotiation protocols, skill marketplace |
| Autonomy | Policy editor UI, simulation mode, gradual autonomy levels by action type |
| Platform | Multi-tenant org hierarchy, SSO/OIDC, audit export, localization |

## Autonomy safety roadmap

Autonomy should expand only with evidence:

1. Start in **suggest-only** mode; all external actions require approval.
2. Add per-action policy allowlists after repeated successful approvals.
3. Introduce cost and risk thresholds backed by measured outcomes.
4. Never allow agents to modify security settings, delete data, or sign commitments.
5. Keep an immutable audit trail and a kill switch (`AUTONOMY_ENABLED` and per-business
   policy).

## Definition of done for future work

- Real API calls only; no fabricated success paths.
- Tests cover failure modes (missing credentials, budget exceeded, platform errors).
- Migrations included for schema changes.
- Frontend types match API response shapes.
- Docs updated for new env vars/integrations.
- Approval/budget rules reviewed for any new external action.
