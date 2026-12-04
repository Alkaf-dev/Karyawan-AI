# Office Database Schema

Date: 2026-12-03
Migration: `a02d2b34e0a6_add_virtual_office_schema.py` (revision parent `944e60506dad`)
Engine: SQLAlchemy 2 models in `backend/app/models/office.py`

## Overview

The virtual office uses 16 tables. The physical map, employee identity, runtime state,
movement requests, collaboration records and the append-only event log are separate so that
the renderer can rebuild its view without treating animation state as business truth.

```text
businesses 1---1 office_buildings 1---n office_floors
office_floors 1---n office_rooms 1---n office_tiles
office_floors 1---n office_objects
office_rooms 1---n employee_workstations
office_rooms 1---n office_employees        (assignment, nullable)
office_employees 1---1 employee_appearances
office_employees 1---1 employee_positions
office_employees 1---1 employee_states
office_employees 1---n employee_movements
office_employees 1---n office_meeting_participants n---1 office_meetings
businesses 1---n office_interactions
businesses 1---n office_scenarios
businesses 1---n office_events             (append-only, sequence ordered)
office_employees n---1 ai_agents           (one office employee per agent)
```

All business-owned tables cascade from `businesses.id`. Map-owned rows cascade from
`office_floors.id` and `office_rooms.id`. Deleting a business removes its office data.
Foreign keys to `tasks`, `users` and `ai_agents` use `SET NULL` where history should survive
deletion of the referenced record.

## Physical world

### `office_buildings`

One active building per business.

| Column | Type | Notes |
| --- | --- | --- |
| `id` | UUID PK | |
| `business_id` | UUID FK -> `businesses.id` | `ON DELETE CASCADE`; unique with `uq_office_building_business` |
| `name` | varchar(200) | Defaults to `"{business.name} HQ"` |
| `theme` | varchar(80) | `neo-business` |
| `width`, `height` | integer | Start at 41 x 25; expansion grows height |
| `status` | varchar(30) | `active` by default, indexed |
| `config` | JSON | Holds `expansion_count` |
| `created_at`, `updated_at` | timestamps | Mixin columns |

### `office_floors`

| Column | Type | Notes |
| --- | --- | --- |
| `id` | UUID PK | |
| `building_id` | UUID FK -> `office_buildings.id` | Cascade; unique with `level` |
| `name` | varchar(160) | `Operations Floor` |
| `level` | integer | Starts at 1 |
| `width`, `height` | integer | Synced with the building on expansion |
| `status` | varchar(30) | Indexed |
| `layout` | JSON | Reserved metadata; tiles are stored separately |

### `office_rooms`

| Column | Type | Notes |
| --- | --- | --- |
| `id` | UUID PK | |
| `business_id` | UUID FK | Cascade |
| `floor_id` | UUID FK | Cascade; unique with `key` |
| `key` | varchar(80) | Stable identifier such as `reception` or `innovation-lab-1` |
| `name`, `zone_type`, `department_key` | strings | Display and routing metadata |
| `description`, `icon`, `color` | display metadata | |
| `x`, `y`, `width`, `height` | integer | Grid coordinates; seed rooms are 7 x 7 |
| `capacity` | integer | 8 seats by default |
| `status` | varchar(30) | Indexed |
| `is_expandable` | boolean | True for owner-added rooms |
| `config` | JSON | Includes `floor_color` |

Indexes: `(business_id, key)` and `floor_id`; uniqueness on `(floor_id, key)`.

### `office_tiles`

One row per walkable grid cell.

| Column | Type | Notes |
| --- | --- | --- |
| `id` | UUID PK | |
| `floor_id` | UUID FK | Cascade; indexed |
| `room_id` | UUID FK -> `office_rooms.id` | Nullable for corridors; cascade |
| `x`, `y` | integer | Unique with `floor_id` |
| `tile_type` | varchar(40) | `room_floor`, `corridor` or `door` |
| `material`, `color` | strings | Renderer hints |
| `is_walkable` | boolean | Drives the client A* grid |
| `config` | JSON | Reserved |

Index: `(floor_id, tile_type)`.

### `office_objects`

Static furniture and fixtures, such as desks, sofas, plants, servers, cameras and
whiteboards. They are visual only and do not modify walkability.

Key columns: `floor_id`, nullable `room_id`, `object_type`, `key`, `name`, `x`, `y`,
`width`, `height`, `is_interactive`, `interaction_type`, `status`, `config`. Uniqueness:
`(floor_id, key)`.

### `employee_workstations`

| Column | Type | Notes |
| --- | --- | --- |
| `id` | UUID PK | |
| `room_id` | UUID FK | Cascade; indexed |
| `key` | varchar(80) | Unique per room |
| `name` | varchar(160) | |
| `x`, `y` | integer | Grid position |
| `facing` | varchar(10) | `south` by default |
| `object_type` | varchar(80) | `desk` |
| `status` | varchar(30) | `available` by default |

There is deliberately no `employee_id` column here. The assignment lives on
`office_employees.workstation_id`, which avoids a circular foreign key and lets a
workstation exist before an employee is seated.

## People and runtime state

### `office_employees`

The business-scoped projection of an `ai_agents` row.

| Column | Type | Notes |
| --- | --- | --- |
| `id` | UUID PK | Office employee id |
| `business_id` | UUID FK | Cascade |
| `agent_id` | UUID FK -> `ai_agents.id` | Cascade; unique with `business_id` (`uq_office_employee_agent`) |
| `room_id` | UUID FK -> `office_rooms.id` | Nullable; set null on room deletion |
| `workstation_id` | UUID FK -> `employee_workstations.id` | Nullable; set null on deletion |
| `display_name` | varchar(160) | Defaults from the agent name |
| `role_title` | varchar(160) | |
| `department_key` | varchar(80) | Indexed |
| `employment_status` | varchar(30) | `active` by default, indexed |
| `hired_at` | timestamp | |
| `created_at`, `updated_at` | timestamps | |

Index: `(business_id, room_id)`. One employee per agent per business.

### `employee_appearances`

One row per employee; deterministic defaults derived from the role key. Columns:
`sprite_key` (default `procedural-employee`), `body_color`, `accent_color`, `hair_color`,
`shirt_color`, `skin_tone`, `accessory`, `scale` (`Numeric(4,2)`, API serialized as float).
Unique on `employee_id`. This is the future integration point for final sprite packs.

### `employee_positions`

One row per employee. Stores authoritative server position, not the animation trail.

| Column | Type | Notes |
| --- | --- | --- |
| `employee_id` | UUID FK | Unique; cascade |
| `x`, `y` | `Numeric(8,3)` | Current position in tile units |
| `target_x`, `target_y` | `Numeric(8,3)` nullable | Last requested destination |
| `facing` | varchar(10) | |
| `is_moving` | boolean | Set true on movement request; cleared by later logic |
| `version` | integer | Incremented on movement request |
| `last_moved_at` | timestamp | |

API responses convert these coordinates to JSON numbers.

### `employee_states`

One row per employee. This is a materialized view of real task activity, used for fast
snapshots.

| Column | Type | Notes |
| --- | --- | --- |
| `employee_id` | UUID FK | Unique; cascade |
| `state` | varchar(40) | `IDLE`, `THINKING`, `WORKING`, `RESEARCHING`, `IN_MEETING`, `WAITING_APPROVAL`, `ERROR`, `PAUSED`, etc.; indexed |
| `previous_state` | varchar(40) | |
| `task_id` | UUID FK -> `tasks.id` | Nullable; set null on deletion |
| `activity` | varchar(300) | Short label |
| `progress` | integer nullable | 0-100 when known |
| `detail` | varchar(1000) | |
| `updated_at` | timestamp | Auto-updated |

State is changed by explicit owner actions, meeting workflows and office events. The
snapshot builder also reconciles state from real active/recent tasks so a stale event cannot
permanently label an employee as working.

### `employee_movements`

Append-only movement requests. The client computes the A* route locally; this table records
the request, not every animated frame.

| Column | Type | Notes |
| --- | --- | --- |
| `employee_id` | UUID FK | Cascade; indexed |
| `from_x`, `from_y`, `to_x`, `to_y` | `Numeric(8,3)` | Snapshot values at request time |
| `path` | JSON | Reserved for server-computed paths |
| `reason` | varchar(200) | `owner_click`, `meeting`, etc. |
| `status` | varchar(30) | Starts `requested`, indexed |
| `started_at` | timestamp | |
| `completed_at` | timestamp nullable | |

## Collaboration and events

### `office_meetings`

Real meeting records linked to the office and optionally to a task.

Columns: `business_id`, nullable `room_id`, `organizer_user_id`, nullable `task_id`,
`title`, `agenda`, `status` (`scheduled`/`in_progress`/`completed`), `scheduled_for`,
`started_at`, `completed_at`, `summary`, `config`, timestamps. Status is indexed.

### `office_meeting_participants`

Join rows with `meeting_id`, `employee_id`, `role`, `attended`, `joined_at`, `left_at`.
Unique on `(meeting_id, employee_id)`. Both FKs cascade.

### `office_interactions`

Owner interaction audit for office actions. Columns: `business_id`, nullable
`employee_id`/`room_id`/`user_id`, `interaction_type` (`task_command`,
`office_expansion`, etc.), `request` JSON, `response` JSON, `status`, `created_at`.
These rows explain how a task or room was created; they are not the event stream.

### `office_scenarios`

Optional named scenarios for a business: `key`, `name`, `description`, `config`,
`is_active`, unique per business. Seeded empty; reserved for future scripted operating
scenarios.

### `office_events`

The append-only activity log and reconnect source.

| Column | Type | Notes |
| --- | --- | --- |
| `sequence` | integer PK, autoincrement | Global monotonic order; not per business |
| `event_id` | UUID | Unique stable id |
| `business_id` | UUID FK | Cascade; indexed |
| `event_type` | varchar(100) | Indexed, e.g. `agent.task.started` |
| `schema_version` | integer | Currently 1 |
| `agent_id` | UUID FK -> `ai_agents.id` | Nullable; set null on deletion |
| `task_id` | UUID FK -> `tasks.id` | Nullable; set null on deletion |
| `payload` | JSON | Normalized to JSON-safe values before insert |
| `created_at` | timestamp | UTC |

Index: `(business_id, sequence)`. Payloads containing `Decimal`, UUID or datetime values are
normalized by `_json_safe` before persistence; this prevents dialect-specific insert errors
such as SQLite refusing a `Decimal`.

Retention is currently unbounded. If event volume grows, archive rows by
`(business_id, created_at)` while preserving the latest snapshot sequence.

## Seeding and lifecycle

- The office is created lazily by `ensure_default_office` on the first snapshot, command or
  expansion. It is idempotent and scoped to one business.
- The seed creates 1 building, 1 floor, 15 rooms, floor/corridor/door tiles, room objects
  and 8 workstations per room.
- `_sync_employees` creates office employees only for agents already assigned to the
  business. It also creates appearance, position and state rows.
- Office expansion inserts a 7 x 7 room, 49 floor tiles, a horizontal corridor, vertical
  corridors, 8 workstations, a desk and an interaction record, then grows the floor/building
  height and records `office.room.created`.
- Meetings update participant state and, when requested, create a real task with
  `source=ai_business_city`.
- Deleting a business cascades through all office tables.

## Migrations and local verification

```powershell
cd backend
.\.venv\Scripts\python.exe -m alembic upgrade head
.\.venv\Scripts\python.exe -m alembic check
.\.venv\Scripts\python.exe -m alembic current
```

Verified on 2026-12-03:

- `alembic current` -> `a02d2b34e0a6 (head)`
- `alembic check` -> `No new upgrade operations detected`
- Local SQLite database (`backend/data/karyawan.db`) contains the 16 office tables.
- Backend tests use the same metadata via their test database, so migration and model
  definitions are exercised together.

## Rollback

`alembic downgrade 944e60506dad` drops all 16 office tables. This removes the virtual office
view and its event history but leaves businesses, agents, tasks, approvals and other domain
records intact. Back up the database before downgrading.
