"""Sending email, with a row in outbound_emails for every attempt (debugging: "I never
got the code" → `make emails to=<address>`).

Backends: `console` (dev and tests: nothing leaves the machine; the message is logged)
and `smtp` (smtplib, run in a thread). A secret in the body (a sign-in code) is masked in
the stored copy, never kept in plain text.
"""

import asyncio
import smtplib
from email.message import EmailMessage

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.core.logging import get_logger
from app.db.models import OutboundEmail

log = get_logger(__name__)


def _send_smtp(settings: Settings, to: str, subject: str, body: str) -> None:
    message = EmailMessage()
    message["From"] = settings.email_from
    message["To"] = to
    message["Subject"] = subject
    message.set_content(body)
    assert settings.smtp_host  # noqa: S101 - checked by the caller
    with smtplib.SMTP(settings.smtp_host, settings.smtp_port, timeout=15) as smtp:
        smtp.starttls()
        if settings.smtp_username and settings.smtp_password:
            smtp.login(settings.smtp_username, settings.smtp_password.get_secret_value())
        smtp.send_message(message)


async def send(
    session: AsyncSession,
    settings: Settings,
    *,
    to: str,
    template: str,
    subject: str,
    body: str,
    user_id: object = None,
    secret: str | None = None,
) -> OutboundEmail:
    """Send (or log) one email and record it. Never raises: a failed send is recorded as
    "failed" with the error, and the caller decides what to tell the person. The caller
    commits."""
    stored = body.replace(secret, "•" * len(secret)) if secret else body
    row = OutboundEmail(
        user_id=user_id,
        to_email=to,
        template=template,
        subject=subject,
        body=stored,
        backend=settings.email_backend,
        status="logged",
    )
    if settings.email_backend == "smtp" and settings.smtp_host:
        try:
            await asyncio.to_thread(_send_smtp, settings, to, subject, body)
            row.status = "sent"
        except (OSError, smtplib.SMTPException) as error:
            row.status = "failed"
            row.error = f"{type(error).__name__}: {error}"[:500]
    session.add(row)
    await session.flush()
    log.info(
        "email_" + row.status,
        template=template,
        email_id=str(row.id),
        backend=settings.email_backend,
        error=row.error,
    )
    return row
