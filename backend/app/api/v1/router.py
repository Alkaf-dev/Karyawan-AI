from fastapi import APIRouter

from app.api.v1 import (
    agents,
    ai,
    analytics,
    auth,
    autopilot,
    billing,
    businesses,
    content,
    films,
    monetization,
    notifications,
    office,
    render_agent,
    research,
    shorts,
    social,
    tasks,
    users,
    workflows,
    youtube,
)

api_router = APIRouter()
api_router.include_router(auth.router)
api_router.include_router(users.router)
api_router.include_router(businesses.router)
api_router.include_router(agents.router)
api_router.include_router(tasks.router)
api_router.include_router(workflows.router)
api_router.include_router(research.router)
api_router.include_router(content.router)
api_router.include_router(autopilot.router)
api_router.include_router(social.router)
api_router.include_router(youtube.router)
api_router.include_router(monetization.router)
api_router.include_router(analytics.router)
api_router.include_router(ai.router)
api_router.include_router(notifications.router)
api_router.include_router(office.router)
api_router.include_router(render_agent.router)
api_router.include_router(shorts.router)
api_router.include_router(films.router)
api_router.include_router(billing.router)
