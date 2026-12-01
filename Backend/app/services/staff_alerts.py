"""Push reminders to the people who must act: reviewers and administrators.

FR-04/FR-06: verified volunteers learn that reports await review; when no
volunteer exists the alert escalates to administrators. FR-13: administrators
learn about new volunteer KYC applications. Alerts are coalesced so a burst of
submissions produces one push per cooldown, and never names the submitter.
"""
import logging
import time
from datetime import datetime, timezone

from app.core.config import settings
from app.db.accounts import AccountRepository
from app.db.notifications import NotificationRepository

logger = logging.getLogger(__name__)
REVIEW_COOLDOWN_SECONDS = 300
APPLICATION_COOLDOWN_SECONDS = 600
_last_sent: dict[str, float] = {}


def _due(key: str, cooldown: int) -> bool:
    now = time.monotonic()
    if now - _last_sent.get(key, -cooldown - 1) < cooldown:
        return False
    _last_sent[key] = now
    return True


def _message(key: str, url: str, en: tuple[str, str], ur: tuple[str, str]) -> dict:
    return {"event_id": f"{key}-{int(time.time())}", "published_at": datetime.now(timezone.utc).isoformat(),
            "severity": "moderate", "url": url,
            "en": {"title": en[0], "body": en[1]}, "ur": {"title": ur[0], "body": ur[1]}}


async def _send(notifications: NotificationRepository, message: dict, user_ids: list[str]) -> None:
    from app.services.push import web_push
    try:
        await web_push.notify(notifications, message, user_ids)
    except Exception:
        logger.warning("Staff push delivery failed")


def review_recipients(accounts: AccountRepository, reporter_id: str) -> tuple[list[str], bool]:
    """Verified volunteers other than the reporter; administrators if there are none."""
    volunteers = sorted(set(accounts.verified_volunteer_ids()) - {reporter_id})
    if volunteers:
        return volunteers, False
    return sorted(set(settings.ACCOUNT_ADMIN_USER_IDS) - {reporter_id}), True


async def report_awaiting_review(accounts: AccountRepository, notifications: NotificationRepository,
                                 reporter_id: str, suspicious: bool) -> None:
    recipients, escalated = review_recipients(accounts, reporter_id)
    if not recipients or not _due("review", REVIEW_COOLDOWN_SECONDS):
        return
    if escalated:
        logger.info("No verified volunteers available; review alert escalated to administrators")
    message = _message("review", "/verification",
                       ("Suspicious report needs review" if suspicious else "New report awaiting review",
                        "Open the ResQ verification queue."),
                       ("مشکوک رپورٹ کا جائزہ درکار ہے" if suspicious else "نئی رپورٹ جائزے کی منتظر ہے",
                        "ریسکیو تصدیقی فہرست کھولیں۔"))
    await _send(notifications, message, recipients)


async def application_submitted(accounts: AccountRepository, notifications: NotificationRepository,
                                applicant_id: str, volunteer: bool) -> None:
    # Volunteer KYC is administrator-only; citizen applications may also be
    # reviewed by verified volunteers.
    recipients = set(settings.ACCOUNT_ADMIN_USER_IDS)
    if not volunteer:
        recipients |= set(accounts.verified_volunteer_ids())
    recipients.discard(applicant_id)
    if not recipients or not _due("kyc" if volunteer else "application", APPLICATION_COOLDOWN_SECONDS):
        return
    message = _message("application", "/account-review",
                       ("New volunteer KYC application" if volunteer else "New account awaiting approval",
                        "Open ResQ account review."),
                       ("رضاکار کی نئی کے وائی سی درخواست" if volunteer else "نیا اکاؤنٹ منظوری کا منتظر ہے",
                        "ریسکیو اکاؤنٹ جائزہ کھولیں۔"))
    await _send(notifications, message, sorted(recipients))


async def shelter_submitted(accounts: AccountRepository, notifications: NotificationRepository,
                            submitter_id: str) -> None:
    """A newly registered shelter waits for a verified volunteer or administrator."""
    recipients = (set(accounts.verified_volunteer_ids()) | set(settings.ACCOUNT_ADMIN_USER_IDS)) - {submitter_id}
    if not recipients or not _due("shelter", APPLICATION_COOLDOWN_SECONDS):
        return
    message = _message("shelter", "/verification",
                       ("New shelter awaiting verification", "Open the ResQ verification page."),
                       ("نئی پناہ گاہ تصدیق کی منتظر", "ریسکیو تصدیقی صفحہ کھولیں۔"))
    await _send(notifications, message, sorted(recipients))
