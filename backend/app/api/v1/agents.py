from __future__ import annotations

import uuid

from fastapi import APIRouter
from sqlalchemy import or_, select

from app.core.deps import CurrentUser, DB, PaginationDep, require_business_access
from app.core.errors import NotFoundError, PermissionDeniedError, ValidationError
from app.models.agent import (
    AgentAssignment,
    AgentDepartment,
    AgentExecutionLog,
    AgentMemory,
    AgentMessage,
    AgentPerformance,
    AIAgent,
)
from app.models.business import Business, BusinessMember
from app.schemas.agent import (
    AgentCreate,
    AgentMessageOut,
    AgentOut,
    AgentUpdate,
    AssignmentCreate,
    AssignmentOut,
    DepartmentOut,
    ExecutionLogOut,
    MemoryCreate,
    MemoryOut,
    PerformanceOut,
)
from app.schemas.common import MessageResponse
from app.services.agent_registry import get_agents_for_business
from app.services.audit import record_audit
from app.services.business_setup import initialize_business
from app.services.office_events import record_office_event

router = APIRouter(tags=["agents"])


def _accessible_business_ids(db, user) -> set[uuid.UUID]:
    if user.is_superuser:
        return set(db.scalars(select(Business.id)).all())
    owned = set(db.scalars(select(Business.id).where(Business.owner_id == user.id)).all())
    member = set(db.scalars(select(BusinessMember.business_id).where(BusinessMember.user_id == user.id)).all())
    return owned | member


def _agent_access(db, user, agent_id: uuid.UUID, business_id: uuid.UUID | None = None) -> AIAgent:
    agent = db.get(AIAgent, agent_id)
    if not agent:
        raise NotFoundError("Agent not found")
    if agent.business_id:
        if business_id and business_id != agent.business_id:
            raise NotFoundError("Agent not found")
        require_business_access(db, user, agent.business_id)
    elif business_id:
        require_business_access(db, user, business_id)
    elif not user.is_superuser:
        raise ValidationError("business_id is required to access a shared agent's records")
    return agent


@router.get("/departments", response_model=list[DepartmentOut])
def list_departments(db: DB, user: CurrentUser):
    return db.scalars(select(AgentDepartment).order_by(AgentDepartment.order_index.asc())).all()


@router.get("/agents", response_model=list[AgentOut])
def list_agents(
    db: DB,
    user: CurrentUser,
    business_id: uuid.UUID | None = None,
    status_filter: str | None = None,
    department_id: uuid.UUID | None = None,
):
    if business_id:
        require_business_access(db, user, business_id)
        agents = get_agents_for_business(db, business_id)
    elif user.is_superuser:
        agents = list(db.scalars(select(AIAgent).order_by(AIAgent.name.asc())).all())
    else:
        ids = _accessible_business_ids(db, user)
        agents = list(
            db.scalars(
                select(AIAgent).where(or_(AIAgent.business_id.is_(None), AIAgent.business_id.in_(ids)))
            ).all()
        )
    if status_filter:
        agents = [a for a in agents if a.status == status_filter]
    if department_id:
        agents = [a for a in agents if a.department_id == department_id]
    return sorted(agents, key=lambda a: (a.role_key, a.name))


@router.post("/agents", response_model=AgentOut, status_code=201)
def create_agent(payload: AgentCreate, db: DB, user: CurrentUser):
    if payload.business_id:
        require_business_access(db, user, payload.business_id, minimum_role="manager")
    elif not user.is_superuser:
        raise PermissionDeniedError("Only a superuser can create shared agents")
    department = None
    if payload.department_key:
        department = db.scalar(
            select(AgentDepartment).where(AgentDepartment.key == payload.department_key)
        )
        if not department:
            raise ValidationError("Unknown department key")
    agent = AIAgent(
        business_id=payload.business_id,
        department_id=department.id if department else None,
        name=payload.name,
        role_key=payload.role_key,
        role_title=payload.role_title,
        description=payload.description,
        seniority=payload.seniority,
        permission_level=payload.permission_level,
        reports_to_role_key=payload.reports_to_role_key,
        provider=payload.provider,
        model=payload.model,
        temperature=payload.temperature,
        system_prompt=payload.system_prompt,
        capabilities=payload.capabilities,
        config=payload.config,
        status="active",
    )
    db.add(agent)
    db.flush()
    if payload.business_id:
        db.add(
            AgentAssignment(
                agent_id=agent.id,
                business_id=payload.business_id,
                responsibility=payload.role_title,
                is_active=True,
            )
        )
    record_audit(
        db,
        action="agents.created",
        user_id=user.id,
        business_id=payload.business_id,
        entity_type="ai_agent",
        entity_id=str(agent.id),
    )
    db.commit()
    db.refresh(agent)
    if agent.business_id:
        record_office_event(
            db,
            agent.business_id,
            "agent.created",
            agent_id=agent.id,
            payload={
                "name": agent.name,
                "role_key": agent.role_key,
                "role_title": agent.role_title,
            },
        )
    return agent


@router.get("/agents/{agent_id}", response_model=AgentOut)
def get_agent(agent_id: uuid.UUID, db: DB, user: CurrentUser, business_id: uuid.UUID | None = None):
    agent = _agent_access(db, user, agent_id, business_id)
    if not agent.business_id and business_id:
        if not any(a.agent_id == agent.id for a in db.scalars(
            select(AgentAssignment).where(
                AgentAssignment.agent_id == agent.id,
                AgentAssignment.business_id == business_id,
                AgentAssignment.is_active.is_(True),
            )
        ).all()):
            raise NotFoundError("Agent is not assigned to this business")
    return agent


@router.patch("/agents/{agent_id}", response_model=AgentOut)
def update_agent(agent_id: uuid.UUID, payload: AgentUpdate, db: DB, user: CurrentUser):
    agent = db.get(AIAgent, agent_id)
    if not agent:
        raise NotFoundError("Agent not found")
    if agent.business_id:
        require_business_access(db, user, agent.business_id, minimum_role="manager")
    else:
        if not user.is_superuser:
            raise PermissionDeniedError("Shared agents can only be edited by a superuser")
    for field, value in payload.model_dump(exclude_unset=True).items():
        setattr(agent, field, value)
    db.add(agent)
    record_audit(
        db,
        action="agents.updated",
        user_id=user.id,
        business_id=agent.business_id,
        entity_type="ai_agent",
        entity_id=str(agent.id),
    )
    db.commit()
    db.refresh(agent)
    return agent


@router.post("/agents/{agent_id}/pause", response_model=AgentOut)
def pause_agent(agent_id: uuid.UUID, db: DB, user: CurrentUser):
    return _set_agent_status(db, user, agent_id, "paused")


@router.post("/agents/{agent_id}/resume", response_model=AgentOut)
def resume_agent(agent_id: uuid.UUID, db: DB, user: CurrentUser):
    return _set_agent_status(db, user, agent_id, "active")


def _set_agent_status(db, user, agent_id: uuid.UUID, status: str) -> AIAgent:
    agent = db.get(AIAgent, agent_id)
    if not agent:
        raise NotFoundError("Agent not found")
    if agent.business_id:
        require_business_access(db, user, agent.business_id, minimum_role="manager")
    elif not user.is_superuser:
        raise PermissionDeniedError("Shared agents can only be changed by a superuser")
    agent.status = status
    db.add(agent)
    record_audit(
        db,
        action=f"agents.{status}",
        user_id=user.id,
        business_id=agent.business_id,
        entity_type="ai_agent",
        entity_id=str(agent.id),
    )
    db.commit()
    db.refresh(agent)
    if agent.business_id:
        record_office_event(
            db,
            agent.business_id,
            "agent.status.changed",
            agent_id=agent.id,
            payload={
                "state": "PAUSED" if status == "paused" else "IDLE",
                "status": status,
                "activity": "Agent paused by owner" if status == "paused" else "Agent available",
            },
        )
    return agent


@router.post("/agents/{agent_id}/assignments", response_model=AssignmentOut, status_code=201)
def assign_agent(agent_id: uuid.UUID, payload: AssignmentCreate, db: DB, user: CurrentUser):
    agent = db.get(AIAgent, agent_id)
    if not agent:
        raise NotFoundError("Agent not found")
    require_business_access(db, user, payload.business_id, minimum_role="manager")
    if agent.business_id and agent.business_id != payload.business_id:
        raise ValidationError("This agent belongs to another business")
    assignment = db.scalar(
        select(AgentAssignment).where(
            AgentAssignment.agent_id == agent_id, AgentAssignment.business_id == payload.business_id
        )
    )
    if not assignment:
        assignment = AgentAssignment(
            agent_id=agent_id, business_id=payload.business_id, responsibility=payload.responsibility
        )
        db.add(assignment)
    else:
        assignment.responsibility = payload.responsibility
        assignment.is_active = True
        db.add(assignment)
    db.commit()
    db.refresh(assignment)
    record_office_event(
        db,
        assignment.business_id,
        "agent.assigned",
        agent_id=assignment.agent_id,
        payload={
            "assignment_id": str(assignment.id),
            "responsibility": assignment.responsibility,
        },
    )
    return assignment


@router.get("/agents/{agent_id}/assignments", response_model=list[AssignmentOut])
def list_assignments(agent_id: uuid.UUID, db: DB, user: CurrentUser):
    _agent_access(db, user, agent_id)
    return db.scalars(select(AgentAssignment).where(AgentAssignment.agent_id == agent_id)).all()


@router.delete("/agents/{agent_id}/assignments/{assignment_id}", response_model=MessageResponse)
def unassign_agent(
    agent_id: uuid.UUID, assignment_id: uuid.UUID, db: DB, user: CurrentUser
):
    assignment = db.get(AgentAssignment, assignment_id)
    if not assignment or assignment.agent_id != agent_id:
        raise NotFoundError("Assignment not found")
    require_business_access(db, user, assignment.business_id, minimum_role="manager")
    db.delete(assignment)
    db.commit()
    return MessageResponse(message="Assignment removed")


@router.get("/agents/{agent_id}/memories", response_model=list[MemoryOut])
def list_memories(
    agent_id: uuid.UUID,
    db: DB,
    user: CurrentUser,
    pagination: PaginationDep,
    business_id: uuid.UUID | None = None,
):
    agent = _agent_access(db, user, agent_id, business_id)
    query = select(AgentMemory).where(AgentMemory.agent_id == agent.id)
    if agent.business_id is None:
        query = query.where(AgentMemory.business_id == business_id)
    return db.scalars(
        query.order_by(AgentMemory.created_at.desc()).offset(pagination.offset).limit(pagination.limit)
    ).all()


@router.post("/agents/{agent_id}/memories", response_model=MemoryOut, status_code=201)
def create_memory(agent_id: uuid.UUID, payload: MemoryCreate, db: DB, user: CurrentUser):
    agent = db.get(AIAgent, agent_id)
    if not agent:
        raise NotFoundError("Agent not found")
    business_id = payload.business_id or agent.business_id
    if not business_id:
        raise ValidationError("business_id is required when storing memory for a shared agent")
    require_business_access(db, user, business_id, minimum_role="manager")
    if agent.business_id and agent.business_id != business_id:
        raise ValidationError("Agent does not belong to this business")
    memory = AgentMemory(
        agent_id=agent.id,
        business_id=business_id,
        layer=payload.layer,
        memory_type=payload.memory_type,
        content=payload.content,
        meta=payload.meta,
        importance=payload.importance,
    )
    db.add(memory)
    db.commit()
    db.refresh(memory)
    return memory


@router.get("/agents/{agent_id}/messages", response_model=list[AgentMessageOut])
def list_messages(
    agent_id: uuid.UUID,
    db: DB,
    user: CurrentUser,
    pagination: PaginationDep,
    business_id: uuid.UUID | None = None,
):
    agent = _agent_access(db, user, agent_id, business_id)
    query = select(AgentMessage).where(
        or_(AgentMessage.sender_agent_id == agent.id, AgentMessage.recipient_agent_id == agent.id)
    )
    if agent.business_id is None and business_id:
        query = query.where(AgentMessage.business_id == business_id)
    return db.scalars(
        query.order_by(AgentMessage.created_at.desc()).offset(pagination.offset).limit(pagination.limit)
    ).all()


@router.get("/agents/{agent_id}/logs", response_model=list[ExecutionLogOut])
def list_logs(
    agent_id: uuid.UUID,
    db: DB,
    user: CurrentUser,
    pagination: PaginationDep,
    business_id: uuid.UUID | None = None,
):
    agent = _agent_access(db, user, agent_id, business_id)
    query = select(AgentExecutionLog).where(AgentExecutionLog.agent_id == agent.id)
    if agent.business_id is None and business_id:
        query = query.where(AgentExecutionLog.business_id == business_id)
    return db.scalars(
        query.order_by(AgentExecutionLog.started_at.desc())
        .offset(pagination.offset)
        .limit(pagination.limit)
    ).all()


@router.get("/agents/{agent_id}/performance", response_model=list[PerformanceOut])
def agent_performance(
    agent_id: uuid.UUID,
    db: DB,
    user: CurrentUser,
    business_id: uuid.UUID | None = None,
):
    agent = _agent_access(db, user, agent_id, business_id)
    query = select(AgentPerformance).where(AgentPerformance.agent_id == agent.id)
    if agent.business_id is None and business_id:
        query = query.where(AgentPerformance.business_id == business_id)
    return db.scalars(query.order_by(AgentPerformance.updated_at.desc())).all()
