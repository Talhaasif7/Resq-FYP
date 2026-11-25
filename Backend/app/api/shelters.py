"""Public shelter directory, proximity search and administrator maintenance."""
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, Response
from starlette.concurrency import run_in_threadpool

from app.db.shelters import SEARCH_RADII_KM, ShelterRepository, get_shelter_repository
from app.models.reports import Shelter
from app.models.shelters import NearbyShelters, OccupancyUpdate, ShelterInput, ShelterRecord
from app.services.accounts import AccountAccess, get_admin

router = APIRouter(tags=["shelters"])


@router.get("/verify/shelters", response_model=list[Shelter])
async def list_shelters(repository: ShelterRepository = Depends(get_shelter_repository)):
    return await run_in_threadpool(repository.list_active)


@router.get("/verify/shelters/nearby", response_model=NearbyShelters)
async def nearby_shelters(response: Response,
                          lat: float = Query(ge=23.0, le=37.5, allow_inf_nan=False),
                          lng: float = Query(ge=60.0, le=78.0, allow_inf_nan=False),
                          repository: ShelterRepository = Depends(get_shelter_repository)):
    # Coordinates are neither logged nor stored; proxies must not cache them.
    response.headers["Cache-Control"] = "no-store"
    for radius in SEARCH_RADII_KM:
        shelters = await run_in_threadpool(repository.within, lat, lng, radius)
        if shelters:
            return NearbyShelters(radiusKm=radius, expanded=radius != SEARCH_RADII_KM[0], shelters=shelters)
    return NearbyShelters(radiusKm=SEARCH_RADII_KM[-1], expanded=True, shelters=[])


admin_router = APIRouter(prefix="/api/v1/admin/shelters", tags=["shelter administration"])


@admin_router.get("", response_model=list[ShelterRecord])
async def admin_list(response: Response, admin: AccountAccess = Depends(get_admin),
                     repository: ShelterRepository = Depends(get_shelter_repository)):
    response.headers["Cache-Control"] = "no-store"
    return await run_in_threadpool(repository.list_all)


@admin_router.post("", response_model=ShelterRecord, status_code=201)
async def admin_create(data: ShelterInput, admin: AccountAccess = Depends(get_admin),
                       repository: ShelterRepository = Depends(get_shelter_repository)):
    return await run_in_threadpool(repository.create, data, admin.user.id)


@admin_router.post("/{shelter_id}", response_model=ShelterRecord)
async def admin_update(shelter_id: UUID, data: ShelterInput, admin: AccountAccess = Depends(get_admin),
                       repository: ShelterRepository = Depends(get_shelter_repository)):
    record = await run_in_threadpool(repository.update, str(shelter_id), data, admin.user.id)
    if record is None:
        raise HTTPException(404, "Shelter not found.")
    return record


@admin_router.post("/{shelter_id}/occupancy", response_model=ShelterRecord)
async def admin_occupancy(shelter_id: UUID, data: OccupancyUpdate, admin: AccountAccess = Depends(get_admin),
                          repository: ShelterRepository = Depends(get_shelter_repository)):
    current = await run_in_threadpool(repository.get, str(shelter_id))
    if current is None:
        raise HTTPException(404, "Shelter not found.")
    if data.occupancy > current.capacity:
        raise HTTPException(422, "Occupancy cannot exceed capacity.")
    values = current.model_dump(exclude={"id", "updatedAt"})
    values["occupancy"] = data.occupancy
    record = await run_in_threadpool(repository.update, str(shelter_id), ShelterInput(**values), admin.user.id)
    if record is None:
        raise HTTPException(404, "Shelter not found.")
    return record
