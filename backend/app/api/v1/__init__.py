from fastapi import APIRouter

from app.api.v1 import (
    auth,
    candidates,
    health,
    jobs,
    opening_companies,
    openings,
    portal,
    runs,
)

router = APIRouter(prefix="/api/v1")
router.include_router(health.router)
router.include_router(auth.router)
router.include_router(jobs.router)
router.include_router(candidates.router)
router.include_router(runs.router)
router.include_router(portal.router)
# Before openings.router: /openings/companies must not be read as /openings/{opening_id}.
router.include_router(opening_companies.router)
router.include_router(openings.router)
router.include_router(openings.board_router)
