from __future__ import annotations

import uuid

from app.core.database import SessionLocal
from app.workers.celery_app import celery_app


@celery_app.task(name="karyawan.execute_task", bind=True, max_retries=2, default_retry_delay=30)
def execute_task(self, task_id: str):
    from app.services.task_executor import TaskExecutor

    db = SessionLocal()
    try:
        task = TaskExecutor(db).execute(uuid.UUID(task_id))
        return {"task_id": task_id, "status": task.status, "error": task.error}
    except Exception as exc:
        raise self.retry(exc=exc)
    finally:
        db.close()


@celery_app.task(name="karyawan.run_workflow", bind=True, max_retries=1, default_retry_delay=60)
def run_workflow(self, workflow_id: str, payload: dict | None = None):
    from app.models.workflow import Workflow
    from app.services.workflows import WorkflowService

    db = SessionLocal()
    try:
        workflow = db.get(Workflow, uuid.UUID(workflow_id))
        if not workflow:
            return {"workflow_id": workflow_id, "status": "not_found"}
        run = WorkflowService(db).run(workflow, trigger="queue", run_input=payload or {})
        return {"workflow_run_id": str(run.id), "status": run.status}
    finally:
        db.close()


@celery_app.task(name="karyawan.run_content_autopilot")
def run_content_autopilot(run_id: str):
    from app.models.workflow import WorkflowRun
    from app.services.autopilot import AutopilotService

    db = SessionLocal()
    try:
        run = db.get(WorkflowRun, uuid.UUID(run_id))
        if not run:
            return {"workflow_run_id": run_id, "status": "not_found"}
        executed = AutopilotService(db).execute(run)
        return {
            "workflow_run_id": str(executed.id),
            "status": executed.status,
            "error": executed.error,
        }
    finally:
        db.close()


@celery_app.task(name="karyawan.plan_autopilot_runs")
def plan_autopilot_runs():
    from app.services.autopilot import AutopilotService

    db = SessionLocal()
    try:
        run_ids = AutopilotService(db).plan_daily_runs()
        for run_id in run_ids:
            run_content_autopilot.delay(run_id)
        return {"planned": len(run_ids), "run_ids": run_ids}
    finally:
        db.close()


@celery_app.task(name="karyawan.run_scheduled_publishing")
def run_scheduled_publishing():
    from app.services.social import SocialService

    db = SessionLocal()
    try:
        results = SocialService(db).run_due_scheduled_jobs(limit=20)
        return {"processed": len(results), "results": results}
    finally:
        db.close()


@celery_app.task(name="karyawan.daily_operations_tick")
def daily_operations_tick():
    from app.services.autonomy import AutonomyService

    db = SessionLocal()
    try:
        return AutonomyService(db).daily_operations_tick()
    finally:
        db.close()


@celery_app.task(name="karyawan.weekly_executive_reports")
def weekly_executive_reports():
    from app.services.autonomy import AutonomyService

    db = SessionLocal()
    try:
        return AutonomyService(db).weekly_executive_reports()
    finally:
        db.close()


@celery_app.task(name="karyawan.process_scheduled_jobs")
def process_scheduled_jobs():
    from app.services.autonomy import AutonomyService

    db = SessionLocal()
    try:
        return AutonomyService(db).process_due_scheduled_jobs()
    finally:
        db.close()


@celery_app.task(name="karyawan.billing_maintenance")
def billing_maintenance():
    from app.services.billing import BillingService
    from app.services.payments import PaymentService

    db = SessionLocal()
    try:
        expired_orders = PaymentService(db).expire_stale()
        subscriptions = BillingService(db).expire_and_remind()
        return {"expired_orders": expired_orders, **subscriptions}
    finally:
        db.close()


@celery_app.task(name="karyawan.youtube_data_retention")
def youtube_data_retention():
    from app.services.youtube import enforce_youtube_data_retention

    db = SessionLocal()
    try:
        return enforce_youtube_data_retention(db)
    finally:
        db.close()


@celery_app.task(name="karyawan.assemble_local_render")
def assemble_local_render(project_id: str, aspect_ratio: str = "16:9"):
    from app.services.local_render import LocalRenderService

    db = SessionLocal()
    try:
        video = LocalRenderService(db).assemble(uuid.UUID(project_id), aspect_ratio)
        return {"project_id": project_id, "video_asset_id": str(video.id) if video else None}
    finally:
        db.close()


@celery_app.task(name="karyawan.write_film_plan")
def write_film_plan(series_id: str):
    import logging

    from app.services.film_plan import FilmPlanWriter

    db = SessionLocal()
    try:
        series = FilmPlanWriter(db).write(uuid.UUID(series_id))
        return {"series_id": series_id, "plan_status": series.plan_status}
    except Exception as exc:  # noqa: BLE001 - recorded on the series, never raised
        logging.getLogger(__name__).exception("Film plan task failed")
        from app.models.film import FilmSeries

        db.rollback()
        series = db.get(FilmSeries, uuid.UUID(series_id))
        if series and series.plan_status == "drafting":
            series.plan_status = "draft_failed"
            series.plan_error = str(getattr(exc, "message", exc))[:1000]
            db.commit()
        return {"series_id": series_id, "error": str(exc)[:200]}
    finally:
        db.close()


@celery_app.task(name="karyawan.write_film_script")
def write_film_script(episode_id: str):
    import logging

    from app.services.film_script import FilmScriptWriter

    db = SessionLocal()
    try:
        from app.services.film_review import review_after_writing

        episode = FilmScriptWriter(db).write(uuid.UUID(episode_id))
        review_after_writing(db, episode.id)  # the fact checker may approve it and start the next one
        db.refresh(episode)
        return {"episode_id": episode_id, "status": episode.status}
    except Exception as exc:  # noqa: BLE001 - the writer recorded draft_failed; never raise
        logging.getLogger(__name__).exception("Film script task failed")
        return {"episode_id": episode_id, "error": str(getattr(exc, "message", exc))[:200]}
    finally:
        db.close()


PUBLISH_RETRIES = 2
PUBLISH_RETRY_SECONDS = 600


@celery_app.task(name="karyawan.publish_film_episode", bind=True, max_retries=PUBLISH_RETRIES)
def publish_film_episode(self, episode_id: str):
    """Stage 2: assemble the episode video and upload it to YouTube; network/quota errors retry later."""
    import logging

    from app.core.errors import ExternalServiceError
    from app.services.film_publish import FilmPublisher

    db = SessionLocal()
    try:
        final = self.request.retries >= PUBLISH_RETRIES
        episode = FilmPublisher(db).run(uuid.UUID(episode_id), final_attempt=final)
        return {"episode_id": episode_id, "video_status": episode.video_status}
    except ExternalServiceError as exc:
        raise self.retry(exc=exc, countdown=PUBLISH_RETRY_SECONDS)
    except Exception as exc:  # noqa: BLE001 - recorded on the episode; never raise
        logging.getLogger(__name__).exception("Film publish task failed")
        return {"episode_id": episode_id, "error": str(getattr(exc, "message", exc))[:200]}
    finally:
        db.close()


@celery_app.task(name="karyawan.render_shorts")
def render_shorts(project_id: str):
    from app.services.shorts import ShortsService

    db = SessionLocal()
    try:
        return {"project_id": project_id, "rendered": ShortsService(db).render_pending(uuid.UUID(project_id))}
    finally:
        db.close()


@celery_app.task(name="karyawan.local_render_watchdog")
def local_render_watchdog():
    from app.services.local_render import LocalRenderService

    db = SessionLocal()
    try:
        return {"given_up": LocalRenderService(db).watchdog()}
    finally:
        db.close()


def _run_film_task(name: str, body):
    import logging

    db = SessionLocal()
    try:
        return body(db)
    except Exception:
        logging.getLogger(__name__).exception("%s failed", name)
        return None
    finally:
        db.close()


@celery_app.task(name="karyawan.telegram_poll")
def telegram_poll():
    from app.services.telegram import TelegramService

    def body(db):
        service = TelegramService(db)
        return {"handled": service.poll() if service.enabled() else 0}

    return _run_film_task("telegram_poll", body)


@celery_app.task(name="karyawan.film_morning_reminder")
def film_morning_reminder():
    from app.services.film_reminders import morning_reminder

    return _run_film_task("film_morning_reminder", lambda db: {"sent": morning_reminder(db)})


@celery_app.task(name="karyawan.film_afternoon_reminder")
def film_afternoon_reminder():
    from app.services.film_reminders import afternoon_reminder

    return _run_film_task("film_afternoon_reminder", lambda db: {"sent": afternoon_reminder(db)})
