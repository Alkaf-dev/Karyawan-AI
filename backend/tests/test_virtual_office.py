from __future__ import annotations

import json

from starlette.websockets import WebSocketDisconnect


def _snapshot(client, headers, business_id):
    response = client.get(f"/api/v1/businesses/{business_id}/office", headers=headers)
    assert response.status_code == 200, response.text
    return response.json()


def test_office_snapshot_seeds_layout_and_real_employees(client, business, owner_headers):
    snapshot = _snapshot(client, owner_headers, business["id"])
    assert snapshot["building"]["business_id"] == business["id"]
    assert len(snapshot["rooms"]) == 15
    room_keys = {room["key"] for room in snapshot["rooms"]}
    assert {
        "ceo_hq",
        "research",
        "business_development",
        "content",
        "graphic_design",
        "video_production",
        "social_media",
        "youtube",
        "monetization",
        "finance",
        "meeting_room",
        "quality_assurance",
        "server_room",
        "reception",
        "employee_lounge",
    }.issubset(room_keys)
    assert len(snapshot["employees"]) >= 40
    assert all(employee["agent_id"] for employee in snapshot["employees"])
    assert all(employee["appearance"] for employee in snapshot["employees"])
    assert all(employee["position"] for employee in snapshot["employees"])
    assert len(snapshot["tiles"]) > 700
    assert snapshot["capabilities"]["websocket"] is True
    assert snapshot["capabilities"]["final_art_assets"] is False
    assert any(room["employee_count"] > 0 for room in snapshot["rooms"])
    assert snapshot["sequence"] >= 1


def test_office_snapshot_is_tenant_scoped(client, business, other_user):
    response = client.get(
        f"/api/v1/businesses/{business['id']}/office", headers=other_user["headers"]
    )
    assert response.status_code == 404


def test_office_employee_command_creates_real_task_and_event(
    client, business, owner_headers
):
    snapshot = _snapshot(client, owner_headers, business["id"])
    employee = next(item for item in snapshot["employees"] if item["role_key"] == "market_researcher")
    response = client.post(
        f"/api/v1/businesses/{business['id']}/office/employees/{employee['id']}/command",
        headers=owner_headers,
        json={
            "title": "Validate the next market opportunity",
            "instruction": "Research demand signals and return assumptions and sources.",
            "task_type": "market_research",
            "priority": "high",
            "execute": False,
        },
    )
    assert response.status_code == 201, response.text
    command = response.json()
    assert command["task_id"]
    assert command["status"] == "pending"

    task = client.get(f"/api/v1/tasks/{command['task_id']}", headers=owner_headers)
    assert task.status_code == 200, task.text
    task_data = task.json()
    assert task_data["assigned_agent_id"] == employee["agent_id"]
    assert task_data["input"]["source"] == "ai_business_city"

    events = client.get(
        f"/api/v1/businesses/{business['id']}/office/events",
        headers=owner_headers,
        params={"after_sequence": snapshot["sequence"]},
    )
    assert events.status_code == 200, events.text
    event_types = {event["event_type"] for event in events.json()}
    assert "agent.task.created" in event_types

    refreshed = _snapshot(client, owner_headers, business["id"])
    refreshed_employee = next(item for item in refreshed["employees"] if item["id"] == employee["id"])
    assert refreshed_employee["state"]["state"] == "THINKING"
    assert refreshed_employee["state"]["task_id"] == command["task_id"]
    assert refreshed_employee["current_task"]["id"] == command["task_id"]


def test_office_employee_move_persists_serializable_event(
    client, business, owner_headers
):
    snapshot = _snapshot(client, owner_headers, business["id"])
    employee = snapshot["employees"][0]
    response = client.post(
        f"/api/v1/businesses/{business['id']}/office/employees/{employee['id']}/move",
        headers=owner_headers,
        json={"target_x": 12.5, "target_y": 10.5, "reason": "owner_click"},
    )
    assert response.status_code == 200, response.text
    movement = response.json()
    assert movement["status"] == "requested"
    assert movement["target"] == {"x": 12.5, "y": 10.5}

    events = client.get(
        f"/api/v1/businesses/{business['id']}/office/events",
        headers=owner_headers,
        params={"after_sequence": snapshot["sequence"]},
    )
    assert events.status_code == 200, events.text
    movement_events = [
        event
        for event in events.json()
        if event["event_type"] == "agent.movement.requested"
        and event["payload"]["movement_id"] == movement["movement_id"]
    ]
    assert len(movement_events) == 1
    payload = movement_events[0]["payload"]
    assert payload["employee_id"] == employee["id"]
    assert isinstance(payload["from"]["x"], (int, float))
    assert isinstance(payload["from"]["y"], (int, float))
    assert payload["to"] == {"x": 12.5, "y": 10.5}

    refreshed = _snapshot(client, owner_headers, business["id"])
    refreshed_employee = next(item for item in refreshed["employees"] if item["id"] == employee["id"])
    assert refreshed_employee["position"]["target_x"] == 12.5
    assert refreshed_employee["position"]["target_y"] == 10.5
    assert refreshed_employee["position"]["is_moving"] is True


def test_office_meeting_and_expansion_are_real_workflows(client, business, owner_headers):
    snapshot = _snapshot(client, owner_headers, business["id"])
    participants = [
        employee["id"]
        for employee in snapshot["employees"]
        if employee["role_key"] in {"ceo", "coo"}
    ]
    meeting = client.post(
        f"/api/v1/businesses/{business['id']}/office/meetings",
        headers=owner_headers,
        json={
            "title": "Weekly operating review",
            "agenda": "Review queued work, blockers and owner approvals.",
            "participant_ids": participants,
            "create_task": True,
        },
    )
    assert meeting.status_code == 201, meeting.text
    meeting_data = meeting.json()
    assert meeting_data["status"] == "in_progress"
    assert meeting_data["task_id"]
    assert len(meeting_data["participants"]) == len(participants)

    completed = client.post(
        f"/api/v1/businesses/{business['id']}/office/meetings/{meeting_data['id']}/complete",
        headers=owner_headers,
        json={"summary": "Owner reviewed operations; queued work remains visible to the team."},
    )
    assert completed.status_code == 200, completed.text
    assert completed.json()["status"] == "completed"

    expansion = client.post(
        f"/api/v1/businesses/{business['id']}/office/expand",
        headers=owner_headers,
        json={
            "name": "Innovation Lab",
            "zone_type": "studio",
            "department_key": "business_development",
            "color": "#5eead4",
            "icon": "sparkles",
        },
    )
    assert expansion.status_code == 201, expansion.text
    expanded = expansion.json()
    assert expanded["room"]["key"].startswith("innovation-lab")
    assert len(expanded["snapshot"]["rooms"]) == 16
    assert expanded["snapshot"]["building"]["height"] >= 32


def test_office_websocket_authenticates_and_replays_events(client, business, owner_headers):
    snapshot = _snapshot(client, owner_headers, business["id"])
    token = owner_headers["Authorization"].split(" ", 1)[1]
    url = (
        f"/api/v1/office/ws?token={token}&business_id={business['id']}"
        f"&last_sequence={snapshot['sequence']}"
    )
    with client.websocket_connect(url) as websocket:
        message = websocket.receive_json()
        assert message["type"] == "office.snapshot"
        assert message["sequence"] >= snapshot["sequence"]
        websocket.send_json({"type": "ping"})
        pong = websocket.receive_json()
        assert pong["type"] in {"pong", "office.heartbeat"}


def test_office_websocket_rejects_missing_token(client, business):
    url = f"/api/v1/office/ws?business_id={business['id']}"
    with client.websocket_connect(url) as websocket:
        message = websocket.receive_json()
        assert message["type"] == "office.error"
        assert message["code"] == "authentication_error"
        try:
            websocket.receive_json()
        except WebSocketDisconnect:
            pass


def test_office_employee_appearance_picks_library_character(client, business, owner_headers):
    snapshot = _snapshot(client, owner_headers, business["id"])
    employee = snapshot["employees"][0]
    url = f"/api/v1/businesses/{business['id']}/office/employees/{employee['id']}/appearance"

    response = client.patch(url, json={"sprite_key": "f-02"}, headers=owner_headers)
    assert response.status_code == 200, response.text
    updated = next(item for item in _snapshot(client, owner_headers, business["id"])["employees"] if item["id"] == employee["id"])
    assert updated["appearance"]["sprite_key"] == "f-02"
    assert updated["agent_id"] == employee["agent_id"]

    reset = client.patch(url, json={"sprite_key": "auto"}, headers=owner_headers)
    assert reset.status_code == 200, reset.text
    updated = next(item for item in _snapshot(client, owner_headers, business["id"])["employees"] if item["id"] == employee["id"])
    assert updated["appearance"]["sprite_key"] == "procedural-employee-v1"

    invalid = client.patch(url, json={"sprite_key": "../etc/passwd"}, headers=owner_headers)
    assert invalid.status_code == 422


def test_office_employee_appearance_is_tenant_scoped(client, business, owner_headers, other_user):
    employee = _snapshot(client, owner_headers, business["id"])["employees"][0]
    response = client.patch(
        f"/api/v1/businesses/{business['id']}/office/employees/{employee['id']}/appearance",
        json={"sprite_key": "m-01"},
        headers=other_user["headers"],
    )
    assert response.status_code in {403, 404}


def _room_spot(room):
    return room["x"] + room["width"] / 2, room["y"] + room["height"] / 2


def _agent_view(snapshot):
    return {item["id"]: (item.get("agent_status"), (item.get("state") or {}).get("state")) for item in snapshot["employees"]}


def test_office_placement_lifecycle_never_touches_agents(client, business, owner_headers):
    base = f"/api/v1/businesses/{business['id']}/office/placements"
    snapshot = _snapshot(client, owner_headers, business["id"])
    before = _agent_view(snapshot)
    lounge = next(room for room in snapshot["rooms"] if room["key"] == "employee_lounge")
    meeting = next(room for room in snapshot["rooms"] if room["key"] == "meeting_room")
    employee = snapshot["employees"][0]
    x, y = _room_spot(lounge)

    created = client.post(
        base,
        json={"character_id": "f-07", "room_id": lounge["id"], "x": x, "y": y, "label": "Tamu"},
        headers=owner_headers,
    )
    assert created.status_code == 201, created.text
    placement = created.json()
    assert placement["posture"] == "standing" and placement["activity"] == "auto"
    assert placement["employee_id"] is None

    # swap, sit, set role and activity, link to an employee, move to another room
    mx, my = _room_spot(meeting)
    changed = client.patch(
        f"{base}/{placement['id']}",
        json={
            "character_id": "m-12",
            "posture": "sitting",
            "role": "finance",
            "activity": "meeting",
            "employee_id": employee["id"],
            "room_id": meeting["id"],
            "x": mx,
            "y": my,
        },
        headers=owner_headers,
    )
    assert changed.status_code == 200, changed.text
    body = changed.json()
    assert body["character_id"] == "m-12" and body["posture"] == "sitting"
    assert body["role"] == "finance" and body["activity"] == "meeting"
    assert body["room_id"] == meeting["id"] and body["employee_id"] == employee["id"]
    assert body["employee_name"] == employee["name"]
    assert body["label"] == "Tamu"  # untouched fields stay

    after = _snapshot(client, owner_headers, business["id"])
    assert [item["id"] for item in after["placements"]] == [placement["id"]]
    # placing and linking is visual only: every agent keeps its status and state
    assert _agent_view(after) == before
    assert len(after["employees"]) == len(snapshot["employees"])

    # unlink and clear the role with explicit nulls; other fields stay
    unlinked = client.patch(f"{base}/{placement['id']}", json={"employee_id": None, "role": None}, headers=owner_headers)
    assert unlinked.status_code == 200, unlinked.text
    assert unlinked.json()["employee_id"] is None and unlinked.json()["role"] is None
    assert unlinked.json()["posture"] == "sitting"

    removed = client.delete(f"{base}/{placement['id']}", headers=owner_headers)
    assert removed.status_code == 200, removed.text
    assert _snapshot(client, owner_headers, business["id"])["placements"] == []
    assert client.delete(f"{base}/{placement['id']}", headers=owner_headers).status_code == 404


def test_office_placement_validation(client, business, owner_headers):
    base = f"/api/v1/businesses/{business['id']}/office/placements"
    snapshot = _snapshot(client, owner_headers, business["id"])
    room = snapshot["rooms"][0]
    x, y = _room_spot(room)
    bad_id = client.post(base, json={"character_id": "x-99", "room_id": room["id"], "x": x, "y": y}, headers=owner_headers)
    assert bad_id.status_code == 422
    bad_activity = client.post(
        base, json={"character_id": "m-01", "room_id": room["id"], "x": x, "y": y, "activity": "dancing"}, headers=owner_headers
    )
    assert bad_activity.status_code == 422
    outside = client.post(
        base, json={"character_id": "m-01", "room_id": room["id"], "x": room["x"] + room["width"] + 3, "y": y}, headers=owner_headers
    )
    assert outside.status_code in {400, 422}, outside.text

    employee = snapshot["employees"][0]
    first = client.post(
        base, json={"character_id": "m-01", "room_id": room["id"], "x": x, "y": y, "employee_id": employee["id"]}, headers=owner_headers
    )
    assert first.status_code == 201, first.text
    second = client.post(
        base, json={"character_id": "m-02", "room_id": room["id"], "x": x, "y": y, "employee_id": employee["id"]}, headers=owner_headers
    )
    assert second.status_code in {400, 409, 422}, second.text


def test_office_placement_is_tenant_scoped(client, business, owner_headers, other_user):
    snapshot = _snapshot(client, owner_headers, business["id"])
    room = snapshot["rooms"][0]
    x, y = _room_spot(room)
    response = client.post(
        f"/api/v1/businesses/{business['id']}/office/placements",
        json={"character_id": "m-01", "room_id": room["id"], "x": x, "y": y},
        headers=other_user["headers"],
    )
    assert response.status_code in {403, 404}


def _complete_task_event(business_id: str, agent_id: str, title: str) -> None:
    import uuid

    from app.core.database import SessionLocal
    from app.services.office_events import record_office_event

    db = SessionLocal()
    try:
        record_office_event(
            db,
            uuid.UUID(business_id),
            "agent.task.completed",
            agent_id=uuid.UUID(agent_id),
            payload={"title": title},
        )
    finally:
        db.close()


def test_finished_task_sends_employee_to_report_to_the_ceo(client, business, owner_headers):
    from datetime import datetime, timedelta, timezone
    import uuid

    from sqlalchemy import select

    from app.core.database import SessionLocal
    from app.models.office import EmployeeState

    snapshot = _snapshot(client, owner_headers, business["id"])
    worker = next(item for item in snapshot["employees"] if item["role_key"] == "market_researcher")
    ceo = next(item for item in snapshot["employees"] if item["role_key"] == "ceo")

    _complete_task_event(business["id"], worker["agent_id"], "Market sizing")
    _complete_task_event(business["id"], ceo["agent_id"], "Weekly plan")

    refreshed = {item["id"]: item for item in _snapshot(client, owner_headers, business["id"])["employees"]}
    # the snapshot's resync from tasks keeps a fresh report visit
    assert refreshed[worker["id"]]["state"]["state"] == "REPORTING"
    assert "Market sizing" in refreshed[worker["id"]]["state"]["activity"]
    # leadership does not report to itself; the visit never moves the stored desk position
    assert refreshed[ceo["id"]]["state"]["state"] == "IDLE"
    assert refreshed[worker["id"]]["position"] == worker["position"]

    # after the visit window the employee is back to idle
    db = SessionLocal()
    try:
        row = db.scalar(select(EmployeeState).where(EmployeeState.employee_id == uuid.UUID(worker["id"])))
        row.updated_at = datetime.now(timezone.utc) - timedelta(seconds=120)
        db.add(row)
        db.commit()
    finally:
        db.close()
    later = {item["id"]: item for item in _snapshot(client, owner_headers, business["id"])["employees"]}
    assert later[worker["id"]]["state"]["state"] == "IDLE"
