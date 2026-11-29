"""Private onboarding, account review and administrator-only volunteer KYC."""
from uuid import UUID

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Response

from app.db.accounts import AccountConflict, AccountRepository, get_account_repository
from app.db.notifications import NotificationRepository, get_notification_repository
from app.models.accounts import AccountApplication, AccountDecision, AccountView, IdentityDocument
from app.services.accounts import AccountAccess, get_account_access, get_account_reviewer

router = APIRouter(prefix="/accounts", tags=["account approval"])


@router.get("/me", response_model=AccountView)
def status(response: Response, access: AccountAccess = Depends(get_account_access)):
    response.headers["Cache-Control"] = "no-store"
    return access.view


@router.post("/application", response_model=AccountView, status_code=201)
def apply(data: AccountApplication, response: Response, background: BackgroundTasks,
          access: AccountAccess = Depends(get_account_access),
          repository: AccountRepository = Depends(get_account_repository),
          notifications: NotificationRepository = Depends(get_notification_repository)):
    if not access.user.email or not access.user.email_confirmed_at:
        raise HTTPException(403, "Verify your email before submitting an account application.")
    if access.view.is_admin:
        raise HTTPException(409, "Administrator access is managed by the platform operator.")
    try:
        repository.submit(access.user.id, access.user.email, data)
    except AccountConflict as exc:
        raise HTTPException(409, str(exc)) from None
    from app.services.staff_alerts import application_submitted
    background.add_task(application_submitted, repository, notifications, access.user.id, data.role == "volunteer")
    response.headers["Cache-Control"] = "no-store"
    return get_account_access(access.user, repository).view


@router.get("/review")
def queue(response: Response, access: AccountAccess = Depends(get_account_reviewer),
          repository: AccountRepository = Depends(get_account_repository)):
    response.headers["Cache-Control"] = "no-store"
    result = []
    for record in repository.pending(admin=access.view.is_admin):
        if record.user_id == access.user.id:
            continue
        # Documents are fetched separately by administrators; never load them in
        # browser caches or expose CNIC data to community account reviewers.
        item = record.model_dump()
        if not access.view.is_admin:
            for field in ("cnic", "coverage_area", "reason"):
                item["application"].pop(field, None)
        result.append(item)
    return result


@router.get("/{user_id}/document", response_model=IdentityDocument)
def document(user_id: UUID, response: Response, access: AccountAccess = Depends(get_account_reviewer),
             repository: AccountRepository = Depends(get_account_repository)):
    if not access.view.is_admin:
        raise HTTPException(403, "Only administrators may access identity documents.")
    document = repository.document(str(user_id))
    if not document:
        raise HTTPException(404, "Identity document not found.")
    response.headers["Cache-Control"] = "no-store"
    return document


@router.post("/{user_id}/decision", response_model=AccountView)
def decide(user_id: UUID, data: AccountDecision, response: Response, background: BackgroundTasks,
           access: AccountAccess = Depends(get_account_reviewer),
           repository: AccountRepository = Depends(get_account_repository),
           notifications: NotificationRepository = Depends(get_notification_repository)):
    if not access.view.is_admin and data.grant_reviewer:
        raise HTTPException(403, "Only administrators can delegate reviewer access.")
    record = repository.get(str(user_id))
    if record and record.application.role == "volunteer" and not access.view.is_admin:
        raise HTTPException(403, "Volunteer KYC requires administrator review.")
    try:
        repository.decide(str(user_id), access.user.id, data, admin=access.view.is_admin)
    except AccountConflict as exc:
        raise HTTPException(409, str(exc)) from None
    # Response does not expose the applicant's document or identity number.
    record = repository.get(str(user_id))
    from app.services.account_notices import notify_decision
    background.add_task(notify_decision, notifications, str(user_id), record.email, record.status == "approved",
                        record.application.role == "volunteer", record.decision_reason)
    response.headers["Cache-Control"] = "no-store"
    return AccountView(user_id=str(user_id), email=record.email, full_name=record.application.full_name,
                       city=record.application.city, phone=record.application.phone, role=record.application.role,
                       status=record.status, revision=record.revision, decision_reason=record.decision_reason,
                       reviewed_at=record.reviewed_at, can_review_accounts=record.can_review_accounts or (
                           record.status == "approved" and record.application.role == "volunteer"),
                       verification_status=("verified" if record.status == "approved" else record.status)
                       if record.application.role == "volunteer" else "unsubmitted")
