# Virtual Office Roadmap

Date: 2026-12-03
Product: AI Business City
Rule: every visible state must map to a persisted record or a real integration result.

## Delivered baseline (Phase V1)

### Backend

- 16-table office schema and Alembic revision `a02d2b34e0a6`.
- Lazy, idempotent office seed: 1 building, 1 floor, 15 rooms, walkable tile grid, objects
  and 8 workstations per room.
- Real employee projection from the business's assigned AI agents.
- Snapshot API with building, floor, rooms, tiles, objects, workstations, employees,
  meetings, recent events, scenarios and capability flags.
- Owner commands that create real tasks (`source=ai_business_city`).
- Pause/resume, movement requests, meeting create/complete and office expansion.
- Persisted event log with replay, JSON-safe payloads, WebSocket stream and heartbeat.
- Events wired into task execution, approvals, social publishing, agents, tasks and
  businesses.
- Tenant checks and manager-role requirements for mutations.

### Frontend

- `/office` route with responsive layout, live status, sequence, roster and event feed.
- PixiJS isometric renderer with procedural employees, room/object layers, camera pan/zoom,
  WASD/arrow panning, `Esc` selection close, click selection and click-to-dispatch.
- Client A* over walkable tiles with nearest-walkable fallback.
- Employee inspector with state, task, performance, model/cost, capabilities, pause/resume
  and command form.
- Room inspector, meeting modal, meeting completion and office expansion modal.
- Navigation entry in the authenticated app shell.

### Verification

- 22 backend tests pass, 7 of them virtual-office tests.
- Frontend ESLint: 0 warnings/errors.
- Frontend production build includes `/office`.
- Alembic head and schema drift check pass.
- Authenticated WebSocket snapshot + movement event verified against a running backend.
- Headless Chrome loaded `/office` with the isometric canvas and live snapshot.

## Phase V2: Final character and environment art

Priority: highest visual impact. Depends on an approved art direction and licensed assets.

Goals:

- Produce an employee atlas, floor tiles and furniture pack that match the 2:1 isometric
  grid and feet anchor described in `CHARACTER_ASSET_GUIDE.md`.
- Add a manifest loader with procedural fallback for missing or failed assets.
- Animate idle, walk, working, meeting, approval, error and paused states.
- Keep names, task labels, state and selection UI in DOM/Pixi text, never baked into art.
- Only then change `sprite_mode`/`final_art_assets` and remove the placeholder notice.

Acceptance criteria:

- All 44 seeded employees render with valid defaults and no missing-texture boxes.
- Asset load failure falls back to the procedural employee without breaking selection or
  movement.
- Feet alignment and depth sorting remain correct at 1x and 2x.
- Visual regression screenshots pass at desktop and mobile widths.

## Phase V3: Event backbone and presence

Priority: scaling prerequisite. Depends on Redis availability.

Goals:

- Replace the in-process broker with Redis pub/sub or a stream while keeping
  `office_events` as the replay source.
- Support multiple API workers: a client connected to any worker receives events produced by
  any other worker.
- Add connection presence per room/business if a real need appears. Presence must be
  connection state, not fake employee activity.
- Define event retention/archival and a maximum replay window.
- Add metrics: connected sockets, events published, replay size, publish latency and dropped
  queues.

Acceptance criteria:

- Two API workers behind a load balancer deliver the same event to clients on different
  workers.
- Reconnect after a forced worker restart replays the correct events.
- A clear degraded mode exists when Redis is unavailable: snapshot/reconnect still works,
  live fan-out may be delayed, and the UI shows stream status honestly.

## Phase V4: Interaction depth

Priority: gameplay and usability. Depends on V2 for final visuals but not on art to start.

Goals:

- Implement the missing keyboard `E` interaction for the currently selected employee near
  an interactive object or room (for example open command form, inspect meeting room,
  resume/pause at a workstation).
- Keep interactions backed by real endpoints; no simulated object dialogue.
- Add object/room hit areas and a visible interaction prompt.
- Add collision/occupancy if multiple employees should avoid stacking at the same desk;
  start with workstation occupancy instead of a physics engine.
- Allow workstation reassignment through a real persisted assignment.
- Show task and approval actions in context without duplicating the rest of the product.
- Add touch gestures for pan, zoom and selection on mobile.

Acceptance criteria:

- `E` only acts on the selected employee and the object/room in range or under the pointer.
- Every interaction maps to a persisted action or an existing workflow.
- Keyboard focus does not scroll the page; `Esc` always closes the active overlay/selection.
- Mobile users can pan, zoom and select without a mouse.

## Phase V5: Multi-floor and larger offices

Priority: later. Depends on stable V1/V3.

Goals:

- Support multiple floors per building with an elevator/stairs model.
- Split the snapshot by floor or add viewport culling if the map grows substantially.
- Render only the active floor and nearby rooms.
- Persist floor transitions as movement requests, not fake teleports.
- Add room capacity and expansion limits with clear validation errors.

Acceptance criteria:

- Snapshot and event sizes remain bounded for a floor with hundreds of tiles.
- Employees cannot occupy an unreachable floor without a valid transition.
- Expansion cannot create rooms outside the map or duplicate keys.

## Phase V6: Productization

Goals:

- Add Playwright end-to-end coverage: login, snapshot, command, movement, meeting, approval,
  expansion, reconnect/replay.
- Add API contract tests for all emitted event payloads.
- Add accessibility review: keyboard operation, focus traps in modals, reduced-motion
  support for camera/movement, readable contrast.
- Add observability dashboards for WebSocket health and event queue saturation.
- Harden WebSocket auth if the deployment moves away from localStorage tokens (redact query
  strings, consider short-lived socket tickets).
- Add an explicit empty/loading/error state for every office panel.

## Explicit non-goals

- Fabricated employee conversations, revenue, followers or publishing success.
- Fake autonomy timers that advance work without a real task execution.
- Pre-populated analytics or business results.
- Simulated meetings that do not create real meeting records and participant state.
- Rendering employees in rooms when the underlying agent is not assigned to the business.

## Current gaps to track

| Gap | Status | Next action |
| --- | --- | --- |
| Final character/tile/furniture art | Not started | Approve art direction, produce assets, implement loader (V2). |
| Keyboard `E` interaction | Not implemented | Add contextual action for selected employee/object (V4). |
| Cross-worker live events | Not supported | Redis-backed broker; keep replay from DB (V3). |
| Event retention/archival | Unbounded | Define retention and archive job (V3). |
| Multi-floor offices | Not supported | Floor model and transitions (V5). |
| Playwright office E2E | Not started | Cover command/move/meeting/reconnect (V6). |
| Mobile touch gestures | Partial/untested | Add pointer/touch handling and test (V4). |
| Real provider/social execution in office | Blocked external | Configure keys/OAuth and validate events end to end. |

## Dependency and risk notes

- AI task execution requires provider keys. Without them, commands create real tasks but
  execution fails or waits for configuration; the office must show that honestly.
- Social publishing requires platform OAuth credentials and approvals. The office only
  reports real adapter outcomes.
- FFmpeg is not installed locally, so media-rendering task types cannot be validated here.
- Redis and Docker are unavailable in this environment; V3 cannot be tested locally until
  they are available.
- Deployment remains blocked by hosting/access constraints; the office runs locally now and
  is ready for staging once the existing deployment path is available.
