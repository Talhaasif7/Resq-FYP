"""Tell an applicant the outcome of their account / volunteer KYC review (FR-13).

Sent by email (the configured SMTP account) and by Web Push to any devices the
applicant registered. Both are best effort: the decision is already recorded,
and the applicant also sees it on the account approval page.
"""
import asyncio
import logging
import smtplib
import ssl
from datetime import datetime, timezone
from email.message import EmailMessage

from app.core.config import settings
from app.db.notifications import NotificationRepository

logger = logging.getLogger(__name__)


def decision_text(approved: bool, volunteer: bool, reason: str | None) -> dict[str, str]:
    kind_en, kind_ur = ("volunteer verification", "رضاکار تصدیق") if volunteer else ("ResQ account", "ریسکیو اکاؤنٹ")
    if approved:
        en = (f"Your {kind_en} has been approved. You can now report incidents"
              + (", review reports and respond to SOS signals." if volunteer else " and record SOS locations."))
        ur = f"آپ کی {kind_ur} منظور ہو گئی ہے۔ اب آپ ResQ کی تمام سہولیات استعمال کر سکتے ہیں۔"
    else:
        en = f"Your {kind_en} was not approved."
        ur = f"آپ کی {kind_ur} منظور نہیں ہوئی۔"
        if reason:
            en += f" Reason: {reason}"
            ur += f" وجہ: {reason}"
        en += " You can update and resubmit your application."
        ur += " آپ درخواست درست کر کے دوبارہ جمع کرا سکتے ہیں۔"
    return {"en": en, "ur": ur}


def send_email(to: str, approved: bool, volunteer: bool, reason: str | None) -> bool:
    if not (settings.SMTP_HOST and settings.SMTP_MAIL and settings.SMTP_PASSWORD and to):
        return False
    text = decision_text(approved, volunteer, reason)
    message = EmailMessage()
    message["Subject"] = "ResQ: your application was " + ("approved" if approved else "reviewed")
    message["From"] = settings.SMTP_MAIL
    message["To"] = to
    link = f"{settings.FRONTEND_URL.rstrip('/')}/account-approval"
    message.set_content(f"{text['en']}\n\n{text['ur']}\n\n{link}\n\nResQ")
    try:
        with smtplib.SMTP(settings.SMTP_HOST, settings.SMTP_PORT, timeout=15) as smtp:
            smtp.starttls(context=ssl.create_default_context())
            smtp.login(settings.SMTP_MAIL, settings.SMTP_PASSWORD)
            smtp.send_message(message)
        return True
    except (OSError, smtplib.SMTPException):
        # Never log the address or server reply; they can contain personal data.
        logger.warning("Decision email could not be sent")
        return False


async def notify_decision(notifications: NotificationRepository, user_id: str, email: str, approved: bool,
                          volunteer: bool, reason: str | None) -> None:
    await asyncio.to_thread(send_email, email, approved, volunteer, reason)
    from app.services.push import web_push
    text = decision_text(approved, volunteer, reason)
    title = ("Application approved", "درخواست منظور") if approved else ("Application reviewed", "درخواست کا جائزہ")
    message = {"event_id": f"account-{user_id}-{int(datetime.now(timezone.utc).timestamp())}",
               "published_at": datetime.now(timezone.utc).isoformat(), "severity": "moderate",
               "url": "/account-approval", "en": {"title": title[0], "body": text["en"]},
               "ur": {"title": title[1], "body": text["ur"]}}
    try:
        await web_push.notify(notifications, message, [user_id])
    except Exception:
        logger.warning("Decision push could not be sent")
