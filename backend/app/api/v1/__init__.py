from fastapi import APIRouter, Depends

from app.api.deps import staff_user
from app.api.v1 import (
    analytics,
    auth,
    candidates,
    global_search,
    health,
    jobs,
    me,
    opening_companies,
    openings,
    portal,
    prep,
    programs,
    runs,
)

router = APIRouter(prefix="/api/v1")
# Team-only routers: a candidate's account is refused before any handler runs, so a new
# endpoint here can't leak to candidates by forgetting a check.
STAFF = [Depends(staff_user)]
router.include_router(health.router)
router.include_router(auth.router)
router.include_router(jobs.router, dependencies=STAFF)
router.include_router(candidates.router, dependencies=STAFF)
router.include_router(runs.router, dependencies=STAFF)
router.include_router(prep.router, dependencies=STAFF)
router.include_router(analytics.router, dependencies=STAFF)
router.include_router(portal.router)
router.include_router(me.router)
# Public list (the sign-up form); changes need a team account (per endpoint).
router.include_router(programs.router)
# Before openings.router: /openings/companies and /openings/global-search must not
# be read as /openings/{opening_id}.
router.include_router(opening_companies.router, dependencies=STAFF)
router.include_router(global_search.router, dependencies=STAFF)
router.include_router(openings.router, dependencies=STAFF)
router.include_router(openings.board_router)
