# Agent System

Karyawan AI seeds a complete AI organization chart of **44 employees across 9
departments**. Agents are global templates (`ai_agents.business_id IS NULL`), assigned to
each business through `agent_assignments`. A business can also create a custom cloned
agent with its own provider, model, temperature and system prompt.

## Organization chart

| Department | Employees | Roles |
| --- | --- | --- |
| Executive Office | 2 | `ceo`, `coo` |
| Market Research | 5 | `market_researcher`, `trend_researcher`, `competitor_analyst`, `audience_researcher`, `business_opportunity_analyst` |
| Business Development | 4 | `business_strategist`, `brand_manager`, `product_researcher`, `growth_strategist` |
| Content | 7 | `content_director`, `content_strategist`, `copywriter`, `scriptwriter`, `seo_specialist`, `storytelling_specialist`, `fact_checker` |
| Creative Production | 6 | `graphic_designer`, `thumbnail_designer`, `video_producer`, `video_editor`, `voiceover_producer`, `subtitle_specialist` |
| Social Media | 6 | `youtube_manager`, `tiktok_manager`, `instagram_manager`, `facebook_manager`, `x_manager`, `pinterest_manager` |
| Monetization | 6 | `affiliate_manager`, `advertising_revenue_analyst`, `sponsorship_manager`, `digital_product_manager`, `conversion_optimizer`, `revenue_analyst` |
| Finance | 4 | `financial_controller`, `expense_analyst`, `budget_manager`, `profitability_analyst` |
| Quality Assurance | 4 | `content_quality_reviewer`, `copyright_compliance_reviewer`, `platform_policy_reviewer`, `technical_qa_agent` |

Reporting lines are stored in `reports_to_role_key`. The CEO reports to the human owner;
department leads report to the CEO/COO; specialists report to their department lead.

## Permission levels

| Level | Meaning | Examples |
| --- | --- | --- |
| 1 | Specialist execution | Drafts, analysis, QA checks, record updates within assigned scope |
| 2 | Management | Cross-functional planning, workflow coordination, executive reporting |
| 3 | Owner-only actions (never granted to an agent) | Spending, publishing without approval, deletion, external commitments, security changes |

Level 3 is enforced in code, not by prompt alone. `ApprovalService` and the task graph's
approval gate block these actions; the UI exposes a decision queue. Business policy can
permit specific low-risk actions (for example auto-publishing a post on a platform that
supports it), but the default is human approval.

## Base operating rules

Every seeded agent prompt includes:

- Operate only within the assigned business context.
- Never invent metrics, revenue, engagement or partnership data.
- Clearly label assumptions and unverified information.
- Do not take Level 3 actions without human approval.
- Produce structured, traceable output.

Agent prompts are stored on the row and can be overridden per business clone. Changes
are audited.

## Task routing

`TASK_ROLE_MAP` maps each operational task type to the owning role. Examples:

| Task type | Owner |
| --- | --- |
| `market_research`, `research` | `market_researcher` |
| `strategy` | `business_strategist` |
| `content_ideas`, `content_calendar` | `content_strategist` |
| `script` | `scriptwriter` |
| `seo` | `seo_specialist` |
| `thumbnail` | `thumbnail_designer` |
| `youtube_publish`, `youtube_analytics` | `youtube_manager` |
| `affiliate` | `affiliate_manager` |
| `revenue_analysis` | `revenue_analyst` |
| `budget_check` | `budget_manager` |
| `profitability` | `profitability_analyst` |
| `quality_review`, `qa` | `content_quality_reviewer` |
| `compliance` | `copyright_compliance_reviewer` |
| `platform_policy` | `platform_policy_reviewer` |
| `executive_report` | `ceo` |
| `operations` | `coo` |

`PLATFORM_MANAGER_MAP` routes platform-specific publishing to the corresponding
`*_manager` agent. Unmapped tasks route to the COO.

## Execution lifecycle

Each task run is a LangGraph state machine:

1. **initialize** — hydrate business, agent, policy, budget, prior memory.
2. **execute** — deterministic tool or provider call. Deterministic task types use
   internal computations only.
3. **validate** — schema and completeness checks.
4. **qa** — quality/compliance checks for content tasks.
5. **approval_gate** — create or resume an approval request for Level 3 actions.
6. **finalize** — persist output, log execution, update performance metrics.

Failures are recorded with a typed error and retry count. Retries are explicit API
actions; the system does not silently retry external side effects.

## Memory

`agent_memories` supports layered memory (`working`, `episodic`, `semantic`, `strategic`
where used by services) with importance, metadata and optional expiry. Memories are
scoped by business and agent. The `embedding` column is JSON in the portable schema; a
pgvector index can be added for similarity retrieval in PostgreSQL deployments.

## Messaging

`agent_messages` supports agent-to-agent coordination messages with a payload and
execution status. Messages are informational records; workflow dependencies remain the
authoritative orchestration mechanism.

## Performance and cost

- `agent_execution_logs` records each step with tokens, cost, duration, error and summary.
- `agent_performance` aggregates completed/failed tasks, average duration, cost, quality
  and business impact per period.
- `ai_usage_logs` records every provider request for cost accounting and budget controls.

## Managing agents

Relevant endpoints:

- `GET /agents` — list global and business agents; filter by business/department.
- `POST /agents` — create a custom agent (cloned prompt, provider/model overrides).
- `PATCH /agents/{id}` — update provider, model, temperature, system prompt, status.
- `POST /agents/{id}/pause`, `POST /agents/{id}/resume` — operational control.
- `GET /agents/{id}/performance` — performance metrics.
- `GET /agents/{id}/logs` — execution logs.
- `GET/POST /agents/{id}/memories` — memory inspection and insertion.
- `GET /agents/{id}/messages` — coordination messages.
- `GET/POST/DELETE /agents/{id}/assignments` — business assignments.

Pausing an agent stops it from receiving new work; in-flight tasks finish or fail
according to their execution state. All changes are audited.

## Guardrails

- Provider credentials are never exposed to agents or API responses.
- No agent may bypass budget enforcement; provider calls check the cap first.
- Publishing requires an approval unless policy and platform capability explicitly allow
  it.
- Generated content passes QA/compliance review before approval for publish.
- Revenue and analytics are only read from official APIs or recorded ledger entries; an
  agent cannot "estimate" its way into actual revenue totals.
