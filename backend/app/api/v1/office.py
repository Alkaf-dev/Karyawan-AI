from __future__ import annotations

import asyncio
import logging
import uuid
from datetime import datetime, timezone

import jwt
from fastapi import APIRouter, Query, WebSocket, WebSocketDisconnect
from fastapi.encoders import jsonable_encoder
from sqlalchemy import select

from app.core.database import SessionLocal
from app.core.deps import CurrentUser, DB, require_business_access
from app.core.errors import AppError, AuthenticationError, NotFoundError
from app.core.security import decode_token
from app.models.business import Business
from app.models.office import OfficeEmployee
from app.models.user import User
from app.schemas.common import MessageResponse
from app.schemas.office import (
    OfficeAppearanceIn,
    OfficeCommandIn,
    OfficeCommandOut,
    OfficeEmployeeStatusIn,
    OfficeEventOut,
    OfficeExpandIn,
    OfficeExpandOut,
    OfficeMeetingComplete,
    OfficeMeetingCreate,
    OfficeMeetingOut,
    OfficeMoveIn,
    OfficePlacementIn,
    OfficePlacementOut,
    OfficePlacementPatch,
    OfficeSnapshotOut,
)
from app.services.office import (
    assign_task_to_employee,
    build_snapshot,
    complete_meeting,
    create_meeting,
    ensure_default_office,
    expand_office,
    request_employee_move,
    serialize_meeting,
    set_employee_appearance,
    set_employee_status,
)
from app.services.office_placements import create_placement, delete_placement, update_placement
from app.services.office_events import (
    event_to_dict,
    list_events,
    office_event_broker,
)

logger = logging.getLogger("karyawan.office")

router = APIRouter(tags=["virtual-office"])


@router.get("/businesses/{business_id}/office", response_model=OfficeSnapshotOut)
def get_office_snapshot(business_id: uuid.UUID, db: DB, user: CurrentUser):
    require_business_access(db, user, business_id)
    return build_snapshot(db, business_id)


@router.get("/office/snapshot", response_model=OfficeSnapshotOut)
def get_office_snapshot_alias(business_id: uuid.UUID, db: DB, user: CurrentUser):
    require_business_access(db, user, business_id)
    return build_snapshot(db, business_id)


@router.get("/businesses/{business_id}/office/events", response_model=list[OfficeEventOut])
def get_office_events(
    business_id: uuid.UUID,
    db: DB,
    user: CurrentUser,
    after_sequence: int = Query(default=0, ge=0),
    limit: int = Query(default=100, ge=1, le=500),
):
    require_business_access(db, user, business_id)
    ensure_default_office(db, business_id)
    return list_events(db, business_id, after_sequence=after_sequence, limit=limit)


@router.post(
    "/businesses/{business_id}/office/employees/{employee_id}/command",
    response_model=OfficeCommandOut,
    status_code=201,
)
def command_employee(
    business_id: uuid.UUID,
    employee_id: uuid.UUID,
    payload: OfficeCommandIn,
    db: DB,
    user: CurrentUser,
):
    require_business_access(db, user, business_id, minimum_role="manager")
    return assign_task_to_employee(
        db,
        business_id=business_id,
        employee_id=employee_id,
        user_id=user.id,
        title=payload.title,
        instruction=payload.instruction,
        task_type=payload.task_type,
        priority=payload.priority,
        execute=payload.execute,
        extra_input=payload.input,
    )


@router.post(
    "/businesses/{business_id}/office/employees/{employee_id}/status",
    response_model=MessageResponse,
)
def update_employee_status(
    business_id: uuid.UUID,
    employee_id: uuid.UUID,
    payload: OfficeEmployeeStatusIn,
    db: DB,
    user: CurrentUser,
):
    require_business_access(db, user, business_id, minimum_role="manager")
    employee = set_employee_status(
        db,
        business_id=business_id,
        employee_id=employee_id,
        status=payload.status,
        reason=payload.reason,
    )
    return MessageResponse(message=f"{employee.display_name} is now {payload.status}")


@router.patch(
    "/businesses/{business_id}/office/employees/{employee_id}/appearance",
    response_model=MessageResponse,
)
def update_employee_appearance(
    business_id: uuid.UUID,
    employee_id: uuid.UUID,
    payload: OfficeAppearanceIn,
    db: DB,
    user: CurrentUser,
):
    require_business_access(db, user, business_id, minimum_role="manager")
    employee = set_employee_appearance(
        db,
        business_id=business_id,
        employee_id=employee_id,
        sprite_key=payload.sprite_key,
    )
    return MessageResponse(message=f"{employee.display_name} now wears {payload.sprite_key}")


@router.post(
    "/businesses/{business_id}/office/placements",
    response_model=OfficePlacementOut,
    status_code=201,
)
def place_character(business_id: uuid.UUID, payload: OfficePlacementIn, db: DB, user: CurrentUser):
    """Place a library character in a room. Visual only: no agent is created or activated."""
    require_business_access(db, user, business_id, minimum_role="manager")
    return create_placement(db, business_id=business_id, data=payload.model_dump())


@router.patch(
    "/businesses/{business_id}/office/placements/{placement_id}",
    response_model=OfficePlacementOut,
)
def change_placed_character(
    business_id: uuid.UUID,
    placement_id: uuid.UUID,
    payload: OfficePlacementPatch,
    db: DB,
    user: CurrentUser,
):
    """Move, swap, sit/stand, set role or activity, link or unlink: only the fields sent change."""
    require_business_access(db, user, business_id, minimum_role="manager")
    changes = payload.model_dump(include=payload.model_fields_set)
    return update_placement(db, business_id=business_id, placement_id=placement_id, changes=changes)


@router.delete(
    "/businesses/{business_id}/office/placements/{placement_id}",
    response_model=MessageResponse,
)
def remove_placed_character(business_id: uuid.UUID, placement_id: uuid.UUID, db: DB, user: CurrentUser):
    require_business_access(db, user, business_id, minimum_role="manager")
    delete_placement(db, business_id=business_id, placement_id=placement_id)
    return MessageResponse(message="Character removed from the office")


@router.post("/businesses/{business_id}/office/employees/{employee_id}/move")
def move_employee(
    business_id: uuid.UUID,
    employee_id: uuid.UUID,
    payload: OfficeMoveIn,
    db: DB,
    user: CurrentUser,
):
    require_business_access(db, user, business_id, minimum_role="manager")
    return request_employee_move(
        db,
        business_id=business_id,
        employee_id=employee_id,
        target_x=payload.target_x,
        target_y=payload.target_y,
        reason=payload.reason,
    )


@router.post(
    "/businesses/{business_id}/office/meetings",
    response_model=OfficeMeetingOut,
    status_code=201,
)
def start_meeting(
    business_id: uuid.UUID,
    payload: OfficeMeetingCreate,
    db: DB,
    user: CurrentUser,
):
    require_business_access(db, user, business_id, minimum_role="manager")
    meeting = create_meeting(
        db,
        business_id=business_id,
        user_id=user.id,
        title=payload.title,
        agenda=payload.agenda,
        participant_ids=payload.participant_ids,
        scheduled_for=payload.scheduled_for,
        create_task=payload.create_task,
    )
    return serialize_meeting(db, meeting)


@router.post(
    "/businesses/{business_id}/office/meetings/{meeting_id}/complete",
    response_model=OfficeMeetingOut,
)
def finish_meeting(
    business_id: uuid.UUID,
    meeting_id: uuid.UUID,
    payload: OfficeMeetingComplete,
    db: DB,
    user: CurrentUser,
):
    require_business_access(db, user, business_id, minimum_role="manager")
    meeting = complete_meeting(
        db,
        business_id=business_id,
        meeting_id=meeting_id,
        summary=payload.summary,
    )
    return serialize_meeting(db, meeting)


@router.post(
    "/businesses/{business_id}/office/expand",
    response_model=OfficeExpandOut,
    status_code=201,
)
def expand_office_room(
    business_id: uuid.UUID,
    payload: OfficeExpandIn,
    db: DB,
    user: CurrentUser,
):
    require_business_access(db, user, business_id, minimum_role="manager")
    room, snapshot = expand_office(
        db,
        business_id=business_id,
        user_id=user.id,
        name=payload.name,
        zone_type=payload.zone_type,
        department_key=payload.department_key,
        color=payload.color,
        icon=payload.icon,
    )
    return {
        "room": {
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
            "employee_count": 0,
        },
        "snapshot": snapshot,
    }


@router.get("/businesses/{business_id}/office/employees", response_model=list[dict])
def list_office_employees(business_id: uuid.UUID, db: DB, user: CurrentUser):
    require_business_access(db, user, business_id)
    snapshot = build_snapshot(db, business_id)
    return snapshot["employees"]


@router.get("/businesses/{business_id}/office/meetings/{meeting_id}", response_model=OfficeMeetingOut)
def get_meeting(
    business_id: uuid.UUID,
    meeting_id: uuid.UUID,
    db: DB,
    user: CurrentUser,
):
    require_business_access(db, user, business_id)
    from app.models.office import OfficeMeeting

    meeting = db.scalar(
        select(OfficeMeeting).where(
            OfficeMeeting.id == meeting_id, OfficeMeeting.business_id == business_id
        )
    )
    if not meeting:
        raise NotFoundError("Meeting not found")
    return serialize_meeting(db, meeting)


def _authenticate_websocket(token: str, business_id: uuid.UUID):
    if not token:
        raise AuthenticationError("Missing access token")
    try:
        payload = decode_token(token, expected_type="access")
    except jwt.ExpiredSignatureError as exc:
        raise AuthenticationError("Token expired") from exc
    except jwt.InvalidTokenError as exc:
        raise AuthenticationError("Invalid token") from exc
    try:
        user_id = uuid.UUID(payload["sub"])
    except (KeyError, ValueError) as exc:
        raise AuthenticationError("Invalid token subject") from exc
    db = SessionLocal()
    try:
        user = db.get(User, user_id)
        if not user or not user.is_active:
            raise AuthenticationError("User inactive or missing")
        business = db.get(Business, business_id)
        if not business or business.deleted_at is not None:
            raise NotFoundError("Business not found")
        require_business_access(db, user, business_id)
        return db, user, business
    except Exception:
        db.close()
        raise


async def _office_socket(
    websocket: WebSocket,
    *,
    token: str,
    business_id: uuid.UUID,
    last_sequence: int,
) -> None:
    try:
        db, user, business = _authenticate_websocket(token, business_id)
    except (AuthenticationError, AppError, Exception) as exc:
        await websocket.accept()
        await websocket.send_json(
            {
                "type": "office.error",
                "code": getattr(exc, "code", "authentication_error"),
                "message": getattr(exc, "message", "WebSocket authentication failed"),
            }
        )
        await websocket.close(code=1008)
        return

    await websocket.accept()
    queue = office_event_broker.subscribe(business_id)
    control_queue: asyncio.Queue = asyncio.Queue(maxsize=100)
    try:
        snapshot = build_snapshot(db, business_id)
        await websocket.send_json(
            {
                "type": "office.snapshot",
                "sequence": snapshot["sequence"],
                "snapshot": jsonable_encoder(snapshot),
            }
        )
        for event in list_events(
            db, business_id, after_sequence=last_sequence, limit=200
        ):
            await websocket.send_json({"type": "office.event", **event_to_dict(event)})

        async def sender() -> None:
            business_task = asyncio.create_task(queue.get())
            control_task = asyncio.create_task(control_queue.get())
            try:
                while True:
                    done, _ = await asyncio.wait(
                        {business_task, control_task},
                        timeout=25,
                        return_when=asyncio.FIRST_COMPLETED,
                    )
                    if not done:
                        await websocket.send_json(
                            {
                                "type": "office.heartbeat",
                                "timestamp": datetime.now(timezone.utc).isoformat(),
                            }
                        )
                        continue
                    for task in done:
                        message = task.result()
                        await websocket.send_json(message)
                        if task is business_task:
                            business_task = asyncio.create_task(queue.get())
                        else:
                            control_task = asyncio.create_task(control_queue.get())
            finally:
                business_task.cancel()
                control_task.cancel()

        async def receiver() -> None:
            while True:
                message = await websocket.receive_json()
                if isinstance(message, dict) and message.get("type") == "ping":
                    try:
                        control_queue.put_nowait(
                            {
                                "type": "pong",
                                "timestamp": datetime.now(timezone.utc).isoformat(),
                            }
                        )
                    except asyncio.QueueFull:
                        pass

        sender_task = asyncio.create_task(sender())
        receiver_task = asyncio.create_task(receiver())
        try:
            done, pending = await asyncio.wait(
                {sender_task, receiver_task}, return_when=asyncio.FIRST_EXCEPTION
            )
            for task in pending:
                task.cancel()
            for task in done:
                task.result()
        finally:
            sender_task.cancel()
            receiver_task.cancel()
    except WebSocketDisconnect:
        pass
    except Exception:
        logger.exception("Office WebSocket failed for business %s", business_id)
        try:
            await websocket.send_json(
                {
                    "type": "office.error",
                    "code": "stream_error",
                    "message": "The office event stream encountered an error.",
                }
            )
        except Exception:
            pass
    finally:
        office_event_broker.unsubscribe(business_id, queue)
        db.close()
        try:
            await websocket.close()
        except Exception:
            pass


@router.websocket("/office/ws")
async def office_websocket(
    websocket: WebSocket,
    token: str = Query(default=""),
    business_id: uuid.UUID = Query(...),
    last_sequence: int = Query(default=0, ge=0),
):
    await _office_socket(
        websocket,
        token=token,
        business_id=business_id,
        last_sequence=last_sequence,
    )
