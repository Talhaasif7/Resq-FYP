"""Permissions always come from server records, never editable signup metadata."""
from dataclasses import dataclass

from fastapi import Depends, HTTPException

from app.core.config import settings
from app.db.accounts import AccountRepository, get_account_repository
from app.models.accounts import AccountRecord, AccountView
from app.services.auth_provider import CurrentUser, get_current_user


@dataclass
class AccountAccess:
    user: CurrentUser
    view: AccountView
    record: AccountRecord | None


def get_account_access(user: CurrentUser = Depends(get_current_user),
                       repository: AccountRepository = Depends(get_account_repository)) -> AccountAccess:
    admin = user.app_metadata.get("role") == "admin" or user.id in settings.ACCOUNT_ADMIN_USER_IDS
    record = repository.get(user.id)
    view = AccountView(user_id=user.id, email=user.email or "", is_admin=admin)
    if record:
        application = record.application
        view = AccountView(user_id=user.id, email=user.email or "", full_name=application.full_name,
                           city=application.city, phone=application.phone, role=application.role,
                           status=record.status, revision=record.revision, decision_reason=record.decision_reason,
                           reviewed_at=record.reviewed_at, is_admin=admin,
                           verification_status=("verified" if record.status == "approved" else record.status)
                           if application.role == "volunteer" else "unsubmitted")
    if admin:
        view.status = "approved"
    # Existing KYC volunteers may review citizen applications only after their own
    # account approval. An admin must explicitly delegate any other reviewer.
    trusted_volunteer = (user.app_metadata.get("role") == "volunteer"
                         and user.app_metadata.get("verification_status") == "verified")
    view.can_review_accounts = admin or (view.status == "approved" and (
        bool(record and record.can_review_accounts) or trusted_volunteer
        or (view.role == "volunteer" and view.verification_status == "verified")))
    if trusted_volunteer and view.status == "approved":
        view.role = "volunteer"
        view.verification_status = "verified"
    return AccountAccess(user, view, record)


def get_approved_user(access: AccountAccess = Depends(get_account_access)) -> CurrentUser:
    if access.view.status != "approved":
        raise HTTPException(403, "Your ResQ account must be approved before you can contribute. Open Account approval.")
    return access.user


def get_account_reviewer(access: AccountAccess = Depends(get_account_access)) -> AccountAccess:
    if not access.view.can_review_accounts:
        raise HTTPException(403, "Account review requires an administrator or an approved, authorized reviewer.")
    return access


def get_verified_volunteer(access: AccountAccess = Depends(get_account_access)) -> CurrentUser:
    if access.view.status != "approved" or not (access.view.is_admin or (
            access.view.role == "volunteer" and access.view.verification_status == "verified")):
        raise HTTPException(403, "An approved, KYC-verified volunteer account is required.")
    return access.user


def get_admin(access: AccountAccess = Depends(get_account_access)) -> AccountAccess:
    if not access.view.is_admin:
        raise HTTPException(403, "This action requires a ResQ administrator.")
    return access
