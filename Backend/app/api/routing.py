from fastapi import APIRouter, Depends, Response
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import text

from app.db.routing import get_routing_session
from app.models.routing import RoutingArea, RoutingCoverage, SafeRouteInput, SafeRouteResponse
from app.services.auth_provider import CurrentUser
from app.services.accounts import get_approved_user
from app.services.routing import calculate_safe_route

router = APIRouter(prefix="/routing", tags=["safe routing"])


@router.get("/coverage", response_model=RoutingCoverage)
async def coverage(session: AsyncSession = Depends(get_routing_session)) -> RoutingCoverage:
    rows = await session.execute(text("SELECT name,source,imported_at,extensions.ST_XMin(coverage) AS west,"
        "extensions.ST_YMin(coverage) AS south,extensions.ST_XMax(coverage) AS east,extensions.ST_YMax(coverage) AS north "
        "FROM public.routing_regions WHERE active ORDER BY name LIMIT 100"))
    return RoutingCoverage(areas=[RoutingArea(name=row.name,source=row.source,imported_at=row.imported_at,
        bounds=(row.west,row.south,row.east,row.north)) for row in rows])


@router.post("/safe-route", response_model=SafeRouteResponse)
async def safe_route(data: SafeRouteInput, response: Response,
                     user: CurrentUser = Depends(get_approved_user),
                     session: AsyncSession = Depends(get_routing_session)) -> SafeRouteResponse:
    response.headers["Cache-Control"] = "no-store"
    return await calculate_safe_route(data, session)
