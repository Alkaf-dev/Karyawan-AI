from __future__ import annotations

import uuid
from datetime import datetime, timedelta, timezone
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.errors import AppError, NotFoundError, ValidationError
from app.models.business import Business
from app.models.content import ContentAsset, ContentIdea, ContentProject
from app.models.social import SocialAccount, SocialPost, SocialPostPlatform
from app.models.workflow import ApprovalRequest, Workflow, WorkflowRun
from app.schemas.autopilot import AutopilotRunRequest
from app.services.billing import BillingService
from app.services.content_factory import PLATFORM_LIMITS, ContentFactory
from app.services.social import PLATFORM_REGISTRY, SocialService
from app.services.workflows import WorkflowService


class AutopilotService:
    def __init__(self, db: Session):
        self.db = db

    def workflow_for_business(self, business_id: uuid.UUID, *, create: bool = True) -> Workflow | None:
        workflow = self.db.scalar(
            select(Workflow)
            .where(
                Workflow.business_id == business_id,
                Workflow.workflow_type == "content_autopilot",
            )
            .order_by(Workflow.created_at.asc())
        )
        if workflow is None and create:
            workflow = WorkflowService(self.db).create_from_template(
                business_id, "content_autopilot"
            )
        return workflow

    def create_run_for_business(
        self, business_id: uuid.UUID, payload: dict[str, Any] | AutopilotRunRequest, *,
        trigger: str = "manual",
    ) -> WorkflowRun:
        workflow = self.workflow_for_business(business_id)
        if not workflow:
            raise NotFoundError("Autopilot workflow not found")
        return self.create_run(workflow, payload, trigger=trigger)

    def create_run(
        self,
        workflow: Workflow,
        payload: dict[str, Any] | AutopilotRunRequest,
        *,
        trigger: str = "manual",
    ) -> WorkflowRun:
        if isinstance(payload, AutopilotRunRequest):
            data = payload.model_dump(mode="json")
        else:
            data = dict(payload or {})
        run = WorkflowRun(
            workflow_id=workflow.id,
            business_id=workflow.business_id,
            status="queued",
            trigger=trigger,
            input=data,
            state={"progress": "queued", "steps": [], "warnings": []},
        )
        self.db.add(run)
        self.db.commit()
        self.db.refresh(run)
        return run

    def run_from_workflow(
        self, workflow: Workflow, *, trigger: str = "manual", run_input: dict | None = None
    ) -> WorkflowRun:
        run = self.create_run(workflow, run_input or {}, trigger=trigger)
        return self.execute(run)

    def list_runs(self, business_id: uuid.UUID, limit: int = 25) -> list[WorkflowRun]:
        workflow = self.workflow_for_business(business_id, create=False)
        if not workflow:
            return []
        return list(
            self.db.scalars(
                select(WorkflowRun)
                .where(WorkflowRun.workflow_id == workflow.id)
                .order_by(WorkflowRun.created_at.desc())
                .limit(limit)
            ).all()
        )

    def execute(self, run: WorkflowRun) -> WorkflowRun:
        if run.status == "running":
            return run
        if run.status not in {"queued", "failed"}:
            return run
        business = self.db.get(Business, run.business_id) if run.business_id else None
        if not business or business.deleted_at is not None:
            return self._fail(run, "Business not found or archived")
        try:
            payload = AutopilotRunRequest.model_validate(run.input or {})
        except Exception as exc:
            return self._fail(run, f"Invalid autopilot input: {exc}")

        run.status = "running"
        run.started_at = datetime.now(timezone.utc)
        run.finished_at = None
        run.error = ""
        run.state = {**(run.state or {}), "progress": "starting", "warnings": []}
        self.db.add(run)
        self.db.commit()

        try:
            self._pipeline(run, business, payload)
        except AppError as exc:
            self._fail(run, exc.message)
        except Exception as exc:
            self._fail(run, f"Autopilot crashed: {exc}")
        self.db.refresh(run)
        return run

    def plan_daily_runs(self) -> list[str]:
        if not settings.autonomy_enabled:
            return []
        now = datetime.now(timezone.utc)
        start_of_day = now.replace(hour=0, minute=0, second=0, microsecond=0)
        businesses = self.db.scalars(
            select(Business).where(
                Business.status == "active", Business.deleted_at.is_(None)
            )
        ).all()
        run_ids: list[str] = []
        for business in businesses:
            policy = business.policy or {}
            autonomy = policy.get("autonomy") or {}
            autopilot = policy.get("autopilot") or autonomy.get("autopilot") or {}
            if not autopilot.get("enabled", False):
                continue
            if not BillingService(self.db).business_owner_has_autopilot(business):
                continue
            workflow = self.workflow_for_business(business.id)
            if not workflow:
                continue
            existing = self.db.scalar(
                select(WorkflowRun).where(
                    WorkflowRun.workflow_id == workflow.id,
                    WorkflowRun.trigger == "schedule",
                    WorkflowRun.created_at >= start_of_day,
                )
            )
            if existing:
                continue
            topic = str(autopilot.get("topic") or business.niche or business.name).strip()
            if len(topic) < 2:
                continue
            publish_hour = autopilot.get("publish_hour_utc", 9)
            try:
                publish_hour = int(publish_hour)
            except (TypeError, ValueError):
                publish_hour = 9
            publish_hour = max(0, min(23, publish_hour))
            scheduled = now.replace(hour=publish_hour, minute=0, second=0, microsecond=0)
            if scheduled <= now:
                scheduled += timedelta(days=1)
            payload = {
                "topic": topic,
                "objective": str(autopilot.get("objective") or f"Publish consistent content for {business.name}"),
                "target_audience": str(autopilot.get("target_audience") or ""),
                "platforms": autopilot.get("platforms") or ["youtube"],
                "content_type": str(autopilot.get("content_type") or "video_short"),
                "language": str(autopilot.get("language") or "en"),
                "duration_minutes": int(autopilot.get("duration_minutes") or 1),
                "tone": str(autopilot.get("tone") or ""),
                "aspect_ratio": str(autopilot.get("aspect_ratio") or "9:16"),
                "idea_count": int(autopilot.get("idea_count") or 1),
                "generate_seo": bool(autopilot.get("generate_seo", True)),
                "generate_thumbnail": bool(autopilot.get("generate_thumbnail", True)),
                "generate_voiceover": bool(autopilot.get("generate_voiceover", True)),
                "render_video": bool(autopilot.get("render_video", True)),
                "repurpose": bool(autopilot.get("repurpose", True)),
                "auto_publish": bool(autopilot.get("auto_publish", False)),
                "scheduled_at": scheduled.isoformat(),
            }
            run = self.create_run(workflow, payload, trigger="schedule")
            run_ids.append(str(run.id))
        return run_ids

    def _pipeline(self, run: WorkflowRun, business: Business, payload: AutopilotRunRequest) -> None:
        factory = ContentFactory(self.db)
        social_service = SocialService(self.db)
        platforms = payload.platforms
        unknown = [platform for platform in platforms if platform not in PLATFORM_REGISTRY]
        if unknown:
            raise ValidationError(f"Unsupported platform(s): {', '.join(unknown)}")

        self._step(run, "project", "Content project", "running")
        if payload.project_id:
            project = self.db.get(ContentProject, payload.project_id)
            if not project or project.business_id != business.id:
                raise NotFoundError("Content project not found for this business")
            project.platforms = platforms
            self.db.add(project)
            self.db.commit()
        else:
            project = ContentProject(
                business_id=business.id,
                title=payload.topic,
                description="",
                content_type=payload.content_type,
                platforms=platforms,
                objective=payload.objective,
                target_audience=payload.target_audience,
                status="idea",
            )
            self.db.add(project)
            self.db.commit()
            self.db.refresh(project)
        self._step(run, "project", "Content project", "completed", project.title)

        idea = None
        if payload.idea_id:
            idea = self.db.get(ContentIdea, payload.idea_id)
            if not idea or idea.business_id != business.id:
                raise NotFoundError("Content idea not found for this business")
        elif payload.project_id is None:
            self._step(run, "ideas", "Content ideation", "running")
            ideas = factory.generate_ideas(
                business,
                project_id=project.id,
                topic=payload.topic,
                platform=platforms[0],
                count=max(1, payload.idea_count),
                objective=payload.objective,
            )
            idea = ideas[0]
            self._step(run, "ideas", "Content ideation", "completed", idea.title)
        if idea:
            idea.status = "approved"
            project.title = idea.title[:300]
            outline = "\n".join(f"- {item}" for item in (idea.outline or []) if str(item).strip())
            project.description = (idea.angle or "")[:3000]
            if outline:
                project.description = f"{project.description}\n\nOutline:\n{outline}"[:3000]
            project.objective = (
                idea.strategic_objective or project.objective or payload.objective
            )[:500]
            project.target_audience = (
                idea.target_audience or project.target_audience or payload.target_audience
            )[:1000]
            self.db.add_all([idea, project])
            self.db.commit()

        self._step(run, "script", "Script writing", "running")
        script = factory.generate_script(
            business,
            project,
            language=payload.language,
            duration_minutes=payload.duration_minutes,
            tone=payload.tone,
        )
        self._step(
            run,
            "script",
            "Script writing",
            "completed",
            f"v{script.version} · {script.word_count} words",
        )

        seo_asset = None
        if payload.generate_seo:
            self._step(run, "seo", "SEO metadata", "running")
            try:
                factory.generate_seo(business, project)
                seo_asset = self._latest_asset(project.id, ["seo_metadata"])
                self._step(run, "seo", "SEO metadata", "completed")
            except AppError as exc:
                self._warn(run, f"SEO generation skipped: {exc.message}")
                self._step(run, "seo", "SEO metadata", "skipped", exc.message)

        thumbnail = None
        if payload.generate_thumbnail:
            self._step(run, "thumbnail", "Thumbnail", "running")
            try:
                thumbnail = factory.generate_thumbnail(
                    business, project, payload.media_prompt
                )
                self._step(run, "thumbnail", "Thumbnail", "completed", thumbnail.name)
            except AppError as exc:
                self._warn(run, f"Thumbnail skipped: {exc.message}")
                self._step(run, "thumbnail", "Thumbnail", "skipped", exc.message)

        voiceover = None
        if payload.generate_voiceover:
            self._step(run, "voiceover", "Voice-over", "running")
            try:
                voiceover = factory.generate_voiceover(business, project)
                self._step(run, "voiceover", "Voice-over", "completed", voiceover.name)
            except AppError as exc:
                self._warn(run, f"Voice-over skipped: {exc.message}")
                self._step(run, "voiceover", "Voice-over", "skipped", exc.message)

        video = None
        if payload.render_video:
            self._step(run, "render", "Video render", "running")
            if thumbnail and voiceover:
                try:
                    video = factory.render_video(business, project, payload.aspect_ratio)
                    self._step(run, "render", "Video render", "completed", video.name)
                except AppError as exc:
                    self._warn(run, f"Video render skipped: {exc.message}")
                    self._step(run, "render", "Video render", "skipped", exc.message)
            else:
                message = "Video render skipped because a thumbnail or voice-over is missing."
                self._warn(run, message)
                self._step(run, "render", "Video render", "skipped", message)

        self._step(run, "qa", "Quality gate", "running")
        reviews = factory.run_qa(
            business, project, ["quality", "platform_policy", "compliance"]
        )
        qa_ok = all(review.status == "passed" for review in reviews)
        qa_findings = [
            f"{review.review_type}: {review.status}"
            + (f" — {'; '.join(str(item) for item in review.findings[:3])}" if review.findings else "")
            for review in reviews
            if review.status != "passed"
        ]
        self._step(
            run,
            "qa",
            "Quality gate",
            "completed" if qa_ok else "failed",
            "All QA reviews passed." if qa_ok else "Publishing blocked by QA.",
        )
        for finding in qa_findings:
            self._warn(run, f"QA {finding}")

        self._step(run, "repurpose", "Platform adaptation", "running")
        posts_by_platform: dict[str, SocialPost] = {}
        if payload.repurpose:
            try:
                for platform, post in factory.repurpose_by_platform(
                    business, project, platforms
                ):
                    posts_by_platform[platform] = post
            except AppError as exc:
                self._warn(run, f"Platform adaptation skipped: {exc.message}")
        seo_meta = seo_asset.meta if seo_asset and isinstance(seo_asset.meta, dict) else {}
        seo_tags = [
            str(tag).lstrip("#")
            for tag in (seo_meta.get("tags") or [])
            if str(tag).strip()
        ][:8]
        for platform in platforms:
            if platform in posts_by_platform:
                continue
            posts_by_platform[platform] = self._fallback_post(
                business, project, script, platform, seo_tags
            )
        self._step(
            run,
            "repurpose",
            "Platform adaptation",
            "completed",
            f"{len(posts_by_platform)} platform draft(s)",
        )

        media_by_platform = self._media_for_platforms(platforms, thumbnail, video)
        scheduled_at = self._as_utc(payload.scheduled_at)
        accounts = self._accounts_for_business(
            business.id, platforms, payload.social_account_ids, run
        )
        blocked_platforms: set[str] = set()
        for platform, post in posts_by_platform.items():
            media_urls = media_by_platform.get(platform, [])
            if platform in {"youtube", "tiktok"} and not video:
                blocked_platforms.add(platform)
                self._warn(
                    run,
                    f"{platform} publishing needs a rendered video; a draft was kept.",
                )
            elif platform in {"instagram", "pinterest"} and not media_urls:
                blocked_platforms.add(platform)
                self._warn(
                    run,
                    f"{platform} publishing needs a public image or video; a draft was kept.",
                )
            post.media_urls = media_urls
            post.scheduled_at = scheduled_at
            post.status = "draft"
            post.title = self._post_title(project.title, platform)
            self.db.add(post)
            accounts_for_platform = accounts.get(platform, [])
            if not accounts_for_platform:
                self._warn(
                    run,
                    f"No connected {platform} account; the draft is ready to connect and publish.",
                )
            for account in accounts_for_platform:
                self.db.add(
                    SocialPostPlatform(
                        social_post_id=post.id,
                        social_account_id=account.id,
                        platform_key=account.platform_key,
                        status="pending",
                    )
                )
        self.db.commit()

        results: list[dict[str, Any]] = []
        approval = None
        ready_posts = [
            post
            for platform, post in posts_by_platform.items()
            if platform not in blocked_platforms and accounts.get(platform)
        ]
        if not qa_ok:
            final_status = "failed"
            final_message = "QA blocked publishing; drafts were retained for review."
        elif payload.auto_publish:
            self._step(run, "publish", "Publishing", "running")
            for post in ready_posts:
                try:
                    publish_result = social_service.publish_post(post, approved=True)
                    results.append(
                        {
                            "post_id": str(post.id),
                            "status": publish_result["status"],
                            "results": publish_result["results"],
                        }
                    )
                except AppError as exc:
                    self._warn(run, f"Publishing failed for post {post.id}: {exc.message}")
                    results.append(
                        {"post_id": str(post.id), "status": "failed", "error": exc.message}
                    )
            published = sum(
                1 for item in results if item["status"] in {"published", "scheduled"}
            )
            if published:
                final_status = "completed"
                final_message = f"{published} post(s) published or scheduled."
            elif ready_posts:
                final_status = "failed"
                final_message = "Publishing was requested but no post could be sent."
            else:
                final_status = "completed"
                final_message = "Content generated; no publish-ready targets were available."
            self._step(run, "publish", "Publishing", "completed" if published else "failed", final_message)
        elif ready_posts:
            self._step(run, "publish", "Approval request", "running")
            ready_ids = {post.id for post in ready_posts}
            approval = ApprovalRequest(
                business_id=business.id,
                action_type="content_autopilot_publish",
                risk_level="medium",
                title=f"Approve autopilot publishing: {project.title}"[:300],
                description=(
                    f"{len(ready_posts)} platform post(s) passed QA and are ready for owner approval."
                ),
                payload={
                    "workflow_run_id": str(run.id),
                    "social_post_ids": [str(post.id) for post in ready_posts],
                    "platforms": [
                        platform
                        for platform, post in posts_by_platform.items()
                        if post.id in ready_ids
                    ],
                },
            )
            self.db.add(approval)
            for post in ready_posts:
                post.status = "pending_approval"
                self.db.add(post)
                for target in self.db.scalars(
                    select(SocialPostPlatform).where(
                        SocialPostPlatform.social_post_id == post.id
                    )
                ).all():
                    target.status = "pending_approval"
                    self.db.add(target)
            self.db.commit()
            final_status = "awaiting_approval"
            final_message = "Approval requested for qualified platform posts."
            self._step(run, "publish", "Approval request", "completed", final_message)
        else:
            final_status = "completed"
            final_message = "Content generated; drafts are ready for review and account connection."
            self._step(run, "publish", "Publishing", "skipped", final_message)

        state = dict(run.state or {})
        state.update(
            {
                "progress": final_status,
                "message": final_message,
                "project_id": str(project.id),
                "idea_id": str(idea.id) if idea else None,
                "script_id": str(script.id),
                "seo_asset_id": str(seo_asset.id) if seo_asset else None,
                "asset_ids": {
                    "thumbnail": str(thumbnail.id) if thumbnail else None,
                    "voiceover": str(voiceover.id) if voiceover else None,
                    "video": str(video.id) if video else None,
                },
                "social_post_ids": [str(post.id) for post in posts_by_platform.values()],
                "platforms": platforms,
                "qa_status": "passed" if qa_ok else "failed",
                "qa_findings": qa_findings,
                "approval_id": str(approval.id) if approval else None,
                "publish_results": results,
                "blocked_platforms": sorted(blocked_platforms),
                "scheduled_at": scheduled_at.isoformat() if scheduled_at else None,
            }
        )
        run.state = state
        run.status = final_status
        run.error = "" if final_status in {"completed", "awaiting_approval"} else final_message
        run.finished_at = datetime.now(timezone.utc)
        self.db.add(run)
        self.db.commit()

    def _fallback_post(
        self,
        business: Business,
        project: ContentProject,
        script,
        platform: str,
        hashtags: list[str],
    ) -> SocialPost:
        limits = PLATFORM_LIMITS.get(platform, {})
        caption = f"{script.hook}\n\n{script.body}\n\n{script.cta}".strip()
        caption = caption[: int(limits.get("caption_max") or 5000)]
        post = SocialPost(
            business_id=business.id,
            content_project_id=project.id,
            title=project.title[:300],
            caption=caption,
            hashtags=hashtags,
            status="draft",
        )
        self.db.add(post)
        self.db.commit()
        self.db.refresh(post)
        return post

    def _post_title(self, title: str, platform: str) -> str:
        limit = int(PLATFORM_LIMITS.get(platform, {}).get("title_max") or 300)
        return title[:limit]

    def _media_for_platforms(
        self,
        platforms: list[str],
        thumbnail: ContentAsset | None,
        video: ContentAsset | None,
    ) -> dict[str, list[str]]:
        image_url = thumbnail.storage_url if thumbnail else ""
        video_url = video.storage_url if video else ""
        media: dict[str, list[str]] = {}
        for platform in platforms:
            if platform in {"youtube", "tiktok"}:
                media[platform] = [video_url] if video_url else []
            elif platform == "instagram":
                media[platform] = [video_url or image_url] if (video_url or image_url) else []
            elif platform in {"facebook", "pinterest"}:
                media[platform] = [image_url] if image_url else []
            else:
                media[platform] = []
        return media

    def _accounts_for_business(
        self,
        business_id: uuid.UUID,
        platforms: list[str],
        requested_ids: list[uuid.UUID],
        run: WorkflowRun,
    ) -> dict[str, list[SocialAccount]]:
        query = select(SocialAccount).where(
            SocialAccount.business_id == business_id,
            SocialAccount.platform_key.in_(platforms),
        )
        if requested_ids:
            query = query.where(SocialAccount.id.in_(requested_ids))
        else:
            query = query.where(SocialAccount.status == "connected")
        accounts = self.db.scalars(query.order_by(SocialAccount.created_at.asc())).all()
        if requested_ids:
            found = {account.id for account in accounts}
            missing = [str(account_id) for account_id in requested_ids if account_id not in found]
            if missing:
                self._warn(run, f"Social account(s) not found: {', '.join(missing)}")
            disconnected = [
                account.platform_key for account in accounts if account.status != "connected"
            ]
            if disconnected:
                self._warn(
                    run,
                    f"Disconnected account(s) ignored: {', '.join(sorted(set(disconnected)))}",
                )
                accounts = [account for account in accounts if account.status == "connected"]
        by_platform: dict[str, list[SocialAccount]] = {platform: [] for platform in platforms}
        seen: set[tuple[str, uuid.UUID]] = set()
        for account in accounts:
            key = (account.platform_key, account.id)
            if key in seen:
                continue
            seen.add(key)
            by_platform.setdefault(account.platform_key, []).append(account)
        return by_platform

    def _latest_asset(self, project_id: uuid.UUID, asset_types: list[str]) -> ContentAsset | None:
        return self.db.scalar(
            select(ContentAsset)
            .where(
                ContentAsset.project_id == project_id,
                ContentAsset.asset_type.in_(asset_types),
            )
            .order_by(ContentAsset.created_at.desc())
        )

    @staticmethod
    def _as_utc(value: datetime | None) -> datetime | None:
        if value is None:
            return None
        if value.tzinfo is None:
            return value.replace(tzinfo=timezone.utc)
        return value.astimezone(timezone.utc)

    def _step(
        self,
        run: WorkflowRun,
        key: str,
        label: str,
        status: str,
        detail: str = "",
    ) -> None:
        state = dict(run.state or {})
        steps = [dict(step) for step in (state.get("steps") or [])]
        entry = {
            "key": key,
            "label": label,
            "status": status,
            "detail": str(detail)[:1000],
            "at": datetime.now(timezone.utc).isoformat(),
        }
        for index, step in enumerate(steps):
            if step.get("key") == key:
                steps[index] = {**step, **entry}
                break
        else:
            steps.append(entry)
        state["steps"] = steps[-40:]
        state["current_step"] = key
        state["step_status"] = status
        run.state = state
        self.db.add(run)
        self.db.commit()

    def _warn(self, run: WorkflowRun, message: str) -> None:
        state = dict(run.state or {})
        warnings = list(state.get("warnings") or [])
        warnings.append(str(message)[:1000])
        state["warnings"] = warnings[-40:]
        run.state = state
        self.db.add(run)
        self.db.commit()

    def _fail(self, run: WorkflowRun, message: str) -> WorkflowRun:
        state = dict(run.state or {})
        state["progress"] = "failed"
        state["message"] = str(message)[:2000]
        run.state = state
        run.status = "failed"
        run.error = str(message)[:3000]
        run.finished_at = datetime.now(timezone.utc)
        if not run.started_at:
            run.started_at = run.finished_at
        self.db.add(run)
        self.db.commit()
        return run
