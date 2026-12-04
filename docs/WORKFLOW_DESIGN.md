# Workflow Design

Workflows connect tasks into a repeatable business process. A workflow definition
(`workflows` + `workflow_steps`) is instantiated into a `workflow_runs` record; each step
becomes a task executed by the assigned agent role. Runs pause at approval gates and
resume after a decision.

## Lifecycle

```
create run
   │
   ▼
pending ──► running ──► awaiting_approval ──► running ──► completed
   │            │                │
   │            └──► failed ◄────┘ (rejection/error)
   └──► cancelled
```

- Runs store `input`, `state` (LangGraph checkpoint data), `trigger`, `error` and
  timestamps.
- Steps are ordered by `order_index`; `depends_on` records the dependency graph.
- A paused task preserves `awaiting_approval` so approval can resume the same execution.
- Rejections mark the run/task failed with the operator's decision note; they are not
  silently retried.
- Retry is explicit (`POST /tasks/{id}/retry`) and bounded by `max_retries`.

## Seeded templates

### `research_to_strategy`

**Goal:** turn market uncertainty into a 90-day strategy.

| Step | Agent role | Config |
| --- | --- | --- |
| `market_research` | `market_researcher` | Map market, demand, gaps and risks |
| `opportunity_analysis` | `business_opportunity_analyst` | Score and rank opportunities |
| `strategy` | `business_strategist` | Concrete 90-day plan with monetization validation |

### `youtube_video_pipeline`

**Goal:** produce a publish-ready YouTube package with QA.

| Step | Agent role | Config |
| --- | --- | --- |
| `content_ideas` | `content_strategist` | Generate 5 ideas, platform=youtube |
| `script` | `scriptwriter` | 8-minute script |
| `seo` | `seo_specialist` | Title/description/tags |
| `qa` | `content_quality_reviewer` | Quality review, no approval required |

Publishing is a separate approval-gated action.

### `weekly_executive_report`

**Goal:** grounded weekly report.

| Step | Agent role | Config |
| --- | --- | --- |
| `executive_report` | `ceo` | Deterministic report from ledger, tasks, budget, goals |

This template works without any LLM provider.

### `content_calendar`

**Goal:** generate and persist a monthly calendar.

| Step | Agent role | Config |
| --- | --- | --- |
| `calendar` | `content_strategist` | `content_calendar` task type |

Calendar items are persisted and can be linked to content projects.

## Creating runs

```http
POST /api/v1/workflows/{workflow_id}/run
Content-Type: application/json

{
  "input": {"objective": "Launch a faceless finance channel"},
  "trigger": "manual"
}
```

The response includes the run id. Poll `GET /workflow-runs/{run_id}` or inspect tasks via
`GET /businesses/{business_id}/tasks?workflow_run_id=...` (filter support depends on the
route query parameters).

Creating a workflow from a template:

```http
POST /api/v1/businesses/{business_id}/workflows/from-template
{
  "template_key": "youtube_video_pipeline",
  "name": "Weekly YouTube pipeline"
}
```

Listing templates: `GET /workflows/templates`.

## Approvals

The task graph creates an approval request when a step needs a human decision:

1. Task enters `approval_gate`; run status becomes `awaiting_approval`.
2. `POST /businesses/{business_id}/approvals` is used internally by services;
   operators list via `GET /businesses/{business_id}/approvals?status_filter=pending`.
3. Operator decides via `POST /approvals/{approval_id}/decide`:

```json
{"decision": "approved", "note": "Budget approved for this experiment."}
```

4. Approval resumes the workflow run (`WorkflowService.resume`) or completes a
   non-workflow task. Rejection records the note and stops execution.

Approval requests include `action_type`, `risk_level`, `payload`, requester agent and
expiry. The UI supports pending/history views.

## Scheduler and autonomy

Celery beat runs:

| Task | Schedule | Purpose |
| --- | --- | --- |
| `run_scheduled_publishing` | every 5 minutes | Publish due posts whose approval is complete |
| `daily_operations_tick` | daily 05:30 UTC | Autonomy operations pass |
| `weekly_executive_reports` | Monday 06:00 UTC | Generate weekly reports |
| `process_scheduled_jobs` | every 10 minutes | Run user-defined scheduled jobs |

User-defined jobs (`scheduled_jobs`) accept a 5-field cron expression evaluated with
`croniter`. `autonomy_enabled` and per-business policy gate automatic execution.

Manual triggers (useful without Redis):

- `POST /businesses/{business_id}/autonomy/daily-tick`
- `POST /businesses/{business_id}/autonomy/weekly-report`
- `POST /businesses/{business_id}/scheduled-jobs` / `PATCH /scheduled-jobs/{id}`

## Task types and determinism

Deterministic types never call an LLM and remain available with no provider keys:

`budget_check`, `operations`, `financial_report`, `profitability`, `revenue_analysis`,
`expense_analysis`, `executive_report`, `youtube_analytics`, `platform_policy`,
`compliance`, `technical_qa`, `analytics_review`.

Generative types (research, strategy, scripts, SEO, calendars, ideas) require a configured
provider and enforce budgets.

## Error semantics

- `ProviderNotConfigured` → 503, task recorded with error, no fabricated output.
- `BudgetExceeded` → 402, task fails before any provider call.
- `MediaToolNotConfigured` → explicit failure for video/audio tooling.
- `IntegrationNotConfigured` / platform-approval errors → publish jobs fail with the real
  platform message; accounts remain in `awaiting_credentials`/`needs_attention`.
- Transient HTTP failures are surfaced and retryable; external side effects are not
  automatically retried without an operator action.

## Design rules

1. One step = one accountable agent role.
2. Every external effect is either approval-gated or explicitly policy-permitted.
3. Persist inputs, outputs, logs and costs for traceability.
4. A workflow must be safely runnable multiple times; duplicate publishes are prevented
   by publishing job status checks and external id records.
5. Never fabricate a successful run to satisfy a UI state.
