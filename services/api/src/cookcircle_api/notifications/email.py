"""Transactional email over SMTP (SES in production, Mailpit locally). Optional (D-035, D-091)."""

import asyncio
import smtplib
import ssl
from email.message import EmailMessage

import structlog

from cookcircle_api.settings import get_settings

log = structlog.get_logger()


def configured() -> bool:
    return get_settings().smtp_host is not None


def _send_sync(to: str, subject: str, text_body: str) -> None:
    s = get_settings()
    assert s.smtp_host is not None
    message = EmailMessage()
    message["From"] = s.email_from
    message["To"] = to
    message["Subject"] = subject
    message.set_content(text_body)
    with smtplib.SMTP(s.smtp_host, s.smtp_port, timeout=15) as smtp:
        if s.smtp_port in (587, 2587):
            smtp.starttls(context=ssl.create_default_context())
        if s.smtp_username and s.smtp_password:
            smtp.login(s.smtp_username, s.smtp_password.get_secret_value())
        smtp.send_message(message)


async def send(to: str, subject: str, text_body: str) -> bool:
    """Returns False (and logs, without the address) when email isn't configured."""
    if not configured():
        log.info("email.skipped_not_configured", subject=subject)
        return False
    await asyncio.to_thread(_send_sync, to, subject, text_body)
    return True
