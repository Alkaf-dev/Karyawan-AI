from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import (
    Boolean,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    JSON,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    Uuid,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, TimestampMixin, UUIDPrimaryKeyMixin, utcnow


class OfficeBuilding(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "office_buildings"
    __table_args__ = (UniqueConstraint("business_id", name="uq_office_building_business"),)

    business_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("businesses.id", ondelete="CASCADE"), nullable=False, index=True
    )
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    theme: Mapped[str] = mapped_column(String(80), default="neo-business")
    width: Mapped[int] = mapped_column(Integer, default=41)
    height: Mapped[int] = mapped_column(Integer, default=25)
    status: Mapped[str] = mapped_column(String(30), default="active", index=True)
    config: Mapped[dict] = mapped_column(JSON, default=dict)


class OfficeFloor(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "office_floors"
    __table_args__ = (UniqueConstraint("building_id", "level", name="uq_office_floor_level"),)

    building_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("office_buildings.id", ondelete="CASCADE"), nullable=False, index=True
    )
    name: Mapped[str] = mapped_column(String(160), nullable=False)
    level: Mapped[int] = mapped_column(Integer, default=1)
    width: Mapped[int] = mapped_column(Integer, default=41)
    height: Mapped[int] = mapped_column(Integer, default=25)
    status: Mapped[str] = mapped_column(String(30), default="active", index=True)
    layout: Mapped[dict] = mapped_column(JSON, default=dict)


class OfficeRoom(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "office_rooms"
    __table_args__ = (
        UniqueConstraint("floor_id", "key", name="uq_office_room_key"),
        Index("ix_office_rooms_business_key", "business_id", "key"),
    )

    business_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("businesses.id", ondelete="CASCADE"), nullable=False, index=True
    )
    floor_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("office_floors.id", ondelete="CASCADE"), nullable=False, index=True
    )
    key: Mapped[str] = mapped_column(String(80), nullable=False)
    name: Mapped[str] = mapped_column(String(160), nullable=False)
    zone_type: Mapped[str] = mapped_column(String(60), default="department")
    department_key: Mapped[str | None] = mapped_column(String(80), nullable=True, index=True)
    description: Mapped[str] = mapped_column(String(1000), default="")
    icon: Mapped[str] = mapped_column(String(80), default="building")
    color: Mapped[str] = mapped_column(String(20), default="#5eead4")
    x: Mapped[int] = mapped_column(Integer, nullable=False)
    y: Mapped[int] = mapped_column(Integer, nullable=False)
    width: Mapped[int] = mapped_column(Integer, default=7)
    height: Mapped[int] = mapped_column(Integer, default=7)
    capacity: Mapped[int] = mapped_column(Integer, default=8)
    status: Mapped[str] = mapped_column(String(30), default="active", index=True)
    is_expandable: Mapped[bool] = mapped_column(Boolean, default=False)
    config: Mapped[dict] = mapped_column(JSON, default=dict)


class OfficeTile(UUIDPrimaryKeyMixin, Base):
    __tablename__ = "office_tiles"
    __table_args__ = (
        UniqueConstraint("floor_id", "x", "y", name="uq_office_tile_position"),
        Index("ix_office_tiles_floor_kind", "floor_id", "tile_type"),
    )

    floor_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("office_floors.id", ondelete="CASCADE"), nullable=False, index=True
    )
    room_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("office_rooms.id", ondelete="CASCADE"), nullable=True, index=True
    )
    x: Mapped[int] = mapped_column(Integer, nullable=False)
    y: Mapped[int] = mapped_column(Integer, nullable=False)
    tile_type: Mapped[str] = mapped_column(String(40), default="room_floor")
    material: Mapped[str] = mapped_column(String(80), default="")
    color: Mapped[str] = mapped_column(String(20), default="")
    is_walkable: Mapped[bool] = mapped_column(Boolean, default=True)
    config: Mapped[dict] = mapped_column(JSON, default=dict)


class OfficeObject(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "office_objects"
    __table_args__ = (UniqueConstraint("floor_id", "key", name="uq_office_object_key"),)

    floor_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("office_floors.id", ondelete="CASCADE"), nullable=False, index=True
    )
    room_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("office_rooms.id", ondelete="CASCADE"), nullable=True, index=True
    )
    object_type: Mapped[str] = mapped_column(String(80), nullable=False)
    key: Mapped[str] = mapped_column(String(120), nullable=False)
    name: Mapped[str] = mapped_column(String(160), default="")
    x: Mapped[int] = mapped_column(Integer, nullable=False)
    y: Mapped[int] = mapped_column(Integer, nullable=False)
    width: Mapped[int] = mapped_column(Integer, default=1)
    height: Mapped[int] = mapped_column(Integer, default=1)
    is_interactive: Mapped[bool] = mapped_column(Boolean, default=False)
    interaction_type: Mapped[str] = mapped_column(String(80), default="")
    status: Mapped[str] = mapped_column(String(30), default="active")
    config: Mapped[dict] = mapped_column(JSON, default=dict)


class OfficeEmployee(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "office_employees"
    __table_args__ = (
        UniqueConstraint("business_id", "agent_id", name="uq_office_employee_agent"),
        Index("ix_office_employees_business_room", "business_id", "room_id"),
    )

    business_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("businesses.id", ondelete="CASCADE"), nullable=False, index=True
    )
    agent_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("ai_agents.id", ondelete="CASCADE"), nullable=False, index=True
    )
    room_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("office_rooms.id", ondelete="SET NULL"), nullable=True, index=True
    )
    workstation_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("employee_workstations.id", ondelete="SET NULL"), nullable=True
    )
    display_name: Mapped[str] = mapped_column(String(160), nullable=False)
    role_title: Mapped[str] = mapped_column(String(160), default="")
    department_key: Mapped[str] = mapped_column(String(80), default="", index=True)
    employment_status: Mapped[str] = mapped_column(String(30), default="active", index=True)
    hired_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)


class EmployeeAppearance(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "employee_appearances"
    __table_args__ = (UniqueConstraint("employee_id", name="uq_employee_appearance"),)

    employee_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("office_employees.id", ondelete="CASCADE"), nullable=False, index=True
    )
    sprite_key: Mapped[str] = mapped_column(String(100), default="procedural-employee")
    body_color: Mapped[str] = mapped_column(String(20), default="#2dd4bf")
    accent_color: Mapped[str] = mapped_column(String(20), default="#bef264")
    hair_color: Mapped[str] = mapped_column(String(20), default="#1f2937")
    shirt_color: Mapped[str] = mapped_column(String(20), default="#0f766e")
    skin_tone: Mapped[str] = mapped_column(String(20), default="#d6a77a")
    accessory: Mapped[str] = mapped_column(String(60), default="")
    scale: Mapped[float] = mapped_column(Numeric(4, 2), default=1.0)


class OfficeCharacterPlacement(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """A library character placed in a room by the owner. Visual only: it may point at an
    office employee (and so an agent) for display, but placing, moving or linking it never
    creates, activates or changes an agent."""

    __tablename__ = "office_character_placements"
    __table_args__ = (
        UniqueConstraint("employee_id", name="uq_office_placement_employee"),
        Index("ix_office_placements_business_room", "business_id", "room_id"),
    )

    business_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("businesses.id", ondelete="CASCADE"), nullable=False, index=True
    )
    room_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("office_rooms.id", ondelete="CASCADE"), nullable=False
    )
    employee_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("office_employees.id", ondelete="SET NULL"), nullable=True
    )
    character_id: Mapped[str] = mapped_column(String(8), nullable=False)
    label: Mapped[str] = mapped_column(String(80), default="")
    role: Mapped[str | None] = mapped_column(String(30), nullable=True)
    x: Mapped[float] = mapped_column(Numeric(8, 3), nullable=False)
    y: Mapped[float] = mapped_column(Numeric(8, 3), nullable=False)
    posture: Mapped[str] = mapped_column(String(12), default="standing")
    activity: Mapped[str] = mapped_column(String(20), default="auto")


class EmployeePosition(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "employee_positions"
    __table_args__ = (UniqueConstraint("employee_id", name="uq_employee_position"),)

    employee_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("office_employees.id", ondelete="CASCADE"), nullable=False, index=True
    )
    x: Mapped[float] = mapped_column(Numeric(8, 3), default=0)
    y: Mapped[float] = mapped_column(Numeric(8, 3), default=0)
    target_x: Mapped[float | None] = mapped_column(Numeric(8, 3), nullable=True)
    target_y: Mapped[float | None] = mapped_column(Numeric(8, 3), nullable=True)
    facing: Mapped[str] = mapped_column(String(10), default="south")
    is_moving: Mapped[bool] = mapped_column(Boolean, default=False)
    version: Mapped[int] = mapped_column(Integer, default=1)
    last_moved_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)


class EmployeeState(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "employee_states"
    __table_args__ = (UniqueConstraint("employee_id", name="uq_employee_state"),)

    employee_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("office_employees.id", ondelete="CASCADE"), nullable=False, index=True
    )
    state: Mapped[str] = mapped_column(String(40), default="IDLE", index=True)
    previous_state: Mapped[str] = mapped_column(String(40), default="")
    task_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("tasks.id", ondelete="SET NULL"), nullable=True, index=True
    )
    activity: Mapped[str] = mapped_column(String(300), default="")
    progress: Mapped[int | None] = mapped_column(Integer, nullable=True)
    detail: Mapped[str] = mapped_column(String(1000), default="")
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False
    )


class EmployeeMovement(UUIDPrimaryKeyMixin, Base):
    __tablename__ = "employee_movements"

    employee_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("office_employees.id", ondelete="CASCADE"), nullable=False, index=True
    )
    from_x: Mapped[float] = mapped_column(Numeric(8, 3), default=0)
    from_y: Mapped[float] = mapped_column(Numeric(8, 3), default=0)
    to_x: Mapped[float] = mapped_column(Numeric(8, 3), default=0)
    to_y: Mapped[float] = mapped_column(Numeric(8, 3), default=0)
    path: Mapped[list] = mapped_column(JSON, default=list)
    reason: Mapped[str] = mapped_column(String(200), default="")
    status: Mapped[str] = mapped_column(String(30), default="requested", index=True)
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class EmployeeWorkstation(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "employee_workstations"
    __table_args__ = (UniqueConstraint("room_id", "key", name="uq_employee_workstation_key"),)

    room_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("office_rooms.id", ondelete="CASCADE"), nullable=False, index=True
    )
    key: Mapped[str] = mapped_column(String(80), nullable=False)
    name: Mapped[str] = mapped_column(String(160), default="")
    x: Mapped[int] = mapped_column(Integer, nullable=False)
    y: Mapped[int] = mapped_column(Integer, nullable=False)
    facing: Mapped[str] = mapped_column(String(10), default="south")
    object_type: Mapped[str] = mapped_column(String(80), default="desk")
    status: Mapped[str] = mapped_column(String(30), default="available")


class OfficeInteraction(UUIDPrimaryKeyMixin, Base):
    __tablename__ = "office_interactions"

    business_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("businesses.id", ondelete="CASCADE"), nullable=False, index=True
    )
    employee_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("office_employees.id", ondelete="SET NULL"), nullable=True, index=True
    )
    room_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("office_rooms.id", ondelete="SET NULL"), nullable=True
    )
    user_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    interaction_type: Mapped[str] = mapped_column(String(80), nullable=False, index=True)
    request: Mapped[dict] = mapped_column(JSON, default=dict)
    response: Mapped[dict] = mapped_column(JSON, default=dict)
    status: Mapped[str] = mapped_column(String(30), default="completed")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)


class OfficeEvent(Base):
    __tablename__ = "office_events"
    __table_args__ = (Index("ix_office_events_business_sequence", "business_id", "sequence"),)

    sequence: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    event_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), unique=True, nullable=False, default=uuid.uuid4
    )
    business_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("businesses.id", ondelete="CASCADE"), nullable=False, index=True
    )
    event_type: Mapped[str] = mapped_column(String(100), nullable=False, index=True)
    schema_version: Mapped[int] = mapped_column(Integer, default=1)
    agent_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("ai_agents.id", ondelete="SET NULL"), nullable=True, index=True
    )
    task_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("tasks.id", ondelete="SET NULL"), nullable=True, index=True
    )
    payload: Mapped[dict] = mapped_column(JSON, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)


class OfficeMeeting(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "office_meetings"

    business_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("businesses.id", ondelete="CASCADE"), nullable=False, index=True
    )
    room_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("office_rooms.id", ondelete="SET NULL"), nullable=True
    )
    organizer_user_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    task_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("tasks.id", ondelete="SET NULL"), nullable=True
    )
    title: Mapped[str] = mapped_column(String(300), nullable=False)
    agenda: Mapped[str] = mapped_column(Text, default="")
    status: Mapped[str] = mapped_column(String(30), default="in_progress", index=True)
    scheduled_for: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    summary: Mapped[str] = mapped_column(Text, default="")
    config: Mapped[dict] = mapped_column(JSON, default=dict)


class OfficeMeetingParticipant(UUIDPrimaryKeyMixin, Base):
    __tablename__ = "office_meeting_participants"
    __table_args__ = (UniqueConstraint("meeting_id", "employee_id", name="uq_office_meeting_participant"),)

    meeting_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("office_meetings.id", ondelete="CASCADE"), nullable=False, index=True
    )
    employee_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("office_employees.id", ondelete="CASCADE"), nullable=False, index=True
    )
    role: Mapped[str] = mapped_column(String(80), default="participant")
    attended: Mapped[bool] = mapped_column(Boolean, default=False)
    joined_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    left_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class OfficeScenario(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "office_scenarios"
    __table_args__ = (UniqueConstraint("business_id", "key", name="uq_office_scenario_key"),)

    business_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("businesses.id", ondelete="CASCADE"), nullable=False, index=True
    )
    key: Mapped[str] = mapped_column(String(80), nullable=False)
    name: Mapped[str] = mapped_column(String(160), nullable=False)
    description: Mapped[str] = mapped_column(String(1000), default="")
    config: Mapped[dict] = mapped_column(JSON, default=dict)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
