"""SMTP email sending with mock fallback."""
from __future__ import annotations

import logging
import uuid
from dataclasses import dataclass
from email.message import EmailMessage

import aiosmtplib

from app.config import get_settings

logger = logging.getLogger(__name__)


@dataclass
class EmailResult:
    message_id: str
    status: str
    mock: bool


class EmailClient:
    def __init__(self) -> None:
        self.settings = get_settings()

    async def send(self, to_email: str, subject: str, body: str, html: str | None = None) -> EmailResult:
        if not self.settings.smtp_enabled:
            mid = f"MOCK-EMAIL-{uuid.uuid4().hex[:10]}"
            logger.info("[mock email] -> %s :: %s", to_email, subject)
            return EmailResult(message_id=mid, status="queued", mock=True)

        msg = EmailMessage()
        msg["From"] = f"{self.settings.smtp_from_name} <{self.settings.smtp_from_email}>"
        msg["To"] = to_email
        msg["Subject"] = subject
        msg.set_content(body)
        if html:
            msg.add_alternative(html, subtype="html")

        await aiosmtplib.send(
            msg,
            hostname=self.settings.smtp_host,
            port=self.settings.smtp_port,
            start_tls=self.settings.smtp_port == 587,
            username=self.settings.smtp_username,
            password=self.settings.smtp_password,
        )
        return EmailResult(message_id=msg["Message-ID"] or "sent", status="sent", mock=False)
