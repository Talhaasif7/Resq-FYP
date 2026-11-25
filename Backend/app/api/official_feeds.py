"""Admin-only review; community reviewers cannot publish government advisories."""
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import ValidationError
from starlette.concurrency import run_in_threadpool

from app.db.official_feeds import OfficialConflict, OfficialRepository, get_official_repository
from app.models.official_feeds import OfficialDecision, OfficialEvent, OfficialRecord, PublicAdvisory
from app.services.accounts import AccountAccess, get_account_access
from app.services.events import feed_events
from app.services.official_feeds import make_incident
from app.services.cap_feeds import public_cap_advisory

router = APIRouter(prefix="/api/v1/admin/official-feeds", tags=["official feed administration"])
public_router = APIRouter(prefix="/api/v1/official-advisories", tags=["source advisories"])


@public_router.get("", response_model=list[PublicAdvisory])
async def current_advisories(response: Response,
                             repository: OfficialRepository = Depends(get_official_repository)) -> list[PublicAdvisory]:
    response.headers["Cache-Control"] = "no-store"
    records = await run_in_threadpool(repository.cap_advisories)
    advisories = [item for record in records if (item := public_cap_advisory(record)) is not None]
    return sorted(advisories, key=lambda item: item.issued_at, reverse=True)[:20]


def require_admin(access: AccountAccess = Depends(get_account_access)) -> AccountAccess:
    if not access.view.is_admin:
        raise HTTPException(403, "Official feed review requires an administrator.")
    return access


@router.get("/status")
def status(request: Request, response: Response, admin: AccountAccess = Depends(require_admin)):
    response.headers["Cache-Control"] = "no-store"
    poller = getattr(request.app.state,"official_feed_poller",None)
    return {"enabled":poller is not None,"sources":poller.health if poller else {}}


@router.get("/pending", response_model=list[OfficialRecord])
def pending(response: Response, admin: AccountAccess = Depends(require_admin),
            repository: OfficialRepository = Depends(get_official_repository)) -> list[OfficialRecord]:
    response.headers["Cache-Control"] = "no-store"
    return repository.pending()


@router.post("/{record_id}/decision", response_model=OfficialRecord)
async def decide(record_id: UUID, decision: OfficialDecision, response: Response,
                 admin: AccountAccess = Depends(require_admin),
                 repository: OfficialRepository = Depends(get_official_repository)) -> OfficialRecord:
    record = await run_in_threadpool(repository.get,str(record_id))
    if record is None:
        raise HTTPException(404, "Official event not found.")
    incident = None
    if decision.action == "approve":
        if record.is_mock and not record.is_simulation:
            raise HTTPException(422, "Mock events cannot be published to the live feed.")
        try:
            event = OfficialEvent.model_validate((decision.corrected_event.model_dump() if decision.corrected_event else record.candidate) or record.raw)
        except ValidationError:
            raise HTTPException(422, "Supply a complete, current corrected_event before approval.") from None
        if not event.confirmed:
            raise HTTPException(422, "Confirm the advisory independently before approval.")
        record.candidate = event.model_dump(mode="json")
        # Human approval is distinct from an AI score. Corrected text has not
        # inherited the original text's analysis; use the neutral baseline.
        score = (record.analysis or {}).get("ai_trust_rating",50) if decision.corrected_event is None else 50
        incident = make_incident(event,record.id,score,simulation=record.is_simulation)
    record.status = "PUBLISHED" if incident else "DISCARDED"
    record.reviewed_by = admin.user.id
    record.review_reason = decision.reason
    try:
        saved = await run_in_threadpool(repository.decide,record,incident,decision.revision)
    except OfficialConflict as exc:
        raise HTTPException(409,str(exc)) from None
    response.headers["Cache-Control"] = "no-store"
    if incident:
        await feed_events.publish()
    return saved
