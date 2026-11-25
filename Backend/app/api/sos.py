"""SOS signals (FR-15): sender actions and the verified-responder queue."""
import asyncio
import logging
from datetime import datetime, timezone
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from starlette.concurrency import run_in_threadpool

from app.core.config import settings
from app.db.accounts import AccountRepository, get_account_repository
from app.db.notifications import NotificationRepository, get_notification_repository
from app.db.sos import SOSConflict, SOSRepository, get_sos_repository, to_signal
from app.models.sos import ResponderSOS, SOSInput, SOSLocationUpdate, SOSReceipt, SOSSignal
from app.services.accounts import get_approved_user, get_verified_volunteer
from app.services.auth_provider import CurrentUser, get_current_user
from app.services.rate_limit import RateLimiter

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/verify/sos", tags=["sos"])
responder_router = APIRouter(prefix="/api/v1/responders/sos", tags=["sos responders"])
# Strong references so fire-and-forget notifications are not garbage collected.
_background: set[asyncio.Task] = set()

NO_DISPATCH = ("ResQ has alerted its verified volunteers and administrators. ResQ does not dispatch "
               "emergency services: call Rescue 1122 or 15 directly.")


def responder_ids(accounts: AccountRepository, requester: str) -> list[str]:
    ids = {*accounts.verified_volunteer_ids(), *settings.ACCOUNT_ADMIN_USER_IDS}
    ids.discard(requester)
    return sorted(ids)


def sos_message(signal_id: str, city: str | None) -> dict:
    place_en, place_ur = (f" near {city}", f" ({city})") if city else ("", "")
    return {"event_id": f"sos-{signal_id}", "published_at": datetime.now(timezone.utc).isoformat(),
            "severity": "critical", "url": "/responders/sos",
            "en": {"title": f"SOS: someone needs help{place_en}", "body": "Open the ResQ responder queue."},
            "ur": {"title": f"ایس او ایس: کسی کو مدد درکار ہے{place_ur}", "body": "ریسکیو رسپانڈر فہرست کھولیں۔"}}


async def alert_responders(notifications: NotificationRepository, message: dict, ids: list[str]) -> None:
    from app.services.push import web_push
    try:
        sent = await web_push.notify(notifications, message, ids)
        logger.info("SOS push accepted for %d device(s)", sent)
    except Exception:
        # The responder queue still lists the signal; push is best effort.
        logger.warning("SOS push delivery failed")


def conflict(exc: SOSConflict) -> HTTPException:
    return HTTPException(409, f"This SOS is already {exc.args[0]}.")


@router.post("", response_model=SOSReceipt, status_code=202)
async def trigger_sos(signal: SOSInput, request: Request, response: Response,
                      user: CurrentUser = Depends(get_approved_user),
                      repository: SOSRepository = Depends(get_sos_repository),
                      accounts: AccountRepository = Depends(get_account_repository),
                      notifications: NotificationRepository = Depends(get_notification_repository)):
    limiter: RateLimiter = request.app.state.rate_limiter
    await limiter.check("sos-user", user.id, 20)
    response.headers["Cache-Control"] = "no-store"
    row, created = await run_in_threadpool(repository.create_or_refresh, user.id, signal)
    ids = await run_in_threadpool(responder_ids, accounts, user.id)
    if created and ids:
        record = await run_in_threadpool(accounts.get, user.id)
        city = record.application.city if record else None
        task = asyncio.create_task(alert_responders(notifications, sos_message(row["id"], city), ids))
        _background.add(task)
        task.add_done_callback(_background.discard)
    return SOSReceipt(id=row["id"], status=row["status"], responders_alerted=len(ids), message=NO_DISPATCH)


@router.get("/active", response_model=SOSSignal | None)
async def my_open_sos(response: Response, user: CurrentUser = Depends(get_current_user),
                      repository: SOSRepository = Depends(get_sos_repository)):
    response.headers["Cache-Control"] = "no-store"
    row = await run_in_threadpool(repository.open_for_user, user.id)
    return to_signal(row) if row else None


@router.post("/{signal_id}/location", response_model=SOSSignal)
async def update_location(signal_id: UUID, update: SOSLocationUpdate, user: CurrentUser = Depends(get_current_user),
                          repository: SOSRepository = Depends(get_sos_repository)):
    row = await run_in_threadpool(repository.update_location, str(signal_id), user.id, update)
    if row is None:
        raise HTTPException(404, "No open SOS with this ID belongs to you.")
    return to_signal(row)


@router.post("/{signal_id}/cancel", response_model=SOSSignal)
async def cancel(signal_id: UUID, user: CurrentUser = Depends(get_current_user),
                 repository: SOSRepository = Depends(get_sos_repository)):
    try:
        row = await run_in_threadpool(repository.transition, str(signal_id), user.id, "cancelled", owner=user.id)
    except SOSConflict as exc:
        raise conflict(exc) from None
    if row is None:
        raise HTTPException(404, "No SOS with this ID belongs to you.")
    return to_signal(row)


@responder_router.get("", response_model=list[ResponderSOS])
async def open_queue(response: Response, responder: CurrentUser = Depends(get_verified_volunteer),
                     repository: SOSRepository = Depends(get_sos_repository),
                     accounts: AccountRepository = Depends(get_account_repository)):
    response.headers["Cache-Control"] = "no-store"
    rows = await run_in_threadpool(repository.open_signals)
    people: dict[str, object] = {}
    for user_id in {row["user_id"] for row in rows} | {row["acknowledged_by"] for row in rows if row.get("acknowledged_by")}:
        people[user_id] = await run_in_threadpool(accounts.get, user_id)
    queue = []
    for row in rows:
        person = people.get(row["user_id"])
        helper = people.get(row.get("acknowledged_by"))
        queue.append(ResponderSOS(**to_signal(row).model_dump(),
                                  requester_name=person.application.full_name if person else "ResQ member",
                                  requester_phone=person.application.phone if person else None,
                                  requester_city=person.application.city if person else None,
                                  acknowledged_by=helper.application.full_name if helper else None))
    return queue


async def respond(signal_id: UUID, target: str, responder: CurrentUser, repository: SOSRepository) -> SOSSignal:
    try:
        row = await run_in_threadpool(repository.transition, str(signal_id), responder.id, target)
    except SOSConflict as exc:
        raise conflict(exc) from None
    if row is None:
        raise HTTPException(404, "SOS not found.")
    return to_signal(row)


@responder_router.post("/{signal_id}/acknowledge", response_model=SOSSignal)
async def acknowledge(signal_id: UUID, responder: CurrentUser = Depends(get_verified_volunteer),
                      repository: SOSRepository = Depends(get_sos_repository)):
    return await respond(signal_id, "acknowledged", responder, repository)


@responder_router.post("/{signal_id}/resolve", response_model=SOSSignal)
async def resolve(signal_id: UUID, responder: CurrentUser = Depends(get_verified_volunteer),
                  repository: SOSRepository = Depends(get_sos_repository)):
    return await respond(signal_id, "resolved", responder, repository)
