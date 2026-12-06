"""Library characters placed in the office by the owner.

A placement is decoration with an optional link: it shows a Character Asset Library figure in a
room, standing or sitting, with an activity. Linking it to an office employee only lets the figure
show that agent's name and state. Nothing here creates, activates, pauses or otherwise changes an
agent or an employee: placing a character never starts any work.
"""
from __future__ import annotations

import uuid

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.errors import NotFoundError, ValidationError
from app.models.agent import AIAgent
from app.models.office import EmployeeState, OfficeCharacterPlacement, OfficeEmployee, OfficeRoom
from app.services.office_events import record_office_event

#: enough for a full office of decoration without letting a client flood the table
MAX_PLACEMENTS = 80


def serialize_placement(db: Session, placement: OfficeCharacterPlacement) -> dict:
    data = {
        "id": placement.id,
        "room_id": placement.room_id,
        "character_id": placement.character_id,
        "label": placement.label or "",
        "role": placement.role,
        "x": float(placement.x),
        "y": float(placement.y),
        "posture": placement.posture,
        "activity": placement.activity,
        "employee_id": placement.employee_id,
        "employee_name": None,
        "agent_id": None,
        "agent_status": None,
        "employee_state": None,
    }
    if placement.employee_id:
        employee = db.get(OfficeEmployee, placement.employee_id)
        if employee:
            agent = db.get(AIAgent, employee.agent_id)
            state = db.scalar(select(EmployeeState).where(EmployeeState.employee_id == employee.id))
            data.update(
                employee_name=employee.display_name,
                agent_id=employee.agent_id,
                agent_status=agent.status if agent else None,
                employee_state=state.state if state else None,
            )
    return data


def list_placements(db: Session, business_id: uuid.UUID) -> list[dict]:
    rows = db.scalars(
        select(OfficeCharacterPlacement)
        .where(OfficeCharacterPlacement.business_id == business_id)
        .order_by(OfficeCharacterPlacement.created_at)
    ).all()
    return [serialize_placement(db, row) for row in rows]


def _room_in_business(db: Session, business_id: uuid.UUID, room_id: uuid.UUID) -> OfficeRoom:
    room = db.scalar(select(OfficeRoom).where(OfficeRoom.id == room_id, OfficeRoom.business_id == business_id))
    if not room:
        raise NotFoundError("Office room not found")
    return room


def _check_inside(room: OfficeRoom, x: float, y: float) -> None:
    if not (room.x <= x < room.x + room.width and room.y <= y < room.y + room.height):
        raise ValidationError(f"Position ({x:g}, {y:g}) is outside {room.name}")


def _employee_in_business(db: Session, business_id: uuid.UUID, employee_id: uuid.UUID) -> OfficeEmployee:
    employee = db.scalar(
        select(OfficeEmployee).where(OfficeEmployee.id == employee_id, OfficeEmployee.business_id == business_id)
    )
    if not employee:
        raise NotFoundError("Office employee not found")
    return employee


def _check_link_free(
    db: Session, employee_id: uuid.UUID, keep: uuid.UUID | None = None
) -> None:
    taken = db.scalar(
        select(OfficeCharacterPlacement).where(OfficeCharacterPlacement.employee_id == employee_id)
    )
    if taken and taken.id != keep:
        raise ValidationError("That employee is already linked to another placed character")


def _placement_or_404(db: Session, business_id: uuid.UUID, placement_id: uuid.UUID) -> OfficeCharacterPlacement:
    placement = db.scalar(
        select(OfficeCharacterPlacement).where(
            OfficeCharacterPlacement.id == placement_id, OfficeCharacterPlacement.business_id == business_id
        )
    )
    if not placement:
        raise NotFoundError("Placed character not found")
    return placement


def create_placement(db: Session, *, business_id: uuid.UUID, data: dict) -> dict:
    count = db.scalar(
        select(func.count()).select_from(OfficeCharacterPlacement).where(
            OfficeCharacterPlacement.business_id == business_id
        )
    )
    if (count or 0) >= MAX_PLACEMENTS:
        raise ValidationError(f"An office holds at most {MAX_PLACEMENTS} placed characters")
    room = _room_in_business(db, business_id, data["room_id"])
    _check_inside(room, data["x"], data["y"])
    if data.get("employee_id"):
        _employee_in_business(db, business_id, data["employee_id"])
        _check_link_free(db, data["employee_id"])
    placement = OfficeCharacterPlacement(business_id=business_id, **data)
    db.add(placement)
    db.commit()
    db.refresh(placement)
    result = serialize_placement(db, placement)
    record_office_event(db, business_id, "office.character.placed", payload=result)
    return result


def update_placement(
    db: Session, *, business_id: uuid.UUID, placement_id: uuid.UUID, changes: dict
) -> dict:
    """Apply only the fields given in `changes` (a payload's explicitly set fields)."""
    placement = _placement_or_404(db, business_id, placement_id)
    room_id = changes.get("room_id", placement.room_id)
    if any(key in changes for key in ("room_id", "x", "y")):
        if changes.get("room_id") is None and "room_id" in changes:
            raise ValidationError("room_id cannot be empty")
        room = _room_in_business(db, business_id, room_id)
        x = changes.get("x", float(placement.x))
        y = changes.get("y", float(placement.y))
        if x is None or y is None:
            raise ValidationError("x and y cannot be empty")
        _check_inside(room, x, y)
        placement.room_id, placement.x, placement.y = room.id, x, y
    for key in ("character_id", "posture", "activity", "label"):
        if key in changes:
            if changes[key] is None:
                raise ValidationError(f"{key} cannot be empty")
            setattr(placement, key, changes[key])
    if "role" in changes:
        placement.role = changes["role"]
    if "employee_id" in changes:
        employee_id = changes["employee_id"]
        if employee_id is not None:
            _employee_in_business(db, business_id, employee_id)
            _check_link_free(db, employee_id, keep=placement.id)
        placement.employee_id = employee_id
    db.add(placement)
    db.commit()
    db.refresh(placement)
    result = serialize_placement(db, placement)
    record_office_event(
        db, business_id, "office.character.updated", payload={**result, "changed": sorted(changes)}
    )
    return result


def delete_placement(db: Session, *, business_id: uuid.UUID, placement_id: uuid.UUID) -> None:
    placement = _placement_or_404(db, business_id, placement_id)
    payload = {"id": str(placement.id), "character_id": placement.character_id}
    db.delete(placement)
    db.commit()
    record_office_event(db, business_id, "office.character.removed", payload=payload)
