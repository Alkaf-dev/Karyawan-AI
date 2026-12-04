# Database Schema

The schema is defined with SQLAlchemy 2 declarative models and managed by Alembic
(initial revision `944e60506dad`). PostgreSQL 16 is the production target; SQLite is
supported for local development and tests. All primary keys are UUIDs (stored as
CHAR(32) on SQLite), timestamps are timezone-aware, and money-like amounts use
`Numeric`.

## Conventions

- Tenant-owned rows carry `business_id` with a foreign key to `businesses`.
- `created_at` / `updated_at` are maintained on mutable records.
- `businesses.deleted_at` enables soft deletion; finance ledgers are append-only.
- JSON columns (`details`, `meta`, `payload`, `state`, `capabilities`, …) use the
  portable SQLAlchemy JSON type.
- `agent_memories.embedding` is a JSON column; pgvector can be enabled in PostgreSQL for
  future similarity search without changing application table names.

## Identity, access and audit

| Table | Purpose | Key columns |
| --- | --- | --- |
| `users` | Accounts | `email` unique, `password_hash`, `is_active`, `is_superuser` |
| `roles` | System roles | `name` unique, `is_system` |
| `permissions` | Permission catalog | `code` unique |
| `role_permissions` | Role→permission | `role_id`, `permission_id` |
| `user_roles` | User→role | `user_id`, `role_id`, `assigned_at` |
| `audit_logs` | Privileged action trail | `user_id`, `business_id`, `action`, `entity_type`, `entity_id`, `details`, `ip_address` |
| `notifications` | Operator notifications | `user_id`, `business_id`, `severity`, `title`, `message`, `meta`, `read_at` |

## Businesses and configuration

| Table | Purpose | Key columns |
| --- | --- | --- |
| `businesses` | Tenant root | `slug` unique, `owner_id`, `status`, `currency`, `timezone`, `policy`, `deleted_at` |
| `business_members` | Tenant membership | `business_id`, `user_id`, `member_role` |
| `business_settings` | Tenant key/value config | `business_id`, `key` unique per tenant, `value` |
| `business_brands` | Brand identities | `business_id`, `name`, `tone_of_voice`, `visual_identity`, `is_primary` |
| `business_goals` | Goals and targets | `business_id`, `target_value`, `current_value`, `period`, `due_date`, `status` |
| `business_budgets` | Monthly budgets | `business_id`, `month`, `total_amount`, `ai_budget`, `spent_amount`, `ai_spent`, `status` |
| `system_settings` | Global configuration | `key` unique, `value` |

Budgets are unique per business/month. `BusinessBudget` is the enforcement source for
AI spend; actual AI usage is also recorded in `ai_usage_logs` and `ai_cost_records`.

## AI workforce

| Table | Purpose | Key columns |
| --- | --- | --- |
| `agent_departments` | Org departments | `key` unique, `name`, `order_index` |
| `ai_agents` | AI employees | `business_id` nullable (global template), `department_id`, `role_key`, `permission_level`, `provider`, `model`, `system_prompt`, `config`, `status` |
| `agent_assignments` | Agent↔business responsibility | `agent_id`, `business_id`, `responsibility`, `is_active` |
| `agent_capabilities` | Capability levels | `agent_id`, `key`, `level` |
| `agent_memories` | Layered memory | `agent_id`, `business_id`, `layer`, `memory_type`, `content`, `importance`, `embedding`, `expires_at` |
| `agent_messages` | Agent-to-agent messaging | `sender_agent_id`, `recipient_agent_id`, `task_id`, `message_type`, `payload`, `execution_status` |
| `agent_execution_logs` | Per-step execution log | `agent_id`, `task_id`, `workflow_run_id`, `step`, `status`, `tokens_in`, `tokens_out`, `cost_usd`, `error` |
| `agent_performance` | Aggregated performance | `agent_id`, `period`, `tasks_completed`, `quality_score`, `business_impact_score` |

Global agent rows (`business_id IS NULL`) are the canonical org chart. Businesses are
assigned those agents; cloned, business-specific agents can override prompts/models.

## Tasks, workflows and approvals

| Table | Purpose | Key columns |
| --- | --- | --- |
| `workflows` | Workflow definitions | `business_id`, `workflow_type`, `definition`, `status`, `schedule_cron` |
| `workflow_steps` | Ordered steps | `workflow_id`, `step_key`, `agent_role_key`, `order_index`, `depends_on`, `config` |
| `workflow_runs` | Executions | `workflow_id`, `business_id`, `status`, `trigger`, `input`, `state`, `error`, `started_at`, `finished_at` |
| `tasks` | Unit of work | `business_id`, `workflow_run_id`, `task_type`, `status`, `assigned_agent_id`, `input`, `output`, `quality_score`, `retry_count`, `max_retries` |
| `task_dependencies` | Task graph edges | `task_id`, `depends_on_task_id` |
| `task_logs` | Task logs | `task_id`, `level`, `message`, `data` |
| `approval_requests` | Human decisions | `business_id`, `task_id`, `action_type`, `risk_level`, `payload`, `status`, `decided_by_user_id`, `decision_note`, `decided_at` |
| `scheduled_jobs` | User cron jobs | `business_id`, `job_type`, `cron`, `payload`, `enabled`, `last_run_at`, `next_run_at` |

Status flows:

- Task: `pending → running → qa/awaiting_approval → completed|failed|cancelled`
- Workflow run: `pending/running → awaiting_approval → completed|failed`
- Approval: `pending → approved|rejected|expired`

## Research

| Table | Purpose |
| --- | --- |
| `research_projects` | Title, objective, type, status |
| `research_reports` | Executive summary, methodology, findings, sources, assumptions, confidence |
| `competitor_profiles` | Verified/assumed competitor records |
| `keyword_research` | Keywords, platform, volume, competition, intent, source, verified |
| `market_trends` | Trend records with source, region, confidence, verified |
| `business_opportunities` | Scored opportunities, monetization paths, assumptions |

`verified` flags distinguish sourced data from hypotheses. Reports include explicit
assumption lists so the UI never presents generated claims as verified market facts.

## Content production

| Table | Purpose |
| --- | --- |
| `content_projects` | Content unit: type, platforms, objective, status, schedule |
| `content_pillars` | Strategic themes and weights |
| `content_ideas` | Hooks, angles, outlines, monetization relevance |
| `content_scripts` | Versioned scripts with hook/body/CTA and fact-check status |
| `content_versions` | Immutable project snapshots |
| `content_reviews` | QA/compliance results, scores, findings |
| `content_assets` | Generated assets (images, audio, video) |
| `content_calendars` | Monthly calendars |
| `content_calendar_items` | Per-platform scheduled items |
| `media_files` | Stored media metadata, checksum, license note |

## Social and publishing

| Table | Purpose |
| --- | --- |
| `social_platforms` | Registry with honest capability matrix, docs URL, status |
| `social_accounts` | Connected account metadata, scopes, followers, sync state |
| `social_account_tokens` | Encrypted access/refresh tokens and expiry |
| `social_posts` | Drafted posts, hashtags, media URLs, status, schedule |
| `social_post_platforms` | Per-platform publish targets and external ids |
| `publishing_jobs` | Queue state, attempts, errors, timing |
| `publishing_logs` | Per-job publishing logs |
| `social_analytics` | Platform-reported metrics per period (nullable when unavailable) |

## YouTube

`youtube_channels`, `youtube_playlists`, `youtube_videos`,
`youtube_video_analytics`, `youtube_monetization_status`.

Monetization status captures eligibility conditions from official data, policy
compliance, application status and a source note. Revenue from YouTube Analytics is
recorded as `estimated`, never `actual`.

## Monetization and finance

| Table | Purpose |
| --- | --- |
| `monetization_models` | Catalog of revenue models |
| `affiliate_partners` | Partner programs and commission notes |
| `affiliate_links` | Tracked destinations and optional content project |
| `affiliate_clicks` | Hashed IP click events |
| `affiliate_conversions` | Recorded conversions, commission, status |
| `digital_products` | Digital product catalog and delivery URL |
| `product_sales` | Sales records with external order id |
| `sponsorships` | Sponsorship pipeline and outreach approval flag |
| `revenue_records` | Revenue ledger with `actual|pending|estimated|projected` status |
| `expense_records` | Expense ledger |
| `financial_transactions` | Normalized cash movement references |

Derived finance reports compute from these rows. Projections are user-supplied
assumptions and are not mixed into actual totals.

## AI cost and integrations

| Table | Purpose |
| --- | --- |
| `ai_providers` | Provider registry, encrypted key, priority |
| `ai_models` | Model catalog, capabilities, reference token prices |
| `ai_usage_logs` | Every provider call: tokens, cost, latency, status |
| `ai_cost_records` | Monthly cost aggregates |
| `api_integrations` | Integration status (`configured`, `awaiting_credentials`, …) |
| `integration_logs` | External call log with response summary |

## Migration workflow

```powershell
cd backend
.\.venv\Scripts\Activate.ps1
alembic upgrade head
# after model changes
alembic revision --autogenerate -m "describe change"
alembic upgrade head
```

The application also runs `Base.metadata.create_all` at startup for local convenience;
Alembic remains the authoritative schema history for deployed environments.
