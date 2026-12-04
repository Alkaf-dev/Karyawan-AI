# API Documentation

Base URL: `http://localhost:8000/api/v1` (configurable per deployment).

Interactive OpenAPI docs are served at `/docs` (Swagger UI) and `/redoc`. The full
machine-readable schema is available at `/openapi.json`.

## Authentication

Obtain tokens:

```http
POST /api/v1/auth/login
Content-Type: application/json

{"email": "owner@example.com", "password": "ChangeMe123!"}
```

Response:

```json
{
  "access_token": "…",
  "refresh_token": "…",
  "token_type": "bearer"
}
```

Send `Authorization: Bearer <access_token>` on every authenticated request. Access tokens
are short-lived (12 hours by default); refresh with:

```http
POST /api/v1/auth/refresh
{"refresh_token": "…"}
```

Other auth endpoints:

| Method | Path | Purpose |
| --- | --- | --- |
| GET | `/auth/me` | Current user with roles |
| POST | `/auth/change-password` | `{current_password, new_password}` |

## Response conventions

- JSON with snake_case fields.
- IDs are UUID strings.
- Timestamps are ISO-8601 UTC.
- Successful deletes return `{"message": "…"}` or `204` depending on the route.
- Errors use a uniform envelope:

```json
{
  "error": {
    "code": "validation_error",
    "message": "Request validation failed",
    "details": {"errors": []}
  }
}
```

Common status codes:

| Code | Meaning |
| --- | --- |
| 400 | Invalid operation |
| 401 | Missing/invalid token |
| 402 | AI budget exceeded |
| 403 | Permission denied |
| 404 | Not found or not visible to the caller |
| 409 | Conflict (duplicate email/slug/etc.) |
| 422 | Validation error |
| 429 | Rate limited |
| 503 | External provider/tool not configured |

List endpoints that accept pagination use `offset` and `limit`. Notifications also
support `limit`. Approvals accept `status_filter`.

## Endpoint map

### Users and audit

| Method | Path | Access |
| --- | --- | --- |
| GET/POST | `/users` | Superuser |
| PATCH | `/users/{user_id}` | Superuser |
| PATCH | `/users/me` | Self (name/password only; no role changes) |
| GET | `/users/roles` | Authenticated |
| GET | `/users/permissions` | Authenticated |
| GET | `/audit-logs` | Scoped; `business_id`, `action`, pagination |

### Businesses and configuration

| Method | Path | Purpose |
| --- | --- | --- |
| GET/POST | `/businesses` | List accessible businesses / create |
| GET/PATCH/DELETE | `/businesses/{id}` | Read, update, soft-delete |
| GET/POST | `/businesses/{id}/members` | Team access |
| DELETE | `/businesses/{id}/members/{member_id}` | Remove member |
| GET/POST | `/businesses/{id}/goals` | Goals |
| PATCH | `/goals/{id}` | Update goal |
| GET/PUT | `/businesses/{id}/budgets` | Monthly budgets |
| GET | `/businesses/{id}/budgets/current` | Current month |
| GET/POST | `/businesses/{id}/brands` | Brand identities |
| GET | `/businesses/{id}/settings` | Tenant settings |
| PUT | `/businesses/{id}/settings/{key}` | Upsert setting |
| POST | `/businesses/{id}/autonomy/daily-tick` | Manual operations pass |
| POST | `/businesses/{id}/autonomy/weekly-report` | Manual weekly report |

### Agents

| Method | Path | Purpose |
| --- | --- | --- |
| GET/POST | `/agents` | List/create; filters include business/department |
| GET/PATCH | `/agents/{id}` | Detail/update provider, model, prompt, status |
| POST | `/agents/{id}/pause`, `/resume` | Control |
| GET | `/agents/{id}/performance` | Metrics |
| GET | `/agents/{id}/logs` | Execution logs |
| GET/POST | `/agents/{id}/memories` | Memory |
| GET | `/agents/{id}/messages` | Agent messages |
| GET/POST | `/agents/{id}/assignments` | Business assignments |
| DELETE | `/agents/{id}/assignments/{assignment_id}` | Remove assignment |
| GET | `/departments` | Org departments |

### Tasks, workflows, approvals

| Method | Path | Purpose |
| --- | --- | --- |
| GET/POST | `/businesses/{id}/tasks` | List/create tasks |
| GET/PATCH | `/tasks/{id}` | Detail/update |
| POST | `/tasks/{id}/execute`, `/retry`, `/cancel` | Lifecycle actions |
| GET/POST | `/businesses/{id}/workflows` | List/create |
| POST | `/businesses/{id}/workflows/from-template` | Instantiate template |
| GET | `/workflows/templates` | Template catalog |
| GET | `/workflows/{id}`, `/steps`, `/runs` | Definition and runs |
| POST | `/workflows/{id}/run` | Start a run |
| GET | `/workflow-runs/{id}` | Run status |
| POST | `/workflow-runs/{id}/resume` | Resume approved run |
| GET | `/businesses/{id}/approvals?status_filter=pending` | Approval queue |
| POST | `/approvals/{id}/decide` | `{decision, note}` |
| GET/POST | `/businesses/{id}/scheduled-jobs` | Cron jobs |
| PATCH/DELETE | `/scheduled-jobs/{id}` | Update/delete |

### Research

| Method | Path | Purpose |
| --- | --- | --- |
| GET/POST | `/businesses/{id}/research/projects` | Projects |
| GET | `/research/projects/{id}` | Detail |
| POST | `/research/projects/{id}/run` | Execute research |
| GET | `/businesses/{id}/research/reports` | Reports |
| GET | `/research/reports/{id}` | Report detail |
| GET/POST | `/businesses/{id}/research/{competitors,keywords,opportunities,trends}` | Supporting records |

### Content

| Method | Path | Purpose |
| --- | --- | --- |
| GET/POST | `/businesses/{id}/content/projects` | Content projects |
| GET/PATCH | `/content/projects/{id}` | Detail/update |
| POST | `/content/projects/{id}/ideas/generate` | Generate ideas |
| POST | `/content/projects/{id}/script/generate` | Generate script |
| GET | `/content/projects/{id}/scripts` | Scripts |
| POST | `/content/projects/{id}/qa` | QA review |
| GET | `/content/projects/{id}/reviews` | Reviews |
| POST | `/content/projects/{id}/seo` | SEO metadata |
| POST | `/content/projects/{id}/thumbnail` | Thumbnail |
| POST | `/content/projects/{id}/voiceover` | TTS |
| POST | `/content/projects/{id}/render` | Video render (FFmpeg) |
| POST | `/content/projects/{id}/repurpose` | Repurpose |
| GET | `/content/projects/{id}/assets` | Assets |
| GET/POST | `/businesses/{id}/content/ideas` | Idea bank |
| GET/POST | `/businesses/{id}/content/pillars` | Pillars |
| GET/POST | `/businesses/{id}/content/calendars` | Calendars |
| POST | `/businesses/{id}/content/calendars/generate` | Generate calendar |
| GET/POST | `/content/calendars/{id}/items` | Calendar items |
| PATCH | `/content/calendar-items/{id}` | Update item |

### Social and publishing

| Method | Path | Purpose |
| --- | --- | --- |
| GET | `/social/platforms` | Capability registry |
| POST | `/businesses/{id}/social/connect/{platform_key}` | Begin OAuth |
| GET | `/businesses/{id}/social/accounts` | Accounts |
| GET/DELETE | `/social/accounts/{id}` | Detail/disconnect |
| POST | `/social/accounts/{id}/refresh` | Refresh metadata/tokens |
| POST | `/social/accounts/{id}/sync-analytics` | Sync analytics |
| GET/POST | `/businesses/{id}/social/posts` | Posts |
| GET/DELETE | `/social/posts/{id}` | Detail/delete |
| POST | `/social/posts/{id}/publish` | Approval-gated publish |
| GET | `/businesses/{id}/social/analytics` | Stored snapshots |
| POST | `/businesses/{id}/social/sync-analytics` | Sync all |
| GET | `/businesses/{id}/publishing-jobs` | Publishing queue |

### Monetization and finance

| Method | Path | Purpose |
| --- | --- | --- |
| GET/POST | `/businesses/{id}/finance/revenue` | Revenue ledger |
| GET/POST | `/businesses/{id}/finance/expenses` | Expense ledger |
| GET | `/businesses/{id}/finance/summary` | Totals and ROI |
| GET | `/businesses/{id}/finance/trend` | Period trend |
| GET/POST | `/businesses/{id}/monetization/partners` | Affiliate partners |
| GET/POST | `/businesses/{id}/monetization/links` | Affiliate links |
| POST | `/monetization/links/{id}/conversions` | Record conversion |
| GET/POST | `/businesses/{id}/monetization/products` | Digital products |
| POST | `/monetization/products/{id}/sales` | Record sale |
| GET | `/businesses/{id}/monetization/sales` | Sales list |
| GET | `/businesses/{id}/monetization/conversions` | Conversions |
| GET/POST | `/businesses/{id}/sponsorships` | Sponsorship pipeline |
| POST | `/sponsorships/{id}/request-outreach` | Create outreach approval |
| GET | `/monetization/models` | Model catalog |

### YouTube

| Method | Path | Purpose |
| --- | --- | --- |
| GET | `/businesses/{id}/youtube/channels` | Channels |
| GET | `/youtube/channels/{id}` | Detail |
| POST | `/youtube/channels/{id}/sync` | Sync channel/videos |
| GET | `/businesses/{id}/youtube/videos` | Videos |
| GET | `/youtube/videos/{id}/analytics` | Stored analytics |
| GET/POST | `/businesses/{id}/youtube/monetization` | Eligibility status |
| POST | `/youtube/channels/{id}/monetization/refresh` | Refresh requirements |
| POST | `/businesses/{id}/youtube/upload` | Upload (approval-gated) |

### AI, integrations and system

| Method | Path | Purpose |
| --- | --- | --- |
| GET | `/ai/providers`, `/ai/models` | Catalog |
| GET | `/ai/providers/status` | Configured status |
| PUT/DELETE | `/ai/providers/{key}/key` | Superuser: store/clear encrypted key |
| POST | `/ai/providers/test` | Superuser: connectivity test |
| GET | `/businesses/{id}/ai/usage` | Usage rows |
| GET | `/businesses/{id}/ai/usage/summary` | Aggregated cost |
| GET | `/integrations` | Integration statuses |
| POST | `/integrations/{key}/check` | Superuser: re-check |
| GET | `/media/capabilities` | FFmpeg/TTS/image/storage status |
| GET | `/notifications` | Recent notifications |
| GET | `/notifications/unread-count` | Count |
| POST | `/notifications/{id}/read`, `/notifications/read-all` | Mark read |
| GET | `/analytics/dashboard` | Business dashboard aggregates |
| GET | `/analytics/content-performance` | Content metrics |
| GET | `/analytics/ai-performance` | AI execution metrics |
| GET | `/health` (root, not `/api/v1`) | Liveness + DB status |

## Examples

### Create a business

```http
POST /api/v1/businesses
Authorization: Bearer …

{
  "name": "Faceless Finance Lab",
  "description": "Short-form personal finance content",
  "niche": "personal finance",
  "currency": "USD",
  "timezone": "UTC"
}
```

Business creation seeds the 44-agent org chart, workflows, budget defaults and settings.

### Command center

```http
POST /api/v1/command
{"prompt": "Give me this week's executive report", "auto_execute": true}
```

The command center classifies deterministic intents (reports, research, budget checks,
calendar generation, analytics, launch business, operations) and returns the action,
result and any created task/approval.

### Decide an approval

```http
POST /api/v1/approvals/{approval_id}/decide
{"decision": "approved", "note": "Approved for this campaign."}
```

### Store a provider key (superuser)

```http
PUT /api/v1/ai/providers/openai/key
{"api_key": "sk-…"}
```

The key is encrypted at rest and never returned. Prefer environment variables for
production.

## Rate limiting

Requests are limited per client by `APP_RATE_LIMIT_PER_MINUTE` (default 120). Exceeding it
returns `429`. Tests raise this limit. Login and sensitive endpoints remain subject to the
same middleware.
