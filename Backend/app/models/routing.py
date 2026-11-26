"""GeoJSON and bounded request/response contracts for road-constrained routing."""
from datetime import datetime
from math import asin, cos, radians, sin, sqrt
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

Longitude = Annotated[float, Field(ge=-180, le=180, allow_inf_nan=False)]
Latitude = Annotated[float, Field(ge=-90, le=90, allow_inf_nan=False)]
Position = tuple[Longitude, Latitude]
NO_ROUTE_MESSAGE = "No safe alternative route found. Please stay in place and await updates."


class Coordinate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    latitude: float = Field(ge=23, le=37.5, allow_inf_nan=False)
    longitude: float = Field(ge=60, le=78, allow_inf_nan=False)


class SafeRouteInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    origin: Coordinate
    destination: Coordinate

    @model_validator(mode="after")
    def distance_is_supported(self) -> "SafeRouteInput":
        dlat = radians(self.destination.latitude - self.origin.latitude)
        dlon = radians(self.destination.longitude - self.origin.longitude)
        a = sin(dlat / 2) ** 2 + cos(radians(self.origin.latitude)) * cos(radians(self.destination.latitude)) * sin(dlon / 2) ** 2
        distance = 2 * 6371008.8 * asin(sqrt(min(a, 1)))
        # The database repeats this using spheroidal geography distance. A small
        # allowance here prevents rejecting an in-range geodesic due to approximation.
        if distance < 1 or distance > 50200:
            raise ValueError("Choose different endpoints no more than 50 km apart.")
        return self


class LineString(BaseModel):
    model_config = ConfigDict(extra="forbid")
    type: Literal["LineString"]
    coordinates: list[Position] = Field(min_length=2, max_length=100000)


class MultiPolygon(BaseModel):
    model_config = ConfigDict(extra="forbid")
    type: Literal["MultiPolygon"]
    coordinates: list[list[list[Position]]]


class RouteBlocker(BaseModel):
    """An active crisis whose hazard area the ordinary route passes through."""
    model_config = ConfigDict(extra="ignore")
    id: str
    title: str
    title_ur: str
    category: str | None = None
    severity: str | None = None
    location: str | None = None
    location_ur: str | None = None
    radius_m: float
    latitude: float
    longitude: float


class DirectRoute(BaseModel):
    """FR-09: the ordinary shortest road route and whether a crisis blocks it."""
    model_config = ConfigDict(extra="forbid")
    route: LineString
    distance_m: float = Field(gt=0, le=60000, allow_inf_nan=False)
    blocked: bool
    blockers: list[RouteBlocker]


class SafeRouteFound(BaseModel):
    model_config = ConfigDict(extra="forbid")
    status: Literal["SAFE_ROUTE_FOUND"]
    message: str
    safe_route: LineString
    hazards: MultiPolygon
    distance_m: float = Field(gt=0, le=50000, allow_inf_nan=False)
    snapped_origin: Position
    snapped_destination: Position
    checked_at: datetime
    expires_at: datetime
    hazard_version: int = Field(ge=0)
    graph_version: int = Field(ge=0)
    network: str
    source: str
    direct: DirectRoute | None = None


class NoSafeRoute(BaseModel):
    model_config = ConfigDict(extra="forbid")
    status: Literal["NO_SAFE_ROUTE_FOUND"] = "NO_SAFE_ROUTE_FOUND"
    message: str = NO_ROUTE_MESSAGE
    safe_route: None = None
    direct: DirectRoute | None = None


SafeRouteResponse = Annotated[SafeRouteFound | NoSafeRoute, Field(discriminator="status")]


class RoutingArea(BaseModel):
    name: str
    bounds: tuple[float, float, float, float]
    source: str
    imported_at: datetime


class RoutingCoverage(BaseModel):
    areas: list[RoutingArea]
