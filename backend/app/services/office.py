from __future__ import annotations

import hashlib
import re
import uuid
from datetime import datetime, timezone

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.errors import NotFoundError, ValidationError
from app.models.agent import AgentDepartment, AgentPerformance, AIAgent
from app.models.business import Business
from app.models.office import (
    EmployeeAppearance,
    EmployeeMovement,
    EmployeePosition,
    EmployeeState,
    EmployeeWorkstation,
    OfficeBuilding,
    OfficeEmployee,
    OfficeEvent,
    OfficeFloor,
    OfficeInteraction,
    OfficeMeeting,
    OfficeMeetingParticipant,
    OfficeObject,
    OfficeRoom,
    OfficeScenario,
    OfficeTile,
)
from app.models.workflow import Task
from app.services.agent_registry import ensure_departments, get_agents_for_business
from app.services.office_events import record_office_event
from app.services.office_placements import list_placements

FLOOR_COLORS = {
    "research": "#112a32",
    "business_development": "#172a35",
    "content": "#1b2536",
    "graphic_design": "#292238",
    "video_production": "#2b2027",
    "social_media": "#102c2d",
    "youtube": "#2c1c1c",
    "monetization": "#2c2816",
    "finance": "#122c25",
    "quality_assurance": "#262218",
    "server_room": "#151c29",
    "employee_lounge": "#1d2a21",
    "executive": "#232b1c",
    "reception": "#182b2e",
    "meeting": "#202b31",
    "expansion": "#202b31",
}

ROOM_SPECS: list[dict] = [
    {
        "key": "reception",
        "name": "Reception",
        "zone_type": "lobby",
        "department_key": None,
        "icon": "concierge-bell",
        "color": "#5eead4",
        "x": 1,
        "y": 1,
        "description": "The front door of AI Business City and the owner's entry point.",
    },
    {
        "key": "research",
        "name": "Research Department",
        "zone_type": "department",
        "department_key": "market_research",
        "icon": "telescope",
        "color": "#38bdf8",
        "x": 9,
        "y": 1,
        "description": "Market, trend, competitor and audience intelligence.",
    },
    {
        "key": "business_development",
        "name": "Business Development",
        "zone_type": "department",
        "department_key": "business_development",
        "icon": "chart-no-axes-combined",
        "color": "#a3e635",
        "x": 17,
        "y": 1,
        "description": "Opportunity design, strategy and growth experiments.",
    },
    {
        "key": "meeting_room",
        "name": "Meeting Room",
        "zone_type": "meeting",
        "department_key": "executive",
        "icon": "users-round",
        "color": "#fbbf24",
        "x": 25,
        "y": 1,
        "description": "Leadership meetings, decisions and cross-department planning.",
    },
    {
        "key": "ceo_hq",
        "name": "CEO Headquarters",
        "zone_type": "office",
        "department_key": "executive",
        "icon": "crown",
        "color": "#bef264",
        "x": 33,
        "y": 1,
        "description": "The AI CEO and COO coordinate the autonomous workforce here.",
    },
    {
        "key": "content",
        "name": "Content Department",
        "zone_type": "department",
        "department_key": "content",
        "icon": "pen-line",
        "color": "#c4b5fd",
        "x": 1,
        "y": 9,
        "description": "Strategy, scripts, copy, SEO and editorial quality.",
    },
    {
        "key": "graphic_design",
        "name": "Graphic Design Studio",
        "zone_type": "studio",
        "department_key": "creative",
        "icon": "palette",
        "color": "#f0abfc",
        "x": 9,
        "y": 9,
        "description": "Brand systems, graphics and thumbnail production.",
    },
    {
        "key": "video_production",
        "name": "Video Production Studio",
        "zone_type": "studio",
        "department_key": "creative",
        "icon": "clapperboard",
        "color": "#fda4af",
        "x": 17,
        "y": 9,
        "description": "Production, editing, voice-over and subtitles.",
    },
    {
        "key": "social_media",
        "name": "Social Media Department",
        "zone_type": "department",
        "department_key": "social_media",
        "icon": "share-2",
        "color": "#2dd4bf",
        "x": 25,
        "y": 9,
        "description": "TikTok, Instagram, Facebook, X and Pinterest operations.",
    },
    {
        "key": "youtube",
        "name": "YouTube Department",
        "zone_type": "department",
        "department_key": "social_media",
        "icon": "play-square",
        "color": "#fb7185",
        "x": 33,
        "y": 9,
        "description": "YouTube publishing, metadata and channel operations.",
    },
    {
        "key": "monetization",
        "name": "Monetization Department",
        "zone_type": "department",
        "department_key": "monetization",
        "icon": "badge-dollar-sign",
        "color": "#facc15",
        "x": 1,
        "y": 17,
        "description": "Affiliates, sponsorships, products and conversion.",
    },
    {
        "key": "finance",
        "name": "Finance Department",
        "zone_type": "department",
        "department_key": "finance",
        "icon": "landmark",
        "color": "#4ade80",
        "x": 9,
        "y": 17,
        "description": "Budget, expenses, revenue and profitability controls.",
    },
    {
        "key": "quality_assurance",
        "name": "Quality Assurance Department",
        "zone_type": "department",
        "department_key": "quality_assurance",
        "icon": "shield-check",
        "color": "#fde68a",
        "x": 17,
        "y": 17,
        "description": "Fact-checking, compliance and final quality gates.",
    },
    {
        "key": "server_room",
        "name": "Server Room",
        "zone_type": "infrastructure",
        "department_key": "quality_assurance",
        "icon": "server",
        "color": "#60a5fa",
        "x": 25,
        "y": 17,
        "description": "Technical QA and the systems that keep the city running.",
    },
    {
        "key": "employee_lounge",
        "name": "Employee Lounge",
        "zone_type": "lounge",
        "department_key": None,
        "icon": "coffee",
        "color": "#86efac",
        "x": 33,
        "y": 17,
        "description": "A quiet place between tasks, meetings and new ideas.",
    },
]

ROLE_ROOM_OVERRIDES: dict[str, str] = {
    "business_opportunity_analyst": "business_development",
    "brand_manager": "business_development",
    "content_director": "content",
    "content_quality_reviewer": "quality_assurance",
    "copyright_compliance_reviewer": "quality_assurance",
    "platform_policy_reviewer": "quality_assurance",
    "technical_qa_agent": "server_room",
    "graphic_designer": "graphic_design",
    "thumbnail_designer": "graphic_design",
    "video_producer": "video_production",
    "video_editor": "video_production",
    "voiceover_producer": "video_production",
    "subtitle_specialist": "video_production",
    "youtube_manager": "youtube",
    "tiktok_manager": "social_media",
    "instagram_manager": "social_media",
    "facebook_manager": "social_media",
    "x_manager": "social_media",
    "pinterest_manager": "social_media",
    "affiliate_manager": "monetization",
    "advertising_revenue_analyst": "monetization",
    "sponsorship_manager": "monetization",
    "digital_product_manager": "monetization",
    "conversion_optimizer": "monetization",
    "revenue_analyst": "monetization",
    "financial_controller": "finance",
    "expense_analyst": "finance",
    "budget_manager": "finance",
    "profitability_analyst": "finance",
    "ceo": "ceo_hq",
    "coo": "ceo_hq",
}

DEPARTMENT_ROOM_MAP: dict[str, str] = {
    "executive": "ceo_hq",
    "market_research": "research",
    "business_development": "business_development",
    "content": "content",
    "creative": "graphic_design",
    "social_media": "social_media",
    "monetization": "monetization",
    "finance": "finance",
    "quality_assurance": "quality_assurance",
}

TASK_STATE_MAP: dict[str, str] = {
    "market_research": "RESEARCHING",
    "research": "RESEARCHING",
    "trend_research": "RESEARCHING",
    "competitor_analysis": "RESEARCHING",
    "audience_research": "RESEARCHING",
    "opportunity_analysis": "THINKING",
    "strategy": "THINKING",
    "business_plan": "THINKING",
    "growth_strategy": "THINKING",
    "brand_identity": "DESIGNING",
    "content_plan": "THINKING",
    "ideation": "THINKING",
    "calendar_planning": "THINKING",
    "script": "WRITING",
    "copy": "WRITING",
    "seo": "WRITING",
    "storytelling": "WRITING",
    "fact_check": "RESEARCHING",
    "thumbnail": "DESIGNING",
    "image_generation": "DESIGNING",
    "video_production": "RECORDING",
    "video_editing": "EDITING",
    "tts": "RECORDING",
    "subtitles": "EDITING",
    "quality_review": "THINKING",
    "qa": "THINKING",
    "compliance": "THINKING",
    "platform_policy": "THINKING",
    "technical_qa": "THINKING",
    "meeting": "IN_MEETING",
    "executive_report": "THINKING",
    "operations": "COLLABORATING",
    "analytics_review": "THINKING",
    "content_calendar": "THINKING",
    "content_ideas": "THINKING",
    "content_repurpose": "WRITING",
    "publishing": "WORKING",
}

WORKSTATION_OFFSETS: list[tuple[int, int]] = [
    (1, 1),
    (3, 1),
    (5, 1),
    (1, 3),
    (5, 3),
    (1, 5),
    (3, 5),
    (5, 5),
]

ROOM_OBJECTS: dict[str, list[tuple[str, str, int, int, int, int, bool, str]]] = {
    "reception": [
        ("reception_desk", "Reception desk", 3, 2, 2, 1, True, "directory"),
        ("sofa", "Waiting sofa", 1, 5, 2, 1, False, ""),
        ("plant", "Welcome plant", 5, 1, 1, 1, False, ""),
    ],
    "research": [
        ("research_table", "Signal wall", 3, 3, 2, 1, True, "research"),
        ("bookshelf", "Research archive", 1, 1, 1, 2, False, ""),
    ],
    "business_development": [
        ("strategy_board", "Strategy board", 3, 2, 2, 1, True, "strategy"),
        ("plant", "Focus plant", 5, 5, 1, 1, False, ""),
    ],
    "meeting_room": [
        ("meeting_table", "Leadership table", 3, 3, 3, 2, True, "meeting"),
        ("screen", "Wall screen", 3, 1, 2, 1, False, ""),
    ],
    "ceo_hq": [
        ("executive_desk", "CEO desk", 3, 2, 2, 1, True, "executive"),
        ("bookshelf", "Strategy library", 1, 1, 1, 2, False, ""),
        ("plant", "Corner plant", 5, 5, 1, 1, False, ""),
    ],
    "content": [
        ("writing_table", "Editorial table", 3, 3, 2, 1, True, "content"),
        ("whiteboard", "Story wall", 3, 1, 2, 1, False, ""),
    ],
    "graphic_design": [
        ("drafting_table", "Design table", 3, 3, 2, 1, True, "design"),
        ("display", "Color wall", 3, 1, 2, 1, False, ""),
    ],
    "video_production": [
        ("camera", "Production camera", 3, 4, 1, 1, True, "record"),
        ("screen", "Edit bay", 3, 1, 2, 1, True, "video"),
        ("studio_light", "Studio light", 5, 1, 1, 1, False, ""),
    ],
    "social_media": [
        ("social_dashboard", "Channel dashboard", 3, 2, 2, 1, True, "social"),
        ("plant", "Social plant", 5, 5, 1, 1, False, ""),
    ],
    "youtube": [
        ("studio_light", "YouTube light", 2, 1, 1, 1, False, ""),
        ("camera", "YouTube camera", 3, 3, 1, 1, True, "record"),
        ("screen", "Channel screen", 4, 1, 1, 1, False, ""),
    ],
    "monetization": [
        ("revenue_board", "Revenue board", 3, 2, 2, 1, True, "revenue"),
        ("plant", "Growth plant", 5, 5, 1, 1, False, ""),
    ],
    "finance": [
        ("finance_desk", "Finance desk", 3, 3, 2, 1, True, "finance"),
        ("safe", "Revenue safe", 5, 1, 1, 1, False, ""),
    ],
    "quality_assurance": [
        ("qa_board", "QA gate", 3, 2, 2, 1, True, "qa"),
        ("checklist", "Compliance wall", 3, 1, 2, 1, False, ""),
    ],
    "server_room": [
        ("server_rack", "Compute rack A", 2, 2, 1, 2, True, "systems"),
        ("server_rack", "Compute rack B", 4, 2, 1, 2, True, "systems"),
        ("status_monitor", "System monitor", 3, 1, 1, 1, True, "systems"),
    ],
    "employee_lounge": [
        ("sofa", "Lounge sofa", 2, 3, 2, 1, False, ""),
        ("coffee_machine", "Coffee machine", 5, 1, 1, 1, True, "coffee"),
        ("plant", "Lounge plant", 1, 1, 1, 1, False, ""),
    ],
}

APPEARANCE_PALETTES: list[dict[str, str]] = [
    {
        "body_color": "#134e4a",
        "accent_color": "#5eead4",
        "hair_color": "#111827",
        "shirt_color": "#0f766e",
        "skin_tone": "#d6a77a",
    },
    {
        "body_color": "#312e81",
        "accent_color": "#a5b4fc",
        "hair_color": "#3f2a1d",
        "shirt_color": "#4338ca",
        "skin_tone": "#f1c27d",
    },
    {
        "body_color": "#3f1d38",
        "accent_color": "#f0abfc",
        "hair_color": "#0f172a",
        "shirt_color": "#9d174d",
        "skin_tone": "#c68642",
    },
    {
        "body_color": "#3b2f14",
        "accent_color": "#fde047",
        "hair_color": "#1c1917",
        "shirt_color": "#854d0e",
        "skin_tone": "#8d5524",
    },
    {
        "body_color": "#172554",
        "accent_color": "#7dd3fc",
        "hair_color": "#78350f",
        "shirt_color": "#1d4ed8",
        "skin_tone": "#e0ac69",
    },
    {
        "body_color": "#1e293b",
        "accent_color": "#bef264",
        "hair_color": "#0f172a",
        "shirt_color": "#065f46",
        "skin_tone": "#ffdbac",
    },
]


#: After finishing a task an employee walks to the CEO's desk to hand in the report, then returns.
#: The state lasts this long at most (the 3D view times the walk itself); a new task replaces it.
REPORTING_STATE = "REPORTING"
REPORTING_SECONDS = 90
#: Leadership in the CEO room does not report to itself.
REPORTING_EXEMPT_ROLES = {"ceo", "coo"}


def _reporting_fresh(row: "EmployeeState") -> bool:
    if row.state != REPORTING_STATE or not row.updated_at:
        return False
    updated = row.updated_at if row.updated_at.tzinfo else row.updated_at.replace(tzinfo=timezone.utc)
    return (_utcnow() - updated).total_seconds() < REPORTING_SECONDS


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _room_map(rooms: list[OfficeRoom]) -> dict[str, OfficeRoom]:
    return {room.key: room for room in rooms}


def _hash_int(value: str, modulo: int) -> int:
    digest = hashlib.sha1(value.encode("utf-8")).hexdigest()
    return int(digest[:8], 16) % modulo


def _appearance_for(role_key: str) -> dict:
    palette = APPEARANCE_PALETTES[_hash_int(role_key, len(APPEARANCE_PALETTES))]
    accessory = ""
    if role_key in {"video_producer", "video_editor", "voiceover_producer", "subtitle_specialist"}:
        accessory = "headphones"
    elif role_key in {"financial_controller", "expense_analyst", "budget_manager", "profitability_analyst"}:
        accessory = "glasses"
    elif role_key in {"graphic_designer", "thumbnail_designer"}:
        accessory = "beret"
    elif role_key in {"ceo", "coo"}:
        accessory = "headset"
    elif "manager" in role_key:
        accessory = "badge"
    return {
        **palette,
        "sprite_key": "procedural-employee-v1",
        "accessory": accessory,
        "scale": 1.0,
    }


def _room_for_agent(db: Session, agent: AIAgent) -> str:
    if agent.role_key in ROLE_ROOM_OVERRIDES:
        return ROLE_ROOM_OVERRIDES[agent.role_key]
    if agent.department_id:
        department = db.get(AgentDepartment, agent.department_id)
        if department and department.key in DEPARTMENT_ROOM_MAP:
            return DEPARTMENT_ROOM_MAP[department.key]
    return "employee_lounge"


def room_state_for_task(task: Task | None) -> tuple[str, str]:
    if not task:
        return "IDLE", ""
    if task.status == "awaiting_approval":
        return "WAITING_APPROVAL", f"Awaiting approval: {task.title}"
    if task.status == "running":
        return TASK_STATE_MAP.get(task.task_type, "WORKING"), task.title
    if task.status == "pending":
        return "THINKING", f"Queued: {task.title}"
    if task.status == "failed":
        return "ERROR", task.error or f"Task failed: {task.title}"
    return "IDLE", ""


def _latest_open_task(db: Session, agent_id: uuid.UUID, business_id: uuid.UUID) -> Task | None:
    return db.scalar(
        select(Task)
        .where(
            Task.business_id == business_id,
            Task.assigned_agent_id == agent_id,
            Task.status.in_(["running", "awaiting_approval", "pending"]),
        )
        .order_by(Task.updated_at.desc())
        .limit(1)
    )


def _latest_task(db: Session, agent_id: uuid.UUID, business_id: uuid.UUID) -> Task | None:
    return db.scalar(
        select(Task)
        .where(Task.business_id == business_id, Task.assigned_agent_id == agent_id)
        .order_by(Task.updated_at.desc())
        .limit(1)
    )


def _state_from_active_task(db: Session, employee: OfficeEmployee, agent: AIAgent) -> tuple[str, str, Task | None]:
    if agent.status != "active":
        return "IDLE", f"Employee is {agent.status} by owner policy.", None
    active_meeting = db.scalar(
        select(OfficeMeetingParticipant)
        .join(OfficeMeeting, OfficeMeeting.id == OfficeMeetingParticipant.meeting_id)
        .where(
            OfficeMeetingParticipant.employee_id == employee.id,
            OfficeMeeting.status == "in_progress",
        )
        .limit(1)
    )
    if active_meeting:
        meeting = db.get(OfficeMeeting, active_meeting.meeting_id)
        return "IN_MEETING", meeting.title if meeting else "In a leadership meeting", None
    task = _latest_open_task(db, employee.agent_id, employee.business_id)
    state, activity = room_state_for_task(task)
    return state, activity, task


def _apply_state(
    db: Session,
    employee: OfficeEmployee,
    *,
    state: str,
    activity: str,
    task_id: uuid.UUID | None = None,
    detail: str = "",
    progress: int | None = None,
) -> EmployeeState:
    row = db.scalar(select(EmployeeState).where(EmployeeState.employee_id == employee.id))
    if not row:
        row = EmployeeState(employee_id=employee.id, state="IDLE")
        db.add(row)
        db.flush()
    if row.state != state:
        row.previous_state = row.state
    row.state = state
    row.activity = activity[:300]
    row.task_id = task_id
    row.progress = progress
    row.detail = detail[:1000]
    row.updated_at = _utcnow()
    db.add(row)
    return row


def _make_tiles(db: Session, floor: OfficeFloor, rooms: list[OfficeRoom]) -> None:
    tiles: list[OfficeTile] = []
    corridor_positions: set[tuple[int, int]] = set()
    for y in (8, 16, 24):
        for x in range(0, floor.width):
            corridor_positions.add((x, y))
    for x in (8, 16, 24, 32):
        for y in range(0, floor.height):
            corridor_positions.add((x, y))

    for x, y in sorted(corridor_positions):
        tiles.append(
            OfficeTile(
                floor_id=floor.id,
                room_id=None,
                x=x,
                y=y,
                tile_type="corridor",
                material="polished_concrete",
                color="#1b2a30" if (x + y) % 2 == 0 else "#17252b",
                is_walkable=True,
            )
        )

    for room in rooms:
        for yy in range(room.y, room.y + room.height):
            for xx in range(room.x, room.x + room.width):
                tiles.append(
                    OfficeTile(
                        floor_id=floor.id,
                        room_id=room.id,
                        x=xx,
                        y=yy,
                        tile_type="room_floor",
                        material="carpet" if room.zone_type in {"department", "office"} else "stone",
                        color=room.color,
                        is_walkable=True,
                    )
                )

    doors: list[tuple[int, int, OfficeRoom]] = []
    for room in rooms:
        if room.key == "reception":
            doors.append((room.x + 3, room.y + 6, room))
            continue
        doors.append((room.x + 3, room.y + room.height - 1, room))
        if room.y > 8:
            doors.append((room.x + 3, room.y, room))
        if room.x > 8:
            doors.append((room.x, room.y + 3, room))
        if room.x + room.width < 40:
            doors.append((room.x + room.width - 1, room.y + 3, room))

    for x, y, room in doors:
        existing = next((tile for tile in tiles if tile.x == x and tile.y == y), None)
        if existing:
            existing.tile_type = "door"
            existing.material = "glass"
            existing.color = "#5eead4"
            existing.is_walkable = True
        else:
            tiles.append(
                OfficeTile(
                    floor_id=floor.id,
                    room_id=room.id,
                    x=x,
                    y=y,
                    tile_type="door",
                    material="glass",
                    color="#5eead4",
                    is_walkable=True,
                )
            )
    db.add_all(tiles)


def _make_objects(db: Session, floor: OfficeFloor, rooms: list[OfficeRoom]) -> None:
    objects: list[OfficeObject] = []
    for room in rooms:
        specs = ROOM_OBJECTS.get(room.key)
        if not specs:
            specs = [
                ("desk", f"{room.name} desk", 3, 3, 2, 1, False, ""),
                ("plant", f"{room.name} plant", 5, 1, 1, 1, False, ""),
            ]
        for index, (object_type, name, ox, oy, width, height, interactive, interaction) in enumerate(specs):
            objects.append(
                OfficeObject(
                    floor_id=floor.id,
                    room_id=room.id,
                    object_type=object_type,
                    key=f"{room.key}-{object_type}-{index}",
                    name=name,
                    x=room.x + ox,
                    y=room.y + oy,
                    width=width,
                    height=height,
                    is_interactive=interactive,
                    interaction_type=interaction,
                    config={"label": name},
                )
            )
    db.add_all(objects)


def _make_workstations(db: Session, rooms: list[OfficeRoom]) -> dict[uuid.UUID, list[EmployeeWorkstation]]:
    by_room: dict[uuid.UUID, list[EmployeeWorkstation]] = {}
    for room in rooms:
        workstations: list[EmployeeWorkstation] = []
        for index, (ox, oy) in enumerate(WORKSTATION_OFFSETS):
            workstation = EmployeeWorkstation(
                room_id=room.id,
                key=f"{room.key}-ws-{index + 1}",
                name=f"{room.name} desk {index + 1}",
                x=room.x + ox,
                y=room.y + oy,
                facing="south",
                object_type="desk",
                status="available",
            )
            db.add(workstation)
            workstations.append(workstation)
        by_room[room.id] = workstations
    db.flush()
    return by_room


def _create_employee(
    db: Session,
    *,
    business_id: uuid.UUID,
    agent: AIAgent,
    room: OfficeRoom,
    workstation: EmployeeWorkstation,
) -> OfficeEmployee:
    department_key = ""
    if agent.department_id:
        department = db.get(AgentDepartment, agent.department_id)
        department_key = department.key if department else ""
    employee = OfficeEmployee(
        business_id=business_id,
        agent_id=agent.id,
        room_id=room.id,
        workstation_id=workstation.id,
        display_name=agent.name,
        role_title=agent.role_title,
        department_key=department_key or (room.department_key or ""),
        employment_status="active",
    )
    db.add(employee)
    db.flush()
    appearance = _appearance_for(agent.role_key)
    db.add(EmployeeAppearance(employee_id=employee.id, **appearance))
    db.add(
        EmployeePosition(
            employee_id=employee.id,
            x=workstation.x + 0.5,
            y=workstation.y + 0.9,
            target_x=None,
            target_y=None,
            facing="south",
            is_moving=False,
        )
    )
    db.add(EmployeeState(employee_id=employee.id, state="IDLE", previous_state="", activity=""))
    return employee


def _sync_employees(
    db: Session,
    *,
    business_id: uuid.UUID,
    rooms: list[OfficeRoom],
    workstations_by_room: dict[uuid.UUID, list[EmployeeWorkstation]],
) -> int:
    rooms_by_key = _room_map(rooms)
    existing = {
        employee.agent_id
        for employee in db.scalars(
            select(OfficeEmployee).where(OfficeEmployee.business_id == business_id)
        ).all()
    }
    agents = get_agents_for_business(db, business_id)
    created = 0
    for agent in agents:
        if agent.id in existing:
            continue
        room_key = _room_for_agent(db, agent)
        room = rooms_by_key.get(room_key) or rooms_by_key.get("employee_lounge") or rooms[0]
        workstations = workstations_by_room.get(room.id, [])
        used = {
            employee.workstation_id
            for employee in db.scalars(
                select(OfficeEmployee).where(
                    OfficeEmployee.business_id == business_id,
                    OfficeEmployee.room_id == room.id,
                )
            ).all()
        }
        workstation = next((item for item in workstations if item.id not in used), None)
        if not workstation:
            workstation = EmployeeWorkstation(
                room_id=room.id,
                key=f"{room.key}-ws-{len(workstations) + 1}",
                name=f"{room.name} desk {len(workstations) + 1}",
                x=room.x + 2 + (len(workstations) % 3),
                y=room.y + 3,
                facing="south",
            )
            db.add(workstation)
            db.flush()
            workstations.append(workstation)
        _create_employee(db, business_id=business_id, agent=agent, room=room, workstation=workstation)
        created += 1
    if created:
        db.commit()
    return created


def ensure_default_office(db: Session, business_id: uuid.UUID) -> OfficeBuilding:
    building = db.scalar(select(OfficeBuilding).where(OfficeBuilding.business_id == business_id))
    if building:
        return building
    business = db.get(Business, business_id)
    if not business or business.deleted_at is not None:
        raise NotFoundError("Business not found")
    ensure_departments(db)
    building = OfficeBuilding(
        business_id=business_id,
        name=f"{business.name} HQ",
        theme="neo-business",
        width=41,
        height=25,
        status="active",
        config={"tile_size": 42, "origin": "isometric", "expansion_count": 0},
    )
    db.add(building)
    db.flush()
    floor = OfficeFloor(
        building_id=building.id,
        name="Operations Floor",
        level=1,
        width=building.width,
        height=building.height,
        status="active",
        layout={"corridors": {"horizontal": [8, 16, 24], "vertical": [8, 16, 24, 32]}},
    )
    db.add(floor)
    db.flush()
    rooms: list[OfficeRoom] = []
    for spec in ROOM_SPECS:
        room = OfficeRoom(
            business_id=business_id,
            floor_id=floor.id,
            key=spec["key"],
            name=spec["name"],
            zone_type=spec["zone_type"],
            department_key=spec["department_key"],
            description=spec["description"],
            icon=spec["icon"],
            color=spec["color"],
            x=spec["x"],
            y=spec["y"],
            width=7,
            height=7,
            capacity=8,
            status="active",
            is_expandable=spec["key"] in {"employee_lounge", "reception"},
            config={"floor_color": FLOOR_COLORS.get(spec["department_key"] or spec["key"], "#202b31")},
        )
        db.add(room)
        rooms.append(room)
    db.flush()
    _make_tiles(db, floor, rooms)
    _make_objects(db, floor, rooms)
    workstations_by_room = _make_workstations(db, rooms)
    db.add(
        OfficeScenario(
            business_id=business_id,
            key="daily-operations",
            name="Daily Operations",
            description="The default AI Business City operating scenario.",
            config={"active": True, "focus": "run the business"},
            is_active=True,
        )
    )
    db.commit()
    _sync_employees(
        db,
        business_id=business_id,
        rooms=rooms,
        workstations_by_room=workstations_by_room,
    )
    record_office_event(
        db,
        business_id,
        "office.initialized",
        payload={
            "building_id": str(building.id),
            "floor_id": str(floor.id),
            "room_count": len(rooms),
            "rooms": [room.key for room in rooms],
        },
    )
    return building


def _serialize_employee(
    db: Session,
    employee: OfficeEmployee,
    agent: AIAgent,
) -> dict:
    appearance = db.scalar(
        select(EmployeeAppearance).where(EmployeeAppearance.employee_id == employee.id)
    )
    position = db.scalar(select(EmployeePosition).where(EmployeePosition.employee_id == employee.id))
    state = db.scalar(select(EmployeeState).where(EmployeeState.employee_id == employee.id))
    current_task = _latest_task(db, employee.agent_id, employee.business_id)
    performance = db.scalar(
        select(AgentPerformance).where(
            AgentPerformance.agent_id == employee.agent_id,
            AgentPerformance.business_id == employee.business_id,
            AgentPerformance.period == "all_time",
        )
    )
    return {
        "id": employee.id,
        "agent_id": employee.agent_id,
        "room_id": employee.room_id,
        "workstation_id": employee.workstation_id,
        "name": employee.display_name,
        "role_key": agent.role_key,
        "role_title": employee.role_title or agent.role_title,
        "department_key": employee.department_key,
        "seniority": agent.seniority,
        "agent_status": agent.status,
        "employment_status": employee.employment_status,
        "description": agent.description,
        "model": agent.model,
        "provider": agent.provider,
        "capabilities": agent.capabilities or [],
        "appearance": (
            {
                "sprite_key": appearance.sprite_key,
                "body_color": appearance.body_color,
                "accent_color": appearance.accent_color,
                "hair_color": appearance.hair_color,
                "shirt_color": appearance.shirt_color,
                "skin_tone": appearance.skin_tone,
                "accessory": appearance.accessory,
                "scale": float(appearance.scale or 1),
            }
            if appearance
            else None
        ),
        "position": (
            {
                "x": float(position.x or 0),
                "y": float(position.y or 0),
                "target_x": float(position.target_x) if position.target_x is not None else None,
                "target_y": float(position.target_y) if position.target_y is not None else None,
                "facing": position.facing,
                "is_moving": position.is_moving,
                "version": position.version,
            }
            if position
            else None
        ),
        "state": (
            {
                "state": state.state,
                "previous_state": state.previous_state,
                "task_id": state.task_id,
                "activity": state.activity,
                "progress": state.progress,
                "detail": state.detail,
                "updated_at": state.updated_at,
            }
            if state
            else None
        ),
        "current_task": (
            {
                "id": current_task.id,
                "title": current_task.title,
                "task_type": current_task.task_type,
                "status": current_task.status,
                "priority": current_task.priority,
                "started_at": current_task.started_at,
                "completed_at": current_task.completed_at,
                "error": current_task.error,
            }
            if current_task
            else None
        ),
        "performance": (
            {
                "tasks_completed": performance.tasks_completed,
                "tasks_failed": performance.tasks_failed,
                "avg_duration_ms": performance.avg_duration_ms,
                "total_cost_usd": float(performance.total_cost_usd or 0),
                "quality_score": float(performance.quality_score or 0),
                "business_impact_score": float(performance.business_impact_score or 0),
            }
            if performance
            else {
                "tasks_completed": 0,
                "tasks_failed": 0,
                "avg_duration_ms": 0,
                "total_cost_usd": 0.0,
                "quality_score": 0.0,
                "business_impact_score": 0.0,
            }
        ),
    }


def serialize_meeting(db: Session, meeting: OfficeMeeting) -> dict:
    participants = db.scalars(
        select(OfficeMeetingParticipant).where(
            OfficeMeetingParticipant.meeting_id == meeting.id
        )
    ).all()
    return {
        "id": meeting.id,
        "room_id": meeting.room_id,
        "task_id": meeting.task_id,
        "title": meeting.title,
        "agenda": meeting.agenda,
        "status": meeting.status,
        "scheduled_for": meeting.scheduled_for,
        "started_at": meeting.started_at,
        "completed_at": meeting.completed_at,
        "summary": meeting.summary,
        "config": meeting.config or {},
        "participants": [
            {
                "employee_id": participant.employee_id,
                "role": participant.role,
                "attended": participant.attended,
            }
            for participant in participants
        ],
    }


def build_snapshot(db: Session, business_id: uuid.UUID, *, event_limit: int = 20) -> dict:
    building = ensure_default_office(db, business_id)
    floor = db.scalar(
        select(OfficeFloor)
        .where(OfficeFloor.building_id == building.id)
        .order_by(OfficeFloor.level.asc())
        .limit(1)
    )
    if not floor:
        raise ValidationError("Office floor is missing")
    rooms = list(
        db.scalars(
            select(OfficeRoom).where(OfficeRoom.floor_id == floor.id).order_by(OfficeRoom.y, OfficeRoom.x)
        ).all()
    )
    workstations_by_room: dict[uuid.UUID, list[EmployeeWorkstation]] = {}
    for room in rooms:
        workstations_by_room[room.id] = list(
            db.scalars(
                select(EmployeeWorkstation)
                .where(EmployeeWorkstation.room_id == room.id)
                .order_by(EmployeeWorkstation.key)
            ).all()
        )
    _sync_employees(
        db,
        business_id=business_id,
        rooms=rooms,
        workstations_by_room=workstations_by_room,
    )
    employees = list(
        db.scalars(
            select(OfficeEmployee)
            .where(OfficeEmployee.business_id == business_id)
            .order_by(OfficeEmployee.display_name)
        ).all()
    )
    agent_ids = [employee.agent_id for employee in employees]
    agents = {
        agent.id: agent
        for agent in db.scalars(select(AIAgent).where(AIAgent.id.in_(agent_ids))).all()
    } if agent_ids else {}

    dirty = False
    for employee in employees:
        agent = agents.get(employee.agent_id)
        if not agent:
            continue
        active_state, activity, task = _state_from_active_task(db, employee, agent)
        state_row = db.scalar(select(EmployeeState).where(EmployeeState.employee_id == employee.id))
        if not state_row:
            state_row = EmployeeState(employee_id=employee.id, state="IDLE")
            db.add(state_row)
            dirty = True
        # a fresh report visit stands until it times out, unless new work comes in
        keep_report = active_state == "IDLE" and _reporting_fresh(state_row)
        if state_row.state not in {"IN_MEETING"} and not keep_report and (
            state_row.state != active_state
            or state_row.activity != activity[:300]
            or state_row.task_id != (task.id if task else None)
        ):
            _apply_state(
                db,
                employee,
                state=active_state,
                activity=activity,
                task_id=task.id if task else None,
                detail=task.error if task and task.status == "failed" else "",
            )
            dirty = True
    if dirty:
        db.commit()

    employee_counts: dict[uuid.UUID, int] = {}
    for employee in employees:
        if employee.room_id:
            employee_counts[employee.room_id] = employee_counts.get(employee.room_id, 0) + 1

    tiles = db.scalars(
        select(OfficeTile).where(OfficeTile.floor_id == floor.id).order_by(OfficeTile.y, OfficeTile.x)
    ).all()
    objects = db.scalars(
        select(OfficeObject).where(OfficeObject.floor_id == floor.id).order_by(OfficeObject.key)
    ).all()
    workstations = db.scalars(
        select(EmployeeWorkstation)
        .join(OfficeRoom, OfficeRoom.id == EmployeeWorkstation.room_id)
        .where(OfficeRoom.floor_id == floor.id)
        .order_by(EmployeeWorkstation.room_id, EmployeeWorkstation.key)
    ).all()
    meetings = db.scalars(
        select(OfficeMeeting)
        .where(OfficeMeeting.business_id == business_id)
        .order_by(OfficeMeeting.created_at.desc())
        .limit(10)
    ).all()
    scenarios = db.scalars(
        select(OfficeScenario).where(
            OfficeScenario.business_id == business_id, OfficeScenario.is_active.is_(True)
        )
    ).all()
    sequence = db.scalar(
        select(func.max(OfficeEvent.sequence)).where(OfficeEvent.business_id == business_id)
    ) or 0
    recent_events = list(
        db.scalars(
            select(OfficeEvent)
            .where(OfficeEvent.business_id == business_id)
            .order_by(OfficeEvent.sequence.desc())
            .limit(event_limit)
        ).all()
    )
    recent_events.reverse()

    return {
        "business_id": business_id,
        "generated_at": _utcnow(),
        "sequence": sequence,
        "building": {
            "id": building.id,
            "business_id": building.business_id,
            "name": building.name,
            "theme": building.theme,
            "width": building.width,
            "height": building.height,
            "status": building.status,
            "config": building.config or {},
        },
        "floor": {
            "id": floor.id,
            "building_id": floor.building_id,
            "name": floor.name,
            "level": floor.level,
            "width": floor.width,
            "height": floor.height,
            "status": floor.status,
            "layout": floor.layout or {},
        },
        "rooms": [
            {
                "id": room.id,
                "key": room.key,
                "name": room.name,
                "zone_type": room.zone_type,
                "department_key": room.department_key,
                "description": room.description,
                "icon": room.icon,
                "color": room.color,
                "x": room.x,
                "y": room.y,
                "width": room.width,
                "height": room.height,
                "capacity": room.capacity,
                "status": room.status,
                "is_expandable": room.is_expandable,
                "config": room.config or {},
                "employee_count": employee_counts.get(room.id, 0),
            }
            for room in rooms
        ],
        "tiles": [
            {
                "x": tile.x,
                "y": tile.y,
                "tile_type": tile.tile_type,
                "room_id": tile.room_id,
                "color": tile.color,
                "is_walkable": tile.is_walkable,
            }
            for tile in tiles
        ],
        "objects": [
            {
                "id": obj.id,
                "room_id": obj.room_id,
                "object_type": obj.object_type,
                "key": obj.key,
                "name": obj.name,
                "x": obj.x,
                "y": obj.y,
                "width": obj.width,
                "height": obj.height,
                "is_interactive": obj.is_interactive,
                "interaction_type": obj.interaction_type,
                "status": obj.status,
                "config": obj.config or {},
            }
            for obj in objects
        ],
        "workstations": [
            {
                "id": workstation.id,
                "room_id": workstation.room_id,
                "key": workstation.key,
                "name": workstation.name,
                "x": workstation.x,
                "y": workstation.y,
                "facing": workstation.facing,
                "object_type": workstation.object_type,
                "status": workstation.status,
            }
            for workstation in workstations
        ],
        "employees": [
            _serialize_employee(db, employee, agents[employee.agent_id])
            for employee in employees
            if employee.agent_id in agents
        ],
        "meetings": [serialize_meeting(db, meeting) for meeting in meetings],
        "recent_events": [
            {
                "sequence": event.sequence,
                "event_id": event.event_id,
                "event_type": event.event_type,
                "schema_version": event.schema_version,
                "business_id": event.business_id,
                "agent_id": event.agent_id,
                "task_id": event.task_id,
                "payload": event.payload or {},
                "created_at": event.created_at,
            }
            for event in recent_events
        ],
        "placements": list_placements(db, business_id),
        "scenarios": [
            {
                "id": scenario.id,
                "key": scenario.key,
                "name": scenario.name,
                "description": scenario.description,
                "config": scenario.config or {},
                "is_active": scenario.is_active,
            }
            for scenario in scenarios
        ],
        "capabilities": {
            "isometric": True,
            "websocket": True,
            "authenticated_events": True,
            "pathfinding": "client-grid-a-star",
            "sprite_mode": "procedural_placeholder",
            "final_art_assets": False,
            "employee_limit": 120,
            "event_schema_version": 1,
        },
    }


def _employee_or_404(db: Session, business_id: uuid.UUID, employee_id: uuid.UUID) -> OfficeEmployee:
    employee = db.scalar(
        select(OfficeEmployee).where(
            OfficeEmployee.id == employee_id, OfficeEmployee.business_id == business_id
        )
    )
    if not employee:
        raise NotFoundError("Office employee not found")
    return employee


def assign_task_to_employee(
    db: Session,
    *,
    business_id: uuid.UUID,
    employee_id: uuid.UUID,
    user_id: uuid.UUID,
    title: str,
    instruction: str,
    task_type: str,
    priority: str,
    execute: bool,
    extra_input: dict | None = None,
) -> dict:
    employee = _employee_or_404(db, business_id, employee_id)
    agent = db.get(AIAgent, employee.agent_id)
    if not agent:
        raise NotFoundError("Agent for this employee no longer exists")
    if agent.status != "active":
        raise ValidationError(f"{employee.display_name} is currently {agent.status}")
    task_input = {
        **(extra_input or {}),
        "instruction": instruction,
        "office_employee_id": str(employee.id),
        "source": "ai_business_city",
    }
    task = Task(
        business_id=business_id,
        title=title,
        description=instruction,
        task_type=task_type,
        priority=priority,
        status="pending",
        assigned_agent_id=agent.id,
        input=task_input,
    )
    db.add(task)
    db.flush()
    interaction = OfficeInteraction(
        business_id=business_id,
        employee_id=employee.id,
        room_id=employee.room_id,
        user_id=user_id,
        interaction_type="task_command",
        request={
            "title": title,
            "instruction": instruction,
            "task_type": task_type,
            "priority": priority,
            "execute": execute,
        },
        response={"task_id": str(task.id)},
        status="accepted",
    )
    db.add(interaction)
    _apply_state(
        db,
        employee,
        state=TASK_STATE_MAP.get(task_type, "THINKING"),
        activity=title,
        task_id=task.id,
        detail="Task assigned by the owner from AI Business City.",
    )
    db.commit()
    db.refresh(task)
    record_office_event(
        db,
        business_id,
        "agent.task.created",
        agent_id=agent.id,
        task_id=task.id,
        payload={
            "task_id": str(task.id),
            "employee_id": str(employee.id),
            "title": task.title,
            "task_type": task.task_type,
            "priority": task.priority,
            "status": task.status,
        },
    )
    execution_status = None
    error = ""
    if execute:
        from app.services.task_executor import TaskExecutor

        executed = TaskExecutor(db).execute(task.id)
        execution_status = executed.status
        error = executed.error
    db.refresh(employee)
    return {
        "task_id": task.id,
        "status": task.status,
        "employee_id": employee.id,
        "execution_status": execution_status,
        "error": error,
    }


def set_employee_status(
    db: Session,
    *,
    business_id: uuid.UUID,
    employee_id: uuid.UUID,
    status: str,
    reason: str,
) -> OfficeEmployee:
    employee = _employee_or_404(db, business_id, employee_id)
    agent = db.get(AIAgent, employee.agent_id)
    if not agent:
        raise NotFoundError("Agent for this employee no longer exists")
    agent.status = status
    db.add(agent)
    _apply_state(
        db,
        employee,
        state="IDLE" if status == "paused" else "THINKING",
        activity="Paused by owner" if status == "paused" else "Returning to work",
        detail=reason,
    )
    db.commit()
    db.refresh(employee)
    record_office_event(
        db,
        business_id,
        "agent.status.changed",
        agent_id=agent.id,
        payload={
            "employee_id": str(employee.id),
            "status": status,
            "state": "IDLE" if status == "paused" else "THINKING",
            "activity": "Paused by owner" if status == "paused" else "Returning to work",
            "detail": reason,
        },
    )
    return employee


def set_employee_appearance(
    db: Session,
    *,
    business_id: uuid.UUID,
    employee_id: uuid.UUID,
    sprite_key: str,
) -> OfficeEmployee:
    """Pick which library character an employee wears. Purely visual: the agent is untouched."""
    employee = _employee_or_404(db, business_id, employee_id)
    appearance = db.scalar(select(EmployeeAppearance).where(EmployeeAppearance.employee_id == employee.id))
    if appearance is None:
        agent = db.get(AIAgent, employee.agent_id)
        appearance = EmployeeAppearance(employee_id=employee.id, **_appearance_for(agent.role_key if agent else ""))
    appearance.sprite_key = "procedural-employee-v1" if sprite_key == "auto" else sprite_key
    db.add(appearance)
    db.commit()
    db.refresh(employee)
    record_office_event(
        db,
        business_id,
        "employee.appearance.changed",
        agent_id=employee.agent_id,
        payload={"employee_id": str(employee.id), "sprite_key": appearance.sprite_key},
    )
    return employee


def request_employee_move(
    db: Session,
    *,
    business_id: uuid.UUID,
    employee_id: uuid.UUID,
    target_x: float,
    target_y: float,
    reason: str,
) -> dict:
    employee = _employee_or_404(db, business_id, employee_id)
    position = db.scalar(select(EmployeePosition).where(EmployeePosition.employee_id == employee.id))
    if not position:
        position = EmployeePosition(employee_id=employee.id, x=0, y=0)
        db.add(position)
        db.flush()
    movement = EmployeeMovement(
        employee_id=employee.id,
        from_x=float(position.x or 0),
        from_y=float(position.y or 0),
        to_x=target_x,
        to_y=target_y,
        reason=reason,
        status="requested",
    )
    db.add(movement)
    position.target_x = target_x
    position.target_y = target_y
    position.is_moving = True
    position.version += 1
    position.last_moved_at = _utcnow()
    db.add(position)
    db.commit()
    db.refresh(movement)
    record_office_event(
        db,
        business_id,
        "agent.movement.requested",
        agent_id=employee.agent_id,
        payload={
            "employee_id": str(employee.id),
            "movement_id": str(movement.id),
            "from": {"x": float(movement.from_x or 0), "y": float(movement.from_y or 0)},
            "to": {"x": target_x, "y": target_y},
            "reason": reason,
        },
    )
    return {
        "movement_id": movement.id,
        "employee_id": employee.id,
        "target": {"x": target_x, "y": target_y},
        "status": movement.status,
    }


def create_meeting(
    db: Session,
    *,
    business_id: uuid.UUID,
    user_id: uuid.UUID,
    title: str,
    agenda: str,
    participant_ids: list[uuid.UUID],
    scheduled_for: datetime | None,
    create_task: bool,
) -> OfficeMeeting:
    meeting_room = db.scalar(
        select(OfficeRoom).where(OfficeRoom.business_id == business_id, OfficeRoom.key == "meeting_room")
    )
    employees: list[OfficeEmployee] = []
    if participant_ids:
        employees = list(
            db.scalars(
                select(OfficeEmployee).where(
                    OfficeEmployee.business_id == business_id,
                    OfficeEmployee.id.in_(participant_ids),
                )
            ).all()
        )
        if len(employees) != len(set(participant_ids)):
            raise ValidationError("One or more meeting participants are not part of this office")
    else:
        leadership = ["ceo", "coo", "content_director", "financial_controller", "growth_strategist"]
        agents = get_agents_for_business(db, business_id)
        for role in leadership:
            agent = next((item for item in agents if item.role_key == role), None)
            if agent:
                employee = db.scalar(
                    select(OfficeEmployee).where(
                        OfficeEmployee.business_id == business_id,
                        OfficeEmployee.agent_id == agent.id,
                    )
                )
                if employee:
                    employees.append(employee)
    if not employees:
        raise ValidationError("No meeting participants are available")
    task = None
    if create_task:
        coo = next((employee for employee in employees if employee.role_title.lower().startswith("chief operating")), employees[0])
        task = Task(
            business_id=business_id,
            title=f"Leadership meeting: {title}"[:300],
            description=agenda or "Leadership meeting requested by the owner in AI Business City.",
            task_type="meeting",
            priority="high",
            status="pending",
            assigned_agent_id=coo.agent_id,
            input={
                "source": "ai_business_city",
                "meeting_title": title,
                "agenda": agenda,
                "participant_employee_ids": [str(employee.id) for employee in employees],
            },
        )
        db.add(task)
        db.flush()
    meeting = OfficeMeeting(
        business_id=business_id,
        room_id=meeting_room.id if meeting_room else None,
        organizer_user_id=user_id,
        task_id=task.id if task else None,
        title=title,
        agenda=agenda,
        status="in_progress" if not scheduled_for else "scheduled",
        scheduled_for=scheduled_for,
        started_at=_utcnow() if not scheduled_for else None,
        config={"participant_count": len(employees)},
    )
    db.add(meeting)
    db.flush()
    for employee in employees:
        participant = OfficeMeetingParticipant(
            meeting_id=meeting.id,
            employee_id=employee.id,
            role="lead" if employee.agent_id == (task.assigned_agent_id if task else None) else "participant",
            attended=not bool(scheduled_for),
            joined_at=_utcnow() if not scheduled_for else None,
        )
        db.add(participant)
        if not scheduled_for:
            _apply_state(
                db,
                employee,
                state="IN_MEETING",
                activity=title,
                task_id=task.id if task else None,
                detail="In a leadership meeting requested by the owner.",
            )
            position = db.scalar(
                select(EmployeePosition).where(EmployeePosition.employee_id == employee.id)
            )
            if position and meeting_room:
                target_x = meeting_room.x + 2.5 + (len(employees) % 3)
                target_y = meeting_room.y + 3.5
                db.add(
                    EmployeeMovement(
                        employee_id=employee.id,
                        from_x=float(position.x or 0),
                        from_y=float(position.y or 0),
                        to_x=target_x,
                        to_y=target_y,
                        reason="meeting",
                        status="requested",
                    )
                )
                position.target_x = target_x
                position.target_y = target_y
                position.is_moving = True
                position.last_moved_at = _utcnow()
                db.add(position)
    db.commit()
    db.refresh(meeting)
    record_office_event(
        db,
        business_id,
        "agent.meeting.started" if not scheduled_for else "agent.meeting.scheduled",
        task_id=task.id if task else None,
        payload={
            "meeting_id": str(meeting.id),
            "title": meeting.title,
            "status": meeting.status,
            "task_id": str(task.id) if task else None,
            "participant_employee_ids": [str(employee.id) for employee in employees],
            "room_id": str(meeting.room_id) if meeting.room_id else None,
        },
    )
    return meeting


def complete_meeting(
    db: Session,
    *,
    business_id: uuid.UUID,
    meeting_id: uuid.UUID,
    summary: str,
) -> OfficeMeeting:
    meeting = db.scalar(
        select(OfficeMeeting).where(
            OfficeMeeting.id == meeting_id, OfficeMeeting.business_id == business_id
        )
    )
    if not meeting:
        raise NotFoundError("Meeting not found")
    if meeting.status in {"completed", "cancelled"}:
        raise ValidationError(f"Meeting is already {meeting.status}")
    meeting.status = "completed"
    meeting.completed_at = _utcnow()
    meeting.summary = summary
    db.add(meeting)
    participants = db.scalars(
        select(OfficeMeetingParticipant).where(
            OfficeMeetingParticipant.meeting_id == meeting.id
        )
    ).all()
    for participant in participants:
        participant.left_at = _utcnow()
        db.add(participant)
        employee = db.get(OfficeEmployee, participant.employee_id)
        if employee:
            _apply_state(
                db,
                employee,
                state="IDLE",
                activity="Returned from meeting",
                detail=summary[:1000],
            )
    db.commit()
    db.refresh(meeting)
    record_office_event(
        db,
        business_id,
        "agent.meeting.completed",
        task_id=meeting.task_id,
        payload={
            "meeting_id": str(meeting.id),
            "title": meeting.title,
            "summary": summary,
            "task_id": str(meeting.task_id) if meeting.task_id else None,
        },
    )
    return meeting


def expand_office(
    db: Session,
    *,
    business_id: uuid.UUID,
    user_id: uuid.UUID,
    name: str,
    zone_type: str,
    department_key: str | None,
    color: str,
    icon: str,
) -> tuple[OfficeRoom, dict]:
    ensure_default_office(db, business_id)
    building = db.scalar(select(OfficeBuilding).where(OfficeBuilding.business_id == business_id))
    if not building:
        raise NotFoundError("Office not found")
    floor = db.scalar(
        select(OfficeFloor)
        .where(OfficeFloor.building_id == building.id)
        .order_by(OfficeFloor.level.asc())
        .limit(1)
    )
    if not floor:
        raise ValidationError("Office floor is missing")
    config = dict(building.config or {})
    index = int(config.get("expansion_count", 0))
    row = index // 5
    column = index % 5
    x = 1 + column * 8
    y = 25 + row * 8
    corridor_y = y - 1
    base_key = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-") or "expansion"
    key = f"{base_key}-{index + 1}"
    existing_keys = set(
        db.scalars(select(OfficeRoom.key).where(OfficeRoom.floor_id == floor.id)).all()
    )
    while key in existing_keys:
        index += 1
        key = f"{base_key}-{index + 1}"
    room = OfficeRoom(
        business_id=business_id,
        floor_id=floor.id,
        key=key,
        name=name,
        zone_type=zone_type,
        department_key=department_key,
        description="A new wing added by the owner.",
        icon=icon,
        color=color,
        x=x,
        y=y,
        width=7,
        height=7,
        capacity=8,
        status="active",
        is_expandable=True,
        config={"floor_color": FLOOR_COLORS.get(department_key or zone_type, "#202b31")},
    )
    db.add(room)
    db.flush()
    for yy in range(y, y + 7):
        for xx in range(x, x + 7):
            db.add(
                OfficeTile(
                    floor_id=floor.id,
                    room_id=room.id,
                    x=xx,
                    y=yy,
                    tile_type="room_floor",
                    material="carpet",
                    color=color,
                    is_walkable=True,
                )
            )
    for xx in range(0, floor.width):
        existing = db.scalar(
            select(OfficeTile).where(OfficeTile.floor_id == floor.id, OfficeTile.x == xx, OfficeTile.y == corridor_y)
        )
        if not existing:
            db.add(
                OfficeTile(
                    floor_id=floor.id,
                    room_id=None,
                    x=xx,
                    y=corridor_y,
                    tile_type="corridor",
                    material="polished_concrete",
                    color="#17252b",
                    is_walkable=True,
                )
            )
    for corridor_x in (8, 16, 24, 32):
        for yy in range(24, corridor_y + 1):
            existing = db.scalar(
                select(OfficeTile).where(
                    OfficeTile.floor_id == floor.id, OfficeTile.x == corridor_x, OfficeTile.y == yy
                )
            )
            if not existing:
                db.add(
                    OfficeTile(
                        floor_id=floor.id,
                        room_id=None,
                        x=corridor_x,
                        y=yy,
                        tile_type="corridor",
                        material="polished_concrete",
                        color="#17252b",
                        is_walkable=True,
                    )
                )
    db.flush()
    door_tile = db.scalar(
        select(OfficeTile).where(
            OfficeTile.floor_id == floor.id, OfficeTile.x == x + 3, OfficeTile.y == y
        )
    )
    if door_tile:
        door_tile.tile_type = "door"
        door_tile.material = "glass"
        door_tile.color = "#5eead4"
        door_tile.is_walkable = True
        db.add(door_tile)
    else:
        db.add(
            OfficeTile(
                floor_id=floor.id,
                room_id=room.id,
                x=x + 3,
                y=y,
                tile_type="door",
                material="glass",
                color="#5eead4",
                is_walkable=True,
            )
        )
    db.add(
        OfficeObject(
            floor_id=floor.id,
            room_id=room.id,
            object_type="desk",
            key=f"{key}-desk-1",
            name=f"{name} desk",
            x=x + 3,
            y=y + 3,
            width=2,
            height=1,
            config={"label": name},
        )
    )
    for index_offset, (ox, oy) in enumerate(WORKSTATION_OFFSETS):
        db.add(
            EmployeeWorkstation(
                room_id=room.id,
                key=f"{key}-ws-{index_offset + 1}",
                name=f"{name} desk {index_offset + 1}",
                x=x + ox,
                y=y + oy,
                facing="south",
                object_type="desk",
                status="available",
            )
        )
    floor.height = max(floor.height, y + 7)
    building.height = max(building.height, y + 7)
    config["expansion_count"] = index + 1
    building.config = config
    db.add(floor)
    db.add(building)
    db.add(
        OfficeInteraction(
            business_id=business_id,
            room_id=room.id,
            user_id=user_id,
            interaction_type="office_expansion",
            request={"name": name, "zone_type": zone_type, "department_key": department_key},
            response={"room_id": str(room.id), "key": room.key},
            status="completed",
        )
    )
    db.commit()
    db.refresh(room)
    record_office_event(
        db,
        business_id,
        "office.room.created",
        payload={
            "room_id": str(room.id),
            "key": room.key,
            "name": room.name,
            "zone_type": room.zone_type,
            "department_key": room.department_key,
        },
    )
    return room, build_snapshot(db, business_id)


def _business_has_ceo(db: Session, business_id: uuid.UUID) -> bool:
    return (
        db.scalar(
            select(OfficeEmployee.id)
            .join(AIAgent, AIAgent.id == OfficeEmployee.agent_id)
            .where(OfficeEmployee.business_id == business_id, AIAgent.role_key == "ceo")
            .limit(1)
        )
        is not None
    )


def update_employee_state_for_event(
    db: Session,
    *,
    business_id: uuid.UUID,
    event_type: str,
    agent_id: uuid.UUID | None,
    task_id: uuid.UUID | None,
    payload: dict,
) -> None:
    if not agent_id:
        return
    employee = db.scalar(
        select(OfficeEmployee).where(
            OfficeEmployee.business_id == business_id, OfficeEmployee.agent_id == agent_id
        )
    )
    if not employee:
        return
    if event_type == "agent.task.started":
        task_type = str(payload.get("task_type") or "general")
        _apply_state(
            db,
            employee,
            state=TASK_STATE_MAP.get(task_type, "WORKING"),
            activity=str(payload.get("title") or "")[:300],
            task_id=task_id,
        )
    elif event_type == "agent.task.progress":
        task_type = str(payload.get("task_type") or "general")
        _apply_state(
            db,
            employee,
            state=TASK_STATE_MAP.get(task_type, "WORKING"),
            activity=str(payload.get("title") or payload.get("activity") or "")[:300],
            task_id=task_id,
            progress=payload.get("progress"),
        )
    elif event_type == "agent.task.completed":
        title = str(payload.get("title") or "")
        agent = db.get(AIAgent, agent_id)
        reports = (
            agent is not None
            and agent.role_key not in REPORTING_EXEMPT_ROLES
            and _business_has_ceo(db, business_id)
        )
        _apply_state(
            db,
            employee,
            state=REPORTING_STATE if reports else "IDLE",
            activity=(f"Reporting to the CEO: {title}" if title else "Reporting to the CEO") if reports else "Task complete",
            task_id=task_id,
            detail=title[:1000],
        )
    elif event_type == "agent.task.failed":
        _apply_state(
            db,
            employee,
            state="ERROR",
            activity="Task failed",
            task_id=task_id,
            detail=str(payload.get("error") or "")[:1000],
        )
    elif event_type == "agent.status.changed":
        state = str(payload.get("state") or "IDLE")
        _apply_state(
            db,
            employee,
            state=state,
            activity=str(payload.get("activity") or "")[:300],
            task_id=task_id,
            detail=str(payload.get("detail") or "")[:1000],
        )
    elif event_type == "agent.meeting.started":
        _apply_state(
            db,
            employee,
            state="IN_MEETING",
            activity=str(payload.get("title") or "Leadership meeting")[:300],
            task_id=task_id,
        )
    elif event_type == "agent.meeting.completed":
        _apply_state(
            db,
            employee,
            state="IDLE",
            activity="Returned from meeting",
            task_id=task_id,
        )
    db.commit()
