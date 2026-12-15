from __future__ import annotations

import logging
import smtplib
from email.message import EmailMessage

from app.core.config import get_settings

logger = logging.getLogger(__name__)
settings = get_settings()


def _build_message(subject: str, body: str, to: str) -> EmailMessage:
    msg = EmailMessage()
    msg["Subject"] = subject
    msg["From"] = settings.smtp_from
    msg["To"] = to
    msg.set_content(body)
    return msg


async def send_escalation_email(brand_name: str, reason: str, conversation_id: str) -> bool:
    to = settings.escalation_notify_email
    subject = f"[Escalation] {brand_name}"
    body = (
        f"An escalation was created for brand '{brand_name}'.\n\n"
        f"Reason: {reason}\n"
        f"Conversation ID: {conversation_id}\n"
        f"Open the Escalations section in {settings.frontend_url} to review.\n"
    )
    if not settings.smtp_host:
        logger.info("EMAIL (console): to=%s subject=%s\n%s", to, subject, body)
        return True

    try:
        msg = _build_message(subject, body, to)
        with smtplib.SMTP(settings.smtp_host, settings.smtp_port, timeout=30) as smtp:
            if settings.smtp_tls:
                smtp.starttls()
            if settings.smtp_user:
                smtp.login(settings.smtp_user, settings.smtp_password)
            smtp.send_message(msg)
        return True
    except Exception:  # noqa: BLE001
        logger.exception("Failed to send escalation email")
        return False
