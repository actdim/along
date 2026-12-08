"""Main API router aggregating all endpoints with fail-closed service-mode auth."""

from fastapi import APIRouter, Depends

from .auth_api import require_authenticated_operator, router as auth_router
from .entities_api import router as entities_router
from .events_api import router as events_router
from .kb_api import router as kb_router
from .metrics_api import router as metrics_router
from .runs_api import router as runs_router

api_router = APIRouter(prefix="/api")

# Authentication endpoints remain reachable unauthenticated to initiate/poll login
api_router.include_router(auth_router)

# All repository data, SSE, and run endpoints enforce operator auth when service_mode=True
_protected = [Depends(require_authenticated_operator)]
api_router.include_router(metrics_router, dependencies=_protected)
api_router.include_router(entities_router, dependencies=_protected)
api_router.include_router(kb_router, dependencies=_protected)
api_router.include_router(events_router, dependencies=_protected)
api_router.include_router(runs_router)
