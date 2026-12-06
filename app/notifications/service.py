from datetime import datetime
from email.message import EmailMessage
import smtplib

from sqlalchemy.orm import Session

from app.core.config import settings
from app.models.notification import Notification


def send_email_if_configured(
    recipient_email: str | None,
    subject: str,
    body: str,
) -> tuple[bool, str | None]:
    """Send an email via SMTP when SMTP settings are configured."""
    if not recipient_email:
        return False, "No recipient email provided"
    if not settings.SMTP_HOST or not (settings.SMTP_FROM_EMAIL or settings.SMTP_USER):
        return False, "SMTP is not configured; stored as in-app notification"

    msg = EmailMessage()
    msg["Subject"] = subject
    msg["From"] = settings.SMTP_FROM_EMAIL or settings.SMTP_USER
    msg["To"] = recipient_email
    msg.set_content(body)

    try:
        with smtplib.SMTP(settings.SMTP_HOST, settings.SMTP_PORT, timeout=10) as server:
            if settings.SMTP_USE_TLS:
                server.starttls()
            if settings.SMTP_USER and settings.SMTP_PASSWORD:
                server.login(settings.SMTP_USER, settings.SMTP_PASSWORD)
            server.send_message(msg)
        return True, None
    except Exception as exc:
        return False, str(exc)


def create_notification(
    db: Session,
    *,
    company_id: int | None,
    user_id: int | None = None,
    notification_type: str = "SYSTEM",
    channel: str = "IN_APP",
    title: str,
    message: str,
    related_entity_type: str | None = None,
    related_entity_id: int | None = None,
    is_reminder: bool = False,
    remind_at: datetime | None = None,
    created_by: int | None = None,
    recipient_email: str | None = None,
) -> Notification:
    """Create and stage an in-app notification (with optional SMTP delivery)."""
    email_sent = False
    email_error = None
    if channel in ("EMAIL", "BOTH"):
        email_sent, email_error = send_email_if_configured(
            recipient_email=recipient_email,
            subject=title,
            body=message,
        )

    notification = Notification(
        company_id=company_id,
        user_id=user_id,
        notification_type=notification_type,
        channel=channel,
        title=title,
        message=message,
        related_entity_type=related_entity_type,
        related_entity_id=related_entity_id,
        is_read=False,
        is_reminder=is_reminder,
        remind_at=remind_at,
        status="PENDING" if is_reminder and remind_at else "SENT",
        email_sent=email_sent,
        email_error=email_error,
        created_by=created_by,
    )
    db.add(notification)
    return notification
