from fastapi import APIRouter

from app.api.routes import (
    activity,
    auth,
    automation,
    brands,
    escalations,
    inbox,
    knowledge,
    meta,
    overview,
    personality,
    reports,
    settings,
    simulation,
    health,
    ops,
)

api_router = APIRouter(prefix="/api")

api_router.include_router(auth.router, tags=["auth"])
api_router.include_router(overview.router, tags=["overview"])
api_router.include_router(brands.router, tags=["brands"])
api_router.include_router(personality.router, tags=["personality"])
api_router.include_router(knowledge.router, tags=["knowledge"])
api_router.include_router(inbox.router, tags=["inbox"])
api_router.include_router(escalations.router, tags=["escalations"])
api_router.include_router(automation.router, tags=["automation"])
api_router.include_router(meta.router, tags=["meta"])
api_router.include_router(reports.router, tags=["reports"])
api_router.include_router(activity.router, tags=["activity"])
api_router.include_router(settings.router, tags=["settings"])
api_router.include_router(simulation.router)
api_router.include_router(health.router)
api_router.include_router(ops.router)
