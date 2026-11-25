"""One bounded server-side calculation; no straight-line navigation fallback."""
import asyncio

from fastapi import HTTPException
from pydantic import TypeAdapter
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.routing import SafeRouteInput, SafeRouteResponse

route_adapter: TypeAdapter[SafeRouteResponse] = TypeAdapter(SafeRouteResponse)


async def calculate_safe_route(data: SafeRouteInput, session: AsyncSession) -> SafeRouteResponse:
    try:
        async with asyncio.timeout(1.9):
            result = await session.execute(text("SELECT public.resq_safe_route(:olon,:olat,:dlon,:dlat)"),
                {"olon": data.origin.longitude, "olat": data.origin.latitude,
                 "dlon": data.destination.longitude, "dlat": data.destination.latitude})
            payload = result.scalar_one()
    except TimeoutError:
        raise HTTPException(504, "Route calculation timed out. Please try again.") from None
    except DBAPIError as exc:
        code = getattr(exc.orig, "sqlstate", None)
        if code == "57014":
            raise HTTPException(504, "Route calculation timed out. Please try again.") from None
        if code == "22023":
            raise HTTPException(422, "Choose different endpoints within the supported 50 km range.") from None
        raise HTTPException(503, "Hazard-aware routing is temporarily unavailable.") from None
    if not isinstance(payload, dict):
        raise HTTPException(503, "The routing service returned an invalid response.")
    status = payload.get("status")
    if status == "ROAD_NETWORK_UNAVAILABLE":
        raise HTTPException(503, "Road routing is not available in this area yet.")
    if status in {"ENDPOINT_NOT_ON_ROAD", "IDENTICAL_ROAD_ENDPOINTS", "ROUTE_TOO_LONG"}:
        raise HTTPException(422, "Choose different road locations within the supported 50 km route range.")
    if status == "ROUTING_CAPACITY_EXCEEDED":
        raise HTTPException(503, "This route area is too busy to calculate safely. Please try again.")
    return route_adapter.validate_python(payload)
