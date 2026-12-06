from __future__ import annotations

import uuid
from datetime import datetime

from pydantic import BaseModel, Field

from app.schemas.common import ORMModel


class OfficeBuildingOut(ORMModel):
    id: uuid.UUID
    business_id: uuid.UUID
    name: str
    theme: str
    width: int
    height: int
    status: str
    config: dict


class OfficeFloorOut(ORMModel):
    id: uuid.UUID
    building_id: uuid.UUID
    name: str
    level: int
    width: int
    height: int
    status: str
    layout: dict


class OfficeRoomOut(ORMModel):
    id: uuid.UUID
    key: str
    name: str
    zone_type: str
    department_key: str | None
    description: str
    icon: str
    color: str
    x: int
    y: int
    width: int
    height: int
    capacity: int
    status: str
    is_expandable: bool
    config: dict
    employee_count: int = 0


class OfficeTileOut(ORMModel):
    x: int
    y: int
    tile_type: str
    room_id: uuid.UUID | None
    color: str
    is_walkable: bool


class OfficeObjectOut(ORMModel):
    id: uuid.UUID
    room_id: uuid.UUID | None
    object_type: str
    key: str
    name: str
    x: int
    y: int
    width: int
    height: int
    is_interactive: bool
    interaction_type: str
    status: str
    config: dict


class OfficeWorkstationOut(ORMModel):
    id: uuid.UUID
    room_id: uuid.UUID
    key: str
    name: str
    x: int
    y: int
    facing: str
    object_type: str
    status: str


class EmployeeAppearanceOut(ORMModel):
    sprite_key: str
    body_color: str
    accent_color: str
    hair_color: str
    shirt_color: str
    skin_tone: str
    accessory: str
    scale: float


class EmployeePositionOut(ORMModel):
    x: float
    y: float
    target_x: float | None
    target_y: float | None
    facing: str
    is_moving: bool
    version: int


class EmployeeStateOut(ORMModel):
    state: str
    previous_state: str
    task_id: uuid.UUID | None
    activity: str
    progress: int | None
    detail: str
    updated_at: datetime


class OfficeTaskSummary(BaseModel):
    id: uuid.UUID
    title: str
    task_type: str
    status: str
    priority: str
    started_at: datetime | None = None
    completed_at: datetime | None = None
    error: str = ""


class OfficeEmployeeOut(BaseModel):
    id: uuid.UUID
    agent_id: uuid.UUID
    room_id: uuid.UUID | None
    workstation_id: uuid.UUID | None
    name: str
    role_key: str
    role_title: str
    department_key: str
    seniority: str
    agent_status: str
    employment_status: str
    description: str
    model: str
    provider: str
    capabilities: list
    appearance: EmployeeAppearanceOut | None = None
    position: EmployeePositionOut | None = None
    state: EmployeeStateOut | None = None
    current_task: OfficeTaskSummary | None = None
    performance: dict = Field(default_factory=dict)


class OfficeMeetingParticipantOut(ORMModel):
    employee_id: uuid.UUID
    role: str
    attended: bool


class OfficeMeetingOut(ORMModel):
    id: uuid.UUID
    room_id: uuid.UUID | None
    task_id: uuid.UUID | None
    title: str
    agenda: str
    status: str
    scheduled_for: datetime | None
    started_at: datetime | None
    completed_at: datetime | None
    summary: str
    config: dict
    participants: list[OfficeMeetingParticipantOut] = Field(default_factory=list)


class OfficeEventOut(BaseModel):
    sequence: int
    event_id: uuid.UUID
    event_type: str
    schema_version: int
    business_id: uuid.UUID
    agent_id: uuid.UUID | None
    task_id: uuid.UUID | None
    payload: dict
    created_at: datetime


CHARACTER_ID = r"^[mf]-(0[1-9]|1[0-9]|20)$"
PLACEMENT_ACTIVITY = r"^(auto|idle|sitting|working|typing|walking|talking|presenting|reading|meeting)$"
PLACEMENT_ROLE = r"^(manager|executive|team-lead|developer|analyst|researcher|finance|assistant|support|operations)$"
PLACEMENT_POSTURE = r"^(standing|sitting)$"


class OfficePlacementIn(BaseModel):
    """Place a library character in a room. Visual only: never creates or activates an agent."""

    character_id: str = Field(pattern=CHARACTER_ID)
    room_id: uuid.UUID
    x: float = Field(ge=0, le=1000)
    y: float = Field(ge=0, le=1000)
    posture: str = Field(default="standing", pattern=PLACEMENT_POSTURE)
    activity: str = Field(default="auto", pattern=PLACEMENT_ACTIVITY)
    role: str | None = Field(default=None, pattern=PLACEMENT_ROLE)
    label: str = Field(default="", max_length=80)
    employee_id: uuid.UUID | None = None


class OfficePlacementPatch(BaseModel):
    """Change a placed character. Fields left out stay as they are; `employee_id: null` unlinks,
    `role: null` clears the role. Moving to another room needs room_id with x and y."""

    character_id: str | None = Field(default=None, pattern=CHARACTER_ID)
    room_id: uuid.UUID | None = None
    x: float | None = Field(default=None, ge=0, le=1000)
    y: float | None = Field(default=None, ge=0, le=1000)
    posture: str | None = Field(default=None, pattern=PLACEMENT_POSTURE)
    activity: str | None = Field(default=None, pattern=PLACEMENT_ACTIVITY)
    role: str | None = Field(default=None, pattern=PLACEMENT_ROLE)
    label: str | None = Field(default=None, max_length=80)
    employee_id: uuid.UUID | None = None


class OfficePlacementOut(BaseModel):
    id: uuid.UUID
    room_id: uuid.UUID
    character_id: str
    label: str
    role: str | None
    x: float
    y: float
    posture: str
    activity: str
    employee_id: uuid.UUID | None
    #: shown for a linked character; read from the employee and agent, never written
    employee_name: str | None = None
    agent_id: uuid.UUID | None = None
    agent_status: str | None = None
    employee_state: str | None = None


class OfficeSnapshotOut(BaseModel):
    business_id: uuid.UUID
    generated_at: datetime
    sequence: int
    building: OfficeBuildingOut
    floor: OfficeFloorOut
    rooms: list[OfficeRoomOut]
    tiles: list[OfficeTileOut]
    objects: list[OfficeObjectOut]
    workstations: list[OfficeWorkstationOut]
    employees: list[OfficeEmployeeOut]
    meetings: list[OfficeMeetingOut]
    recent_events: list[OfficeEventOut]
    scenarios: list[dict]
    placements: list[OfficePlacementOut] = Field(default_factory=list)
    capabilities: dict = Field(default_factory=dict)


class OfficeCommandIn(BaseModel):
    title: str = Field(min_length=2, max_length=300)
    instruction: str = Field(default="", max_length=4000)
    task_type: str = Field(default="general", max_length=80)
    priority: str = Field(default="normal", pattern="^(low|normal|high|urgent)$")
    execute: bool = False
    input: dict = Field(default_factory=dict)


class OfficeCommandOut(BaseModel):
    task_id: uuid.UUID
    status: str
    employee_id: uuid.UUID
    execution_status: str | None = None
    error: str = ""


class OfficeMoveIn(BaseModel):
    target_x: float = Field(ge=0, le=200)
    target_y: float = Field(ge=0, le=200)
    reason: str = Field(default="owner_request", max_length=200)


class OfficeEmployeeStatusIn(BaseModel):
    status: str = Field(pattern="^(active|paused)$")
    reason: str = Field(default="", max_length=500)


class OfficeAppearanceIn(BaseModel):
    """Character Asset Library id (e.g. "f-02", "m-17"), or "auto" to follow the employee's role."""

    sprite_key: str = Field(pattern=r"^([mf]-\d{2}|auto)$")


class OfficeMeetingCreate(BaseModel):
    title: str = Field(min_length=2, max_length=300)
    agenda: str = Field(default="", max_length=8000)
    participant_ids: list[uuid.UUID] = Field(default_factory=list)
    scheduled_for: datetime | None = None
    create_task: bool = True


class OfficeMeetingComplete(BaseModel):
    summary: str = Field(default="", max_length=8000)


class OfficeExpandIn(BaseModel):
    name: str = Field(min_length=2, max_length=160)
    zone_type: str = Field(default="department", max_length=60)
    department_key: str | None = Field(default=None, max_length=80)
    color: str = Field(default="#5eead4", pattern=r"^#[0-9a-fA-F]{6}$")
    icon: str = Field(default="sparkles", max_length=80)


class OfficeExpandOut(BaseModel):
    room: OfficeRoomOut
    snapshot: OfficeSnapshotOut


class OfficeInteractionOut(ORMModel):
    id: uuid.UUID
    business_id: uuid.UUID
    employee_id: uuid.UUID | None
    room_id: uuid.UUID | None
    interaction_type: str
    request: dict
    response: dict
    status: str
    created_at: datetime
