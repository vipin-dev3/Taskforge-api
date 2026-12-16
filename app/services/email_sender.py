"""SMTP email delivery utility compatible with MailHog and production SMTP relays."""

import smtplib
from email.message import EmailMessage

from app.core.config import Settings
from app.core.logging import get_logger

logger = get_logger(__name__)


def send_smtp_email(
    settings: Settings,
    *,
    to_email: str,
    subject: str,
    body_text: str,
    body_html: str | None = None,
) -> None:
    """Deliver an email synchronously via configured SMTP host."""
    msg = EmailMessage()
    msg["From"] = settings.EMAIL_FROM
    msg["To"] = to_email
    msg["Subject"] = subject
    msg.set_content(body_text)
    if body_html:
        msg.add_alternative(body_html, subtype="html")

    with smtplib.SMTP(settings.SMTP_HOST, settings.SMTP_PORT, timeout=10) as client:
        if settings.SMTP_USE_TLS:
            client.starttls()
        if settings.SMTP_USER:
            client.login(settings.SMTP_USER, settings.SMTP_PASSWORD)
        client.send_message(msg)

    logger.info("smtp_email_sent", to_email=to_email, subject=subject)
