from __future__ import annotations

import asyncio
import logging
import uuid
from datetime import date, datetime, timezone
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.office import OfficeEvent

logger = logging.getLogger("karyawan.office.events")

EVENT_SCHEMA_VERSION = 1


class OfficeEventBroker:
    """In-process fan-out for office events.

    The persisted event log is the source of truth. The broker only carries live
    notifications to connected WebSocket clients; a process restart or reconnect
    is recovered from office_events plus a fresh snapshot.
    """

    def __init__(self) -> None:
        self._subscribers: dict[uuid.UUID, set[asyncio.Queue]] = {}
        self._loop: asyncio.AbstractEventLoop | None = None

    def bind_loop(self, loop: asyncio.AbstractEventLoop) -> None:
        self._loop = loop

    def subscribe(self, business_id: uuid.UUID) -> asyncio.Queue:
        queue: asyncio.Queue = asyncio.Queue(maxsize=500)
        self._subscribers.setdefault(business_id, set()).add(queue)
        return queue

    def unsubscribe(self, business_id: uuid.UUID, queue: asyncio.Queue) -> None:
        subscribers = self._subscribers.get(business_id)
        if not subscribers:
            return
        subscribers.discard(queue)
        if not subscribers:
            self._subscribers.pop(business_id, None)

    def publish(self, business_id: uuid.UUID, message: dict) -> None:
        subscribers = list(self._subscribers.get(business_id, set()))
        if not subscribers:
            return
        loop = self._loop
        for queue in subscribers:
            try:
                if loop and loop.is_running():
                    loop.call_soon_threadsafe(self._put_nowait, queue, message)
                else:
                    self._put_nowait(queue, message)
            except RuntimeError:
                continue

    @staticmethod
    def _put_nowait(queue: asyncio.Queue, message: dict) -> None:
        try:
            queue.put_nowait(message)
        except asyncio.QueueFull:
            try:
                queue.get_nowait()
            except asyncio.QueueEmpty:
                pass
            try:
                queue.put_nowait(message)
            except asyncio.QueueFull:
                pass


office_event_broker = OfficeEventBroker()


def _json_safe(value):
    if isinstance(value, dict):
        return {str(key): _json_safe(item) for key, item in value.items()}
    if isinstance(value, (list, tuple, set)):
        return [_json_safe(item) for item in value]
    if isinstance(value, uuid.UUID):
        return str(value)
    if isinstance(value, Decimal):
        return float(value)
    if isinstance(value, datetime):
        return value.isoformat()
    if isinstance(value, date):
        return value.isoformat()
    return value


def event_to_dict(event: OfficeEvent) -> dict:
    return {
        "sequence": event.sequence,
        "event_id": str(event.event_id),
        "event_type": event.event_type,
        "schema_version": event.schema_version,
        "business_id": str(event.business_id),
        "agent_id": str(event.agent_id) if event.agent_id else None,
        "task_id": str(event.task_id) if event.task_id else None,
        "payload": event.payload or {},
        "created_at": event.created_at.isoformat(),
    }


def event_to_message(event: OfficeEvent) -> dict:
    return {"type": "office.event", **event_to_dict(event)}


def record_office_event(
    db: Session,
    business_id: uuid.UUID,
    event_type: str,
    *,
    agent_id: uuid.UUID | None = None,
    task_id: uuid.UUID | None = None,
    payload: dict | None = None,
) -> OfficeEvent:
    safe_payload = _json_safe(payload or {})
    event = OfficeEvent(
        business_id=business_id,
        event_type=event_type,
        schema_version=EVENT_SCHEMA_VERSION,
        agent_id=agent_id,
        task_id=task_id,
        payload=safe_payload,
        created_at=datetime.now(timezone.utc),
    )
    db.add(event)
    db.commit()
    db.refresh(event)

    try:
        from app.services.office import update_employee_state_for_event

        update_employee_state_for_event(
            db,
            business_id=business_id,
            event_type=event_type,
            agent_id=agent_id,
            task_id=task_id,
            payload=safe_payload,
        )
    except Exception:
        logger.exception("Could not synchronize office employee state for %s", event_type)
        db.rollback()

    office_event_broker.publish(business_id, event_to_message(event))
    return event


def list_events(
    db: Session,
    business_id: uuid.UUID,
    *,
    after_sequence: int = 0,
    limit: int = 100,
) -> list[OfficeEvent]:
    return list(
        db.scalars(
            select(OfficeEvent)
            .where(
                OfficeEvent.business_id == business_id,
                OfficeEvent.sequence > after_sequence,
            )
            .order_by(OfficeEvent.sequence.asc())
            .limit(limit)
        ).all()
    )
