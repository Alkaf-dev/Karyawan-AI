from __future__ import annotations

import uuid
from datetime import datetime, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.errors import NotFoundError, ValidationError
from app.models.social import SocialPost, SocialPostPlatform
from app.models.workflow import ApprovalRequest, Task
from app.services.audit import record_audit
from app.services.office_events import record_office_event


class ApprovalService:
    def __init__(self, db: Session):
        self.db = db

    def _autopilot_run(self, approval: ApprovalRequest):
        from app.models.workflow import WorkflowRun

        run_id = (approval.payload or {}).get("workflow_run_id")
        if not run_id:
            return None
        try:
            parsed_id = uuid.UUID(str(run_id))
        except (TypeError, ValueError):
            return None
        run = self.db.get(WorkflowRun, parsed_id)
        if not run or run.business_id != approval.business_id:
            return None
        return run

    def decide(
        self,
        approval: ApprovalRequest,
        *,
        user_id: uuid.UUID,
        decision: str,
        note: str = "",
        execute_follow_up: bool = True,
    ) -> dict:
        if approval.status != "pending":
            raise ValidationError(f"Approval is already {approval.status}")
        if decision not in {"approved", "rejected"}:
            raise ValidationError("Decision must be 'approved' or 'rejected'")
        approval.status = decision
        approval.decided_by_user_id = user_id
        approval.decision_note = note
        approval.decided_at = datetime.now(timezone.utc)
        self.db.add(approval)

        result: dict = {"approval_id": str(approval.id), "status": decision, "follow_up": "none"}

        if decision == "approved" and execute_follow_up:
            if approval.action_type == "budget_override":
                task = self.db.get(Task, approval.task_id) if approval.task_id else None
                if task:
                    task.input = {**(task.input or {}), "_budget_override": True}
                    task.status = "pending"
                    task.error = ""
                    self.db.add(task)
                    self.db.commit()
                    from app.services.task_executor import TaskExecutor

                    executed = TaskExecutor(self.db).execute(task.id)
                    result["follow_up"] = "task_executed"
                    result["task_status"] = executed.status
                    if executed.status == "completed" and executed.workflow_run_id:
                        from app.models.workflow import WorkflowRun
                        from app.services.workflows import WorkflowService

                        run = self.db.get(WorkflowRun, executed.workflow_run_id)
                        if run:
                            result["workflow_run_status"] = WorkflowService(self.db).resume(run).status
            elif approval.action_type in {"social_publish", "content_autopilot_publish"}:
                if approval.action_type == "content_autopilot_publish":
                    post_ids = (approval.payload or {}).get("social_post_ids") or []
                else:
                    post_ids = [(approval.payload or {}).get("social_post_id")]
                from app.services.social import SocialService

                service = SocialService(self.db)
                publish_results = []
                for post_id in post_ids:
                    if not post_id:
                        continue
                    post = self.db.get(SocialPost, uuid.UUID(str(post_id)))
                    if not post or post.business_id != approval.business_id:
                        raise NotFoundError("Social post referenced by approval was not found")
                    published = service.publish_post(post, approved=True)
                    publish_results.append(
                        {
                            "post_id": str(post.id),
                            "status": published["status"],
                            "results": published["results"],
                        }
                    )
                result["follow_up"] = "published"
                if approval.action_type == "content_autopilot_publish":
                    result["publish"] = publish_results
                    run = self._autopilot_run(approval)
                    if run:
                        published = sum(
                            1
                            for item in publish_results
                            if item["status"] in {"published", "scheduled"}
                        )
                        state = dict(run.state or {})
                        state.update(
                            {
                                "progress": "completed" if published else "failed",
                                "message": (
                                    f"{published} approved post(s) published or scheduled."
                                    if published
                                    else "Publishing failed after approval."
                                ),
                                "publish_results": publish_results,
                            }
                        )
                        run.state = state
                        run.status = "completed" if published else "failed"
                        run.error = "" if published else "Publishing failed after approval."
                        run.finished_at = datetime.now(timezone.utc)
                        self.db.add(run)
                elif publish_results:
                    result["publish"] = publish_results[0]
            elif approval.action_type in {"task_execution", "content_generation"}:
                task = self.db.get(Task, approval.task_id) if approval.task_id else None
                if task:
                    task.status = "completed"
                    task.completed_at = datetime.now(timezone.utc)
                    self.db.add(task)
                    self.db.commit()
                    result["follow_up"] = "task_marked_completed"
                    if task.workflow_run_id:
                        from app.models.workflow import WorkflowRun
                        from app.services.workflows import WorkflowService

                        run = self.db.get(WorkflowRun, task.workflow_run_id)
                        if run:
                            result["workflow_run_status"] = WorkflowService(self.db).resume(run).status
            elif approval.action_type == "sponsorship_outreach":
                from app.models.monetization import Sponsorship

                sponsorship_id = (approval.payload or {}).get("sponsorship_id")
                sponsorship = (
                    self.db.get(Sponsorship, uuid.UUID(str(sponsorship_id)))
                    if sponsorship_id
                    else None
                )
                if sponsorship:
                    sponsorship.status = "proposal_ready"
                    self.db.add(sponsorship)
                    self.db.commit()
                    result["follow_up"] = "sponsorship_marked_proposal_ready"
                    result["note"] = "No external message was sent; this build has no email integration."
        elif decision == "rejected":
            if approval.action_type in {"social_publish", "content_autopilot_publish"}:
                if approval.action_type == "content_autopilot_publish":
                    post_ids = (approval.payload or {}).get("social_post_ids") or []
                else:
                    post_ids = [(approval.payload or {}).get("social_post_id")]
                for post_id in post_ids:
                    if not post_id:
                        continue
                    post = self.db.get(SocialPost, uuid.UUID(str(post_id)))
                    if post:
                        post.status = "draft"
                        self.db.add(post)
                        targets = self.db.scalars(
                            select(SocialPostPlatform).where(SocialPostPlatform.social_post_id == post.id)
                        ).all()
                        for target in targets:
                            if target.status == "pending_approval":
                                target.status = "rejected"
                                target.error = "Owner rejected the publication"
                                self.db.add(target)
                if approval.action_type == "content_autopilot_publish":
                    run = self._autopilot_run(approval)
                    if run:
                        state = dict(run.state or {})
                        state.update(
                            {
                                "progress": "completed",
                                "message": "Publishing was rejected; drafts were retained.",
                            }
                        )
                        run.state = state
                        run.status = "completed"
                        run.error = ""
                        run.finished_at = datetime.now(timezone.utc)
                        self.db.add(run)
            if approval.task_id:
                task = self.db.get(Task, approval.task_id)
                if task and task.status == "awaiting_approval":
                    task.status = "cancelled"
                    task.error = "Owner rejected the action"
                    self.db.add(task)
            result["follow_up"] = "cancelled"

        record_audit(
            self.db,
            action=f"approval.{decision}",
            user_id=user_id,
            business_id=approval.business_id,
            entity_type="approval_request",
            entity_id=str(approval.id),
            details={"action_type": approval.action_type, "note": note},
        )
        self.db.commit()
        record_office_event(
            self.db,
            approval.business_id,
            "approval.resolved",
            agent_id=approval.requested_by_agent_id,
            task_id=approval.task_id,
            payload={
                "approval_id": str(approval.id),
                "decision": decision,
                "action_type": approval.action_type,
                "title": approval.title,
                "note": note,
            },
        )
        return result
