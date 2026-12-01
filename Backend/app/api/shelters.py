"""Public shelter directory, proximity search and administrator maintenance."""
from datetime import datetime, timezone
from uuid import UUID

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Query, Request, Response
from starlette.concurrency import run_in_threadpool

from app.db.accounts import AccountRepository, get_account_repository
from app.db.notifications import NotificationRepository, get_notification_repository
from app.db.shelters import SEARCH_RADII_KM, ShelterRepository, get_shelter_repository, reviewed
from app.models.reports import Shelter
from app.models.shelters import (NearbyShelters, OccupancyUpdate, ShelterDecision, ShelterInput, ShelterProposal,
                                 ShelterRecord, ShelterReview, ShelterSubmission)
from app.services.accounts import AccountAccess, get_admin, get_approved_user, get_verified_volunteer
from app.services.auth_provider import CurrentUser, get_current_user
from app.services.geo import distance_km
from app.services.rate_limit import RateLimiter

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
    values = current.model_dump(exclude={"id", "updatedAt", "review"})
    values["occupancy"] = data.occupancy
    record = await run_in_threadpool(repository.update, str(shelter_id), ShelterInput(**values), admin.user.id)
    if record is None:
        raise HTTPException(404, "Shelter not found.")
    return record


# ---------------------------------------------------------------- public registration and verification
community_router = APIRouter(prefix="/api/v1/shelters", tags=["shelter registration"])
DUPLICATE_RADIUS_KM = 0.1


@community_router.post("", response_model=ShelterSubmission, status_code=201)
async def register_shelter(data: ShelterProposal, request: Request, background: BackgroundTasks,
                           user: CurrentUser = Depends(get_approved_user),
                           repository: ShelterRepository = Depends(get_shelter_repository),
                           accounts: AccountRepository = Depends(get_account_repository),
                           notifications: NotificationRepository = Depends(get_notification_repository)):
    """Any approved member can register a shelter; it stays hidden until a verifier approves it."""
    limiter: RateLimiter = request.app.state.rate_limiter
    await limiter.check("shelter-register", user.id, 5, 3600)
    nearby = [record for record in await run_in_threadpool(repository.list_all)
              if (record.active or (record.review and record.review.status == "pending"))
              and distance_km(data.latitude, data.longitude, record.latitude, record.longitude) <= DUPLICATE_RADIUS_KM]
    if nearby:
        raise HTTPException(409, "A shelter is already registered or awaiting verification at this location.")
    review = ShelterReview(status="pending", submitted_by=user.id, submitted_at=datetime.now(timezone.utc))
    record = await run_in_threadpool(repository.create, data, user.id, review)
    from app.services.staff_alerts import shelter_submitted
    background.add_task(shelter_submitted, accounts, notifications, user.id)
    return ShelterSubmission(**record.model_dump())


@community_router.get("/mine", response_model=list[ShelterSubmission])
async def my_shelters(response: Response, user: CurrentUser = Depends(get_current_user),
                      repository: ShelterRepository = Depends(get_shelter_repository)):
    response.headers["Cache-Control"] = "no-store"
    return [ShelterSubmission(**record.model_dump())
            for record in await run_in_threadpool(repository.by_review, None, user.id)]


@community_router.get("/review", response_model=list[ShelterSubmission])
async def review_queue(response: Response, verifier: CurrentUser = Depends(get_verified_volunteer),
                       repository: ShelterRepository = Depends(get_shelter_repository),
                       accounts: AccountRepository = Depends(get_account_repository)):
    response.headers["Cache-Control"] = "no-store"
    queue = []
    for record in await run_in_threadpool(repository.by_review, "pending"):
        submitter = await run_in_threadpool(accounts.get, record.review.submitted_by)
        queue.append(ShelterSubmission(**record.model_dump(),
                                       submitted_by_name=submitter.application.full_name if submitter else None))
    return queue


@community_router.post("/{shelter_id}/review", response_model=ShelterSubmission)
async def review_shelter(shelter_id: UUID, data: ShelterDecision,
                         verifier: CurrentUser = Depends(get_verified_volunteer),
                         repository: ShelterRepository = Depends(get_shelter_repository)):
    """KYC-verified volunteers and administrators verify or reject a registered shelter."""
    record = await run_in_threadpool(repository.get, str(shelter_id))
    if record is None or record.review is None:
        raise HTTPException(404, "Shelter registration not found.")
    if record.review.submitted_by == verifier.id:
        raise HTTPException(403, "You cannot verify a shelter you registered.")
    if record.review.status != "pending":
        raise HTTPException(409, f"This shelter is already {record.review.status}.")
    saved = await run_in_threadpool(repository.save, reviewed(record, verifier.id, data.decision, data.note), verifier.id)
    return ShelterSubmission(**saved.model_dump())
