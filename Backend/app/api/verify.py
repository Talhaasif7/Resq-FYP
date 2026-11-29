import asyncio
from uuid import uuid4

from uuid import UUID

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Query, Request, Response, WebSocket, WebSocketDisconnect
from starlette.concurrency import run_in_threadpool

from app.core.config import settings
from app.db.accounts import AccountRepository, get_account_repository
from app.db.app_settings import SettingsRepository, get_settings_repository
from app.db.notifications import NotificationRepository, get_notification_repository
from app.db.reports import DuplicateVoteError, ReportRepository, get_report_repository
from app.models.reports import (Crisis, ExtendInput, ReportInput, ReportResponse, ResolveInput, VerificationResult,
                                VoteInput)
from app.services.accounts import AccountAccess, get_account_access
from app.models.reputation import Reputation, ReviewCrisis, SimilarReport
from app.services.duplicates import assess as assess_duplicates, find_matches
from app.services.auth_provider import CurrentUser
from app.services.accounts import get_approved_user, get_verified_volunteer
from app.services.events import feed_events
from app.services.rate_limit import RateLimiter

router = APIRouter(prefix="/verify", tags=["verification"])
scoring_slots = asyncio.Semaphore(2)


@router.post("/report", response_model=ReportResponse, status_code=201)
async def verify_incident_report(report: ReportInput, request: Request, background: BackgroundTasks,
                                 user: CurrentUser = Depends(get_approved_user),
                                 repository: ReportRepository = Depends(get_report_repository),
                                 accounts: AccountRepository = Depends(get_account_repository),
                                 notifications: NotificationRepository = Depends(get_notification_repository),
                                 platform: SettingsRepository = Depends(get_settings_repository)):
    from app.services.verification import verification_engine

    limiter: RateLimiter = request.app.state.rate_limiter
    await limiter.check("incident-ip", request.client.host if request.client else "unknown", 5)

    try:
        await asyncio.wait_for(scoring_slots.acquire(), timeout=0.1)
    except TimeoutError:
        raise HTTPException(503, "Report analysis is busy. Please try again shortly.", headers={"Retry-After": "5"}) from None
    crisis = Crisis(id=str(uuid4()), title=report.title, titleUr=report.title_ur or report.title,
                    description=report.description, descriptionUr=report.description_ur or "",
                    location=report.location, locationUr=report.location,
                    category=report.category, severity=report.severity, trustScore=50,
                    latitude=report.latitude, longitude=report.longitude)
    threshold = (await run_in_threadpool(platform.current)).suspicious_threshold
    try:
        # The reporter's earned reputation (verified +10, rejected -5) feeds the advisory score.
        reputation = await run_in_threadpool(repository.reputation, user.id)
        recent = await run_in_threadpool(repository.recent_reports, report.latitude, report.longitude)
        duplicates = assess_duplicates(crisis, user.id, recent)
        result = await run_in_threadpool(verification_engine.verify_report, title=report.title,
                  description=report.description, category=report.category, location=report.location,
                  reporter_trust_score=reputation.trustScore, title_ur=report.title_ur, description_ur=report.description_ur,
                  duplicates=duplicates, suspicious_threshold=threshold)
    finally:
        scoring_slots.release()
    # NLP scores are advisory, not independent evidence. Human moderation controls publication.
    crisis.trustScore = result["ai_trust_rating"]
    crisis.status = "suspicious" if result["ai_trust_rating"] < threshold else "pending"
    crisis.aiFlagged = crisis.status == "suspicious"
    saved = await run_in_threadpool(repository.save_report, crisis, user.id)
    from app.services.staff_alerts import report_awaiting_review
    background.add_task(report_awaiting_review, accounts, notifications, user.id, saved.status == "suspicious")
    return ReportResponse(verification=VerificationResult.model_validate(result), new_report=saved)


@router.get("/feed", response_model=list[Crisis])
def get_crisis_feed(limit: int = Query(100, ge=1, le=200),
                    repository: ReportRepository = Depends(get_report_repository)):
    return repository.list_reports(limit=limit)


@router.get("/review", response_model=list[ReviewCrisis])
def get_review_queue(user: CurrentUser = Depends(get_verified_volunteer),
                      repository: ReportRepository = Depends(get_report_repository)):
    reports = repository.list_reports(review=True)
    scores = repository.reporter_scores([report.id for report in reports])
    queue = []
    for report in reports:
        recent = repository.recent_reports(report.latitude, report.longitude)
        similar = [SimilarReport(id=match.report.id, title=match.report.title, status=match.report.status,
                                 similarity=match.similarity, distanceKm=match.distance_km)
                   for match in find_matches(report, recent)[:5]]
        queue.append(ReviewCrisis(**report.model_dump(), reporterTrustScore=scores.get(report.id, 50),
                                  similarReports=similar))
    return queue


@router.get("/reputation", response_model=Reputation)
def my_reputation(user: CurrentUser = Depends(get_approved_user),
                  repository: ReportRepository = Depends(get_report_repository)):
    return repository.reputation(user.id)


@router.post("/vote", response_model=Crisis)
async def vote_incident(vote: VoteInput, user: CurrentUser = Depends(get_verified_volunteer),
                        repository: ReportRepository = Depends(get_report_repository)):
    try:
        updated = await run_in_threadpool(repository.vote, str(vote.report_id), user.id, vote.action,
                                          vote.hazard_radius_m)
    except DuplicateVoteError:
        raise HTTPException(409, "You have already reviewed this report.") from None
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from None
    if updated is None:
        raise HTTPException(404, "Incident report not found.")
    await feed_events.publish()
    return updated


def require_lifecycle_moderator(access: AccountAccess = Depends(get_account_access)) -> AccountAccess:
    get_verified_volunteer(access)
    return access


async def moderated_incident(report_id: UUID, access: AccountAccess, repository: ReportRepository) -> Crisis:
    crisis = await run_in_threadpool(repository.get, str(report_id))
    if crisis is None or not crisis.verified:
        raise HTTPException(404, "No active verified crisis with this ID.")
    if crisis.source != "community" and not access.view.is_admin:
        raise HTTPException(403, "Only an administrator can end or extend official alerts.")
    return crisis


@router.post("/incidents/{report_id}/resolve", response_model=Crisis)
async def resolve_incident(report_id: UUID, data: ResolveInput,
                           access: AccountAccess = Depends(require_lifecycle_moderator),
                           repository: ReportRepository = Depends(get_report_repository)):
    """FR-09 hazard lifecycle: the crisis is over; it leaves the feed and stops blocking routes."""
    await moderated_incident(report_id, access, repository)
    resolved = await run_in_threadpool(repository.resolve, str(report_id), access.user.id, data.note)
    if resolved is None:
        raise HTTPException(409, "This crisis is already resolved.")
    await feed_events.publish()
    return resolved


@router.post("/incidents/{report_id}/extend", response_model=Crisis)
async def extend_incident(report_id: UUID, data: ExtendInput,
                          access: AccountAccess = Depends(require_lifecycle_moderator),
                          repository: ReportRepository = Depends(get_report_repository)):
    """The crisis is still happening: keep it active (and blocking routes) for longer."""
    await moderated_incident(report_id, access, repository)
    extended = await run_in_threadpool(repository.extend, str(report_id), data.hours)
    if extended is None:
        raise HTTPException(409, "This crisis is no longer active.")
    await feed_events.publish()
    return extended


@router.get("/stats")
def trust_stats(response: Response, days: int = Query(30, ge=1, le=365),
                repository: ReportRepository = Depends(get_report_repository)):
    """FR-14: real verification statistics for the AI Trust Panel."""
    response.headers["Cache-Control"] = "public, max-age=60"
    return repository.trust_stats(days)


@router.get("/health")
def health_check():
    return {"status": "ok", "storage": settings.REPORT_STORE,
            "analysis": "ml_enabled" if settings.ENABLE_ML_MODELS else "heuristic",
            "routing_available": settings.ROUTING_ENABLED, "dispatch_available": False,
            "official_feeds_enabled": True}


@router.websocket("/stream")
async def crisis_stream(websocket: WebSocket):
    origin = websocket.headers.get("origin")
    if origin and origin not in settings.CORS_ORIGINS:
        await websocket.close(code=1008)
        return
    await websocket.accept()
    try:
        async with feed_events.subscribe() as queue:
            await websocket.send_json({"type": "connected"})
            while True:
                try:
                    event = await asyncio.wait_for(queue.get(), timeout=20)
                except TimeoutError:
                    event = {"type": "heartbeat"}
                await asyncio.wait_for(websocket.send_json(event), timeout=5)
    except (WebSocketDisconnect, RuntimeError, TimeoutError):
        pass
