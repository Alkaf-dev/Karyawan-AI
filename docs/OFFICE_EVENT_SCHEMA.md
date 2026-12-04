# Office Event Schema

Date: 2026-12-03
Schema version: 1
Transport: authenticated WebSocket plus REST replay
Source of truth: `office_events` table

## Principles

- Events describe domain changes that already happened. The event log is not a command
  queue and never contains simulated progress.
- The persisted log is authoritative. The in-process broker is only a low-latency path for
  clients that are connected now.
- Every event has a monotonic sequence. Clients apply only events newer than the last
  sequence they have seen.
- Payloads are JSON-safe before insert. Unknown event types must be ignored by consumers,
  not treated as errors.

## Event envelope

Stored row:

```json
{
  "sequence": 42,
  "event_id": "6a1f0f5c-6f4f-4c7c-9f0c-1a2b3c4d5e6f",
  "event_type": "agent.task.started",
  "schema_version": 1,
  "business_id": "acdf9d48-f587-4639-a835-5aa5d68e8454",
  "agent_id": "398011eb-8380-4e15-ac4b-f9a2a4f5e113",
  "task_id": "f0f0c9b0-3f76-4a20-b32b-1c7a4e5d9b11",
  "payload": {
    "title": "Validate the next market opportunity",
    "task_type": "market_research"
  },
  "created_at": "2026-12-03T03:56:13.241140+00:00"
}
```

WebSocket frame:

```json
{
  "type": "office.event",
  "sequence": 42,
  "event_id": "...",
  "event_type": "agent.task.started",
  "schema_version": 1,
  "business_id": "...",
  "agent_id": "...",
  "task_id": "...",
  "payload": {},
  "created_at": "..."
}
```

The WebSocket envelope adds `type`; all other fields are flattened from the stored row.

| Field | Type | Meaning |
| --- | --- | --- |
| `sequence` | integer | Autoincrement primary key. Globally increasing, not contiguous per business. |
| `event_id` | UUID | Stable unique id for the event. |
| `event_type` | string | Catalog name below. |
| `schema_version` | integer | `1` for all events in this release. |
| `business_id` | UUID | Tenant scope. Clients only receive their own business. |
| `agent_id` | UUID or null | AI agent associated with the event. |
| `task_id` | UUID or null | Task associated with the event. |
| `payload` | object | Event-specific fields. |
| `created_at` | ISO-8601 timestamp | UTC creation time. |

Sequence values can jump when other businesses produce events. A consumer must compare
`event.sequence > last_sequence`, not expect `last_sequence + 1`.

## WebSocket protocol

Endpoint:

```text
GET /api/v1/office/ws?token=<access_jwt>&business_id=<uuid>&last_sequence=<int>
```

Query parameters:

- `token`: access JWT. Browser WebSocket clients cannot send an Authorization header.
- `business_id`: required target business.
- `last_sequence`: optional, default `0`; replay events strictly after this value.

Handshake sequence:

1. Server validates the JWT and business access.
2. Server accepts the socket.
3. Server sends `office.snapshot` with the current snapshot and its `sequence`.
4. Server replays up to 200 persisted events with `sequence > last_sequence`, in ascending
   order, as `office.event` frames.
5. Server streams newly recorded events for that business.

Other frames:

```json
{ "type": "office.heartbeat", "timestamp": "2026-12-03T03:56:38+00:00" }
{ "type": "pong", "timestamp": "2026-12-03T03:56:18+00:00" }
{ "type": "office.error", "code": "authentication_error", "message": "WebSocket authentication failed" }
```

Client behavior:

- Send `{"type":"ping"}` every 20 seconds while open.
- Treat `office.snapshot` as a full reset of local office state.
- Apply `office.event` only if its sequence is newer than the stored last sequence.
- Reconnect with exponential backoff (1s, 2s, 4s, 8s, capped at 15s) and pass the last
  applied sequence.
- Ignore `office.heartbeat` and `pong` except for connection liveness.
- On `office.error`, mark the stream offline. Authentication errors close with code `1008`.

The server sends a heartbeat after 25 seconds without outbound traffic.

## Replay and ordering

- Replay reads `office_events` ordered by `sequence` ascending, limited to 200 rows.
- A client that is further behind than 200 events should reconnect with `last_sequence=0`
  or reload the snapshot; the snapshot is the full current state.
- The snapshot's `recent_events` is bounded (20 by default) and intended for initial UI
  history, not full replay.
- There is no event compaction yet. Event retention is unbounded.

## Payload normalization

Before insert, `record_office_event` recursively converts:

- `Decimal` -> float
- UUID -> string
- `datetime`/`date` -> ISO-8601 string
- dict keys -> strings
- sets/tuples -> lists

This keeps payloads portable across SQLite and PostgreSQL and avoids insert failures when a
numeric database column returns a `Decimal` (for example movement coordinates).

## Catalog

### Agent events

| Event | Producer | Key payload fields | Office effect |
| --- | --- | --- | --- |
| `agent.created` | `POST /agents` | `name`, `role_key`, `role_title` | Employee sync on the next snapshot; feed entry. |
| `agent.assigned` | Agent assignment endpoint | `assignment_id`, `responsibility` | Feed entry; next snapshot reflects the assignment. |
| `agent.status.changed` | Agent pause/resume endpoint, office status endpoint | `state` (`PAUSED`/`IDLE`), `status`, `activity`, optional `employee_id`, `detail` | Sets employee state and agent status. |

### Task events

| Event | Producer | Key payload fields | Office effect |
| --- | --- | --- | --- |
| `agent.task.created` | Office command, task creation API | `task_id`, optional `employee_id`, `title`, `task_type`, `priority`, `status` | Employee enters `THINKING`; current task attached. |
| `agent.task.started` | Task executor `_initialize` | `title`, `task_type` | State derived from `TASK_STATE_MAP` (e.g. `RESEARCHING`, `WRITING`, `DESIGNING`). |
| `agent.task.progress` | Deterministic tool, content factory and LLM paths | `title`, `task_type`, `phase`, `progress`, optional `provider`, `model` | Updates state/progress. Phases include `deterministic_tool`, `content_factory`, `llm`. |
| `agent.task.completed` | Task executor terminal persistence | `title`, `task_type`, `quality_score`, `cost_usd`, `duration_ms`, `qa_status` | Employee returns to `IDLE`; task marked completed in UI. |
| `agent.task.failed` | Task executor terminal persistence | `title`, `task_type`, `execution_status`, `qa_status`, `error` | Employee enters `ERROR`; error shown in inspector. |

`TASK_STATE_MAP` includes research, writing, designing, recording, editing, meeting,
collaboration and publishing task types. Unknown task types fall back to `WORKING`.

### Movement events

| Event | Producer | Key payload fields | Office effect |
| --- | --- | --- | --- |
| `agent.movement.requested` | `POST .../employees/{id}/move`, meeting start | `employee_id`, `movement_id`, `from` `{x,y}`, `to` `{x,y}`, `reason` | Client runs A* from the current tile to the target and animates. |

The `from` and `to` coordinates are JSON numbers. The request is persisted; path frames and
tween state are not.

### Meeting events

| Event | Producer | Key payload fields | Office effect |
| --- | --- | --- | --- |
| `agent.meeting.scheduled` | Create meeting with `scheduled_for` | `meeting_id`, `title`, `status`, `task_id`, `participant_employee_ids`, `room_id` | Feed/meeting list; no immediate `IN_MEETING` state. |
| `agent.meeting.started` | Create meeting without a schedule | Same fields, status `in_progress` | Participants enter `IN_MEETING`; meeting list updated. |
| `agent.meeting.completed` | Complete meeting endpoint | `meeting_id`, `title`, `summary`, `task_id` | Participants return to `IDLE`; meeting marked completed. |

Meeting creation can also create a real task (source `ai_business_city`) and movement
requests to the meeting room. The event stream records the meeting event and each movement
request separately.

### Approval and publishing events

| Event | Producer | Key payload fields | Office effect |
| --- | --- | --- | --- |
| `approval.created` | Task executor budget override/approval gate, social publish approval | `approval_id`, `action_type`, `risk_level`, optional `title` | Employee enters `WAITING_APPROVAL`; approvals page shows the real request. |
| `approval.resolved` | `ApprovalService.decide` | `approval_id`, `decision`, `action_type`, `title`, `note` | Employee moves to `THINKING` and shows approved/rejected activity. |
| `publishing.completed` | Social publisher, only when the post status is `published` | `post_id`, `platforms` (actually published platforms) | Employee returns to `IDLE`. |
| `publishing.failed` | Social publisher when the post status is `failed` | `post_id`, `errors` (first few errors) | Employee enters `ERROR`; first error shown. |

`publishing.completed` is never emitted for a merely scheduled post. A successful adapter
response is required.

### Business and office events

| Event | Producer | Key payload fields | Office effect |
| --- | --- | --- | --- |
| `business.created` | Business creation endpoint | `name`, `niche`, `status` | Feed entry; the office is seeded lazily on first snapshot. |
| `business.updated` | Business update endpoint | `name`, `niche`, `status` | Feed entry. |
| `office.room.created` | `POST .../office/expand` | `room_id`, `key`, `name`, `zone_type`, `department_key` | Feed entry; clients should refresh the snapshot to render structural changes. |

Business archival currently records an audit entry but does not emit a dedicated office
event. A deleted business cannot be accessed, so no office stream remains.

## Client handling rules

- Apply events in sequence order. Out-of-order or duplicate events are discarded.
- Employee-targeted events update the matching employee by `agent_id`. Business-level events
  only update the activity feed.
- Structural events (`office.room.created`) require a snapshot refresh; do not mutate the
  tile/room map from the event payload alone.
- Terminal events (`agent.task.completed`, `agent.task.failed`, `publishing.completed`,
  `publishing.failed`) should trigger a snapshot refresh when exact performance metrics and
  current-task fields are needed.
- Never infer revenue, publishing success or conversation content from an event. Those
  values only exist when the underlying domain service persisted them.

## Versioning

- `schema_version` is `1` in this release.
- Additive payload fields do not require a version bump. Consumers must ignore fields they
  do not understand.
- Breaking payload changes or semantic changes to existing event types require a version
  bump and a compatibility plan.
- New event types can be introduced at version 1; old clients must ignore them.
- Database migrations adding event types do not require a schema change because
  `event_type` is a string.

## Operational limits

- Broker fan-out is in-process and requires a single API worker. With multiple workers, a
  client connected to worker A will not receive events published by worker B until it
  reconnects and replays from the database. Add Redis pub/sub (or equivalent) before
  horizontal scaling.
- Replay is capped at 200 events per connection. A full resync uses the snapshot.
- Event rows are not currently archived. Plan retention before high-volume production.
- The WebSocket token appears in the query string. Redact it in reverse-proxy logs.
