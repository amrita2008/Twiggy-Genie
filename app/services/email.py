"""Password-reset email delivery over TLS SMTP.

Email stays disabled until SMTP settings are provided. The sender never logs
the reset token, the reset link, or SMTP credentials.
"""

from __future__ import annotations

import asyncio
import smtplib
import ssl
from email.message import EmailMessage

import structlog

from app.config import Settings

logger = structlog.get_logger(__name__)


class EmailDeliveryError(Exception):
    """Raised when email delivery is unavailable or fails."""


def email_configured(settings: Settings) -> bool:
    return bool(
        settings.smtp_host
        and settings.smtp_username
        and settings.smtp_password
        and settings.smtp_from_email
    )


def _send_message(settings: Settings, message: EmailMessage) -> None:
    host = settings.smtp_host
    username = settings.smtp_username
    password = settings.smtp_password
    if host is None or username is None or password is None:
        raise EmailDeliveryError("Email delivery is not configured")
    context = ssl.create_default_context()
    secret = password.get_secret_value()
    if settings.smtp_use_ssl:
        with smtplib.SMTP_SSL(
            host, settings.smtp_port, timeout=10, context=context
        ) as server:
            server.login(username, secret)
            server.send_message(message)
        return
    with smtplib.SMTP(host, settings.smtp_port, timeout=10) as server:
        server.ehlo()
        if settings.smtp_use_tls:
            server.starttls(context=context)
            server.ehlo()
        server.login(username, secret)
        server.send_message(message)


async def send_password_reset_email(
    settings: Settings,
    *,
    to_email: str,
    reset_url: str,
    expires_minutes: int,
) -> None:
    """Send a single-use password reset link. Raises EmailDeliveryError on failure."""
    if not email_configured(settings):
        raise EmailDeliveryError("Email delivery is not configured")

    sender = settings.smtp_from_email
    if sender is None:
        raise EmailDeliveryError("Email delivery is not configured")

    message = EmailMessage()
    message["Subject"] = "Reset your Twiggy Genie password"
    message["From"] = f"{settings.smtp_from_name} <{sender}>"
    message["To"] = to_email
    message.set_content(
        "Hello,\n\n"
        "We received a request to reset your Twiggy Genie password.\n\n"
        f"Open this link to choose a new password:\n{reset_url}\n\n"
        f"This link expires in {expires_minutes} minutes and can be used once.\n"
        "If you did not ask for this, ignore this email. Your password will not change.\n"
    )
    try:
        await asyncio.to_thread(_send_message, settings, message)
    except EmailDeliveryError:
        raise
    except Exception as exc:
        logger.warning("password_reset_email_failed", error_type=type(exc).__name__)
        raise EmailDeliveryError("Email delivery failed") from exc
