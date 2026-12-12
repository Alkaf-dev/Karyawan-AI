from __future__ import annotations

from celery import Celery
from celery.schedules import crontab

from app.core.config import settings

celery_app = Celery(
    "karyawan",
    broker=settings.redis_url,
    backend=settings.redis_url,
    include=["app.workers.tasks"],
)

celery_app.conf.update(
    task_always_eager=settings.celery_task_always_eager,
    task_eager_propagates=True,
    task_serializer="json",
    result_serializer="json",
    accept_content=["json"],
    timezone="UTC",
    enable_utc=True,
    broker_connection_retry_on_startup=True,
    task_acks_late=True,
    task_reject_on_worker_lost=True,
)

celery_app.conf.beat_schedule = {
    "scheduled-publishing-every-5-minutes": {
        "task": "karyawan.run_scheduled_publishing",
        "schedule": crontab(minute="*/5"),
    },
    "autopilot-daily-planning": {
        "task": "karyawan.plan_autopilot_runs",
        "schedule": crontab(hour=4, minute=30),
    },
    "autonomy-daily-operations": {
        "task": "karyawan.daily_operations_tick",
        "schedule": crontab(hour=5, minute=30),
    },
    "autonomy-weekly-executive-report": {
        "task": "karyawan.weekly_executive_reports",
        "schedule": crontab(day_of_week="monday", hour=6, minute=0),
    },
    "youtube-data-retention-daily": {
        "task": "karyawan.youtube_data_retention",
        "schedule": crontab(hour=3, minute=45),
    },
    "billing-maintenance-hourly": {
        "task": "karyawan.billing_maintenance",
        "schedule": crontab(minute=15),
    },
    "local-render-watchdog": {
        "task": "karyawan.local_render_watchdog",
        "schedule": crontab(minute="*/10"),
    },
    "scheduled-jobs-tick": {
        "task": "karyawan.process_scheduled_jobs",
        "schedule": crontab(minute="*/10"),
    },
    "telegram-poll-every-minute": {
        "task": "karyawan.telegram_poll",
        "schedule": crontab(minute="*"),
    },
    "film-morning-reminder": {  # 07:00 WIB
        "task": "karyawan.film_morning_reminder",
        "schedule": crontab(hour=0, minute=0),
    },
    "film-afternoon-reminder": {  # 16:00 WIB
        "task": "karyawan.film_afternoon_reminder",
        "schedule": crontab(hour=9, minute=0),
    },
}
