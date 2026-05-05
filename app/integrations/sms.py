"""SMS sending via Twilio Programmable Messaging."""
from __future__ import annotations

import logging
import uuid
from dataclasses import dataclass

from app.config import get_settings

logger = logging.getLogger(__name__)


@dataclass
class SmsResult:
    sid: str
    status: str
    mock: bool


class SmsClient:
    def __init__(self) -> None:
        self.settings = get_settings()
        self._twilio = None
        if self.settings.twilio_enabled:
            from twilio.rest import Client

            self._twilio = Client(
                self.settings.twilio_account_sid,
                self.settings.twilio_auth_token,
            )

    def send(self, to_number: str, body: str) -> SmsResult:
        if not self._twilio:
            sid = f"MOCK-SMS-{uuid.uuid4().hex[:10]}"
            logger.info("[mock sms] -> %s :: %s", to_number, body)
            return SmsResult(sid=sid, status="queued", mock=True)

        msg = self._twilio.messages.create(
            to=to_number,
            from_=self.settings.twilio_from_number,
            body=body,
        )
        return SmsResult(sid=msg.sid, status=msg.status, mock=False)
