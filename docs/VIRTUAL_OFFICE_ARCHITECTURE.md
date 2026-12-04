# Virtual Office Architecture

Date: 2026-12-03
Status: delivered, local verification complete
Scope: AI Business City, the isometric virtual office for Karyawan AI

## Purpose

AI Business City is an operational view of a real business, not a standalone game. Every
employee, room assignment, task, approval, meeting, movement request and publishing result
shown in the office comes from persisted records in the same database used by the rest of
the product. The interface never fabricates task progress, conversations, revenue or
publishing success.

The office adds:

- An isometric, browser-rendered floor plan for each business.
- A visual roster synchronized with the existing 44 AI agents.
- Owner-to-employee task commands that create real `tasks` records.
- Real meeting records linked to tasks and employee states.
- Expandable office space persisted as rooms, tiles, objects and workstations.
- A persisted event log consumed by the WebSocket stream and replayed after reconnect.

## High-level design

```text
Next.js /office page
  |-- snapshot query: GET /api/v1/businesses/{id}/office
  |-- WebSocket:      /api/v1/office/ws?token=...&business_id=...&last_sequence=...
  |-- commands:       REST endpoints under /businesses/{id}/office
  |
  v
FastAPI office router (tenant + role checks)
  |
  ├── OfficeService: layout seed, snapshot builder, commands, meetings, expansion
  ├── Approval/Task/Social/Agent/Business services: emit domain events
  └── OfficeEventBroker: in-process live fan-out
  |
  v
SQLAlchemy models -> 16 office_* / employee_* tables
```

The persisted `office_events` table is the source of truth for live activity. The broker is
only a notification shortcut for connected clients. A reconnect is recovered from a fresh
snapshot plus replay from `last_sequence`.

## Backend components

| File | Responsibility |
| --- | --- |
| `backend/app/models/office.py` | 16 SQLAlchemy tables for buildings, floors, rooms, tiles, objects, employees, appearance, position, state, movement, workstations, interactions, events, meetings, participants and scenarios. |
| `backend/app/schemas/office.py` | API validation and response models. Coordinates are serialized as numbers. |
| `backend/app/services/office.py` | Lazy office seed, room/tile/object/workstation generation, employee sync, snapshot builder, command/status/move/meeting/expansion workflows, event-to-state synchronization. |
| `backend/app/services/office_events.py` | Event persistence, JSON-safe payload normalization, replay query, in-process broker, schema version constant. |
| `backend/app/api/v1/office.py` | REST endpoints and authenticated WebSocket endpoint. |
| `backend/app/services/task_executor.py` | Emits task lifecycle and approval events for real executions. |
| `backend/app/services/approvals.py` | Emits `approval.resolved` after owner decisions. |
| `backend/app/services/social.py` | Emits approval and publishing outcome events from real adapter results. |
| `backend/app/api/v1/agents.py`, `tasks.py`, `businesses.py` | Emit agent, task-creation and business lifecycle events. |
| `backend/alembic/versions/a02d2b34e0a6_add_virtual_office_schema.py` | Alembic revision creating the 16 office tables. |

## Frontend components

| File | Responsibility |
| --- | --- |
| `frontend/src/app/(app)/office/page.tsx` | AI Business City route: live status, roster, employee/room inspectors, command form, pause/resume, meetings, expansion and event feed. |
| `frontend/src/components/office/office-canvas.tsx` | PixiJS v8 isometric renderer, procedural employees, camera controls, click selection, movement animation and pathfinding. |
| `frontend/src/stores/office-store.ts` | Zustand snapshot store, sequence ordering and incremental event-to-employee/meeting state merging. |
| `frontend/src/hooks/use-office-socket.ts` | Authenticated WebSocket connection, `last_sequence` replay, ping and exponential reconnect. |
| `frontend/src/lib/office-path.ts` | Client-side A* over the walkable tile grid. |
| `frontend/src/lib/office-types.ts` | Snapshot, employee, room, meeting and event contracts. |
| `frontend/src/components/app-shell.tsx` | Adds the `AI Business City` navigation entry and page title. |

## Office lifecycle

1. The first snapshot request for a business calls `ensure_default_office`. This creates one
   building, one floor, 15 rooms, floor/corridor/door tiles, objects and 120 workstations.
2. `_sync_employees` maps the business's real `ai_agents` into office employees, one per
   agent, with deterministic appearance and an assigned workstation. Employees are created
   only for existing agents; no synthetic agents are introduced.
3. Employee runtime state is derived from real active/recent tasks when the snapshot is
   built, and from incoming office events thereafter.
4. Commands, meetings and expansions write domain records first. Events are recorded after
   the domain commit.
5. The client keeps the snapshot in Zustand and applies each event in sequence order.

The seed is idempotent and lazy. A business without an office gets one on the first
snapshot, command or expansion request. The migration does not pre-populate offices.

## Layout model

- Floor size starts at 41 x 25 tile units.
- 15 rooms use a 5 x 3 grid of 7 x 7 rooms at x = 1, 9, 17, 25, 33 and y = 1, 9, 17.
- Corridors run between room blocks at x = 8, 16, 24, 32 and y = 8, 16, 24.
- Rooms: Reception, Research, Business Development, Meeting Room, CEO Headquarters,
  Content, Graphic Design, Video Production, Social Media, YouTube, Monetization, Finance,
  Quality Assurance, Server Room, Employee Lounge.
- Each room receives 8 workstations at fixed offsets, up to 120 seats.
- Expansion adds a 7 x 7 room below the current floor, extends the building/floor height
  and adds a real `office.room.created` event. No employee is invented to fill it.

Tiles carry `tile_type` (`room_floor`, `corridor`, `door`), color and `is_walkable`.
Client pathfinding uses this grid. Objects and workstations are rendered separately and do
not change walkability.

## Snapshot contract

`GET /api/v1/businesses/{business_id}/office` returns:

- `business_id`, `generated_at`, `sequence`
- `building`, `floor`
- `rooms`, `tiles`, `objects`, `workstations`
- `employees` with appearance, position, state, current task and performance
- `meetings`
- `recent_events`
- `scenarios`
- `capabilities` including `sprite_mode`, `final_art_assets`, `pathfinding`,
  `employee_limit` and `event_schema_version`

See `OFFICE_EVENT_SCHEMA.md` for the event envelope and `OFFICE_DATABASE_SCHEMA.md` for
table details.

## Rendering and interaction

- PixiJS is imported dynamically inside a client component, avoiding server rendering of
  WebGL code.
- Isometric projection uses 44 x 22 pixel tiles. Rooms, floors, furniture and employees are
  drawn in separate layers; employee depth is sorted by `x + y`.
- Appearance colors are persisted per employee and rendered procedurally. Final sprite
  assets are not installed; the snapshot reports `sprite_mode: "procedural_placeholder"`
  and `final_art_assets: false`.
- Camera: drag to pan, wheel to zoom, WASD/arrow keys to pan while the canvas is focused,
  `Esc` closes the active selection, and UI controls expose zoom in/out/reset.
- Clicking an employee selects them; clicking a room label selects the room; clicking a
  floor tile dispatches the selected employee.
- A* runs in the browser over walkable tiles, with a nearest-walkable fallback. Movement
  endpoints persist an `EmployeeMovement` and `agent.movement.requested`; animation between
  server positions is client-side interpolation.
- Employees are selected by id; office selection also resolves the related room and agent.

## Real-time model

- Each office event has a monotonically increasing `sequence` per database, not per
  business. Clients ignore events at or below the last applied sequence.
- On connect the server sends `office.snapshot`, then replays events after `last_sequence`
  (up to 200) and streams new events.
- The client pings every 20 seconds; the server replies with `pong` or sends a heartbeat
  after 25 seconds of inactivity.
- Invalid or missing authentication receives `office.error` and close code `1008`.
- The broker is process-local. Multi-worker deployments need a shared transport such as
  Redis pub/sub before relying on live events across instances. The persisted event log
  still makes reconnect correct within a single process.

## Security and tenancy

- Every REST route calls `require_business_access`; commands, meetings, status, movement and
  expansion require at least the `manager` role. Snapshot/list/read routes allow any
  authorized business member.
- The WebSocket authenticates the JWT and verifies business access before accepting.
- Tokens are passed as a query parameter on the WebSocket because browser WebSocket clients
  cannot set Authorization headers. Reverse-proxy access logs should redact that query
  string.
- The client stores JWTs in `localStorage`. Moving to HttpOnly cookies plus CSRF remains a
  hardening item for production.

## Verified locally

- Backend: 22 tests pass, including 7 virtual-office tests.
- Alembic: `a02d2b34e0a6 (head)` applied to the local SQLite database.
- Frontend: ESLint passes with 0 warnings/errors; production build passes with `/office`.
- Runtime: snapshot returned 15 rooms, 44 employees, 946 tiles, 36 objects and 120
  workstations; authenticated WebSocket received `office.snapshot`; a move request persisted
  and emitted `agent.movement.requested` with JSON-safe coordinates; headless Chrome loaded
  `/office` with the isometric canvas present.

## Known boundaries

- Procedural visuals only until final sprite assets are designed and loaded.
- The in-process event broker is not redis-backed; do not scale the API to multiple workers
  while expecting cross-worker live streams.
- Employee path segments are not persisted; only movement requests and server positions are.
- There is no voice/video chat or simulated conversation content.
- External agent execution still depends on configured AI provider keys, and social
  publishing still depends on real OAuth credentials and platform approvals.
