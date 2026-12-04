from __future__ import annotations

import uuid

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.workflow import Workflow
from app.services.agent_registry import assign_agents_to_business
from app.services.workflows import WORKFLOW_TEMPLATES, WorkflowService


def initialize_business(db: Session, business_id: uuid.UUID) -> dict:
    assigned = assign_agents_to_business(db, business_id)
    existing_types = set(
        db.scalars(select(Workflow.workflow_type).where(Workflow.business_id == business_id)).all()
    )
    workflows_created = 0
    service = WorkflowService(db)
    for template_key in WORKFLOW_TEMPLATES:
        if template_key not in existing_types:
            service.create_from_template(business_id, template_key)
            workflows_created += 1
    return {"agents_assigned": assigned, "workflows_created": workflows_created}
