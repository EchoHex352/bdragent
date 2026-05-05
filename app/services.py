"""Orchestration: agent + channels + database + CRM/DMS sync."""
from __future__ import annotations

import logging
from datetime import datetime, time
from typing import Any
from zoneinfo import ZoneInfo

from sqlalchemy.orm import Session

from app.agent import AgentContext, BdcAgent
from app.config import get_settings
from app.integrations.crm import DriveCentricClient
from app.integrations.dms import DmsClient
from app.integrations.email_client import EmailClient
from app.integrations.sms import SmsClient
from app.integrations.voice import VoiceClient, WhisperClient, synthesize_speech_twiml
from app.models import (
    Channel,
    Communication,
    Direction,
    Lead,
    LeadStatus,
)

logger = logging.getLogger(__name__)


class ComplianceError(Exception):
    pass


class BdcService:
    def __init__(self) -> None:
        self.settings = get_settings()
        self.agent = BdcAgent()
        self.voice = VoiceClient()
        self.whisper = WhisperClient()
        self.sms = SmsClient()
        self.email = EmailClient()
        self.crm = DriveCentricClient()
        self.dms = DmsClient()

    # ------------------------------------------------------------------
    # Compliance
    # ------------------------------------------------------------------

    def _check_outbound_allowed(self, lead: Lead, channel: Channel) -> None:
        if lead.do_not_contact or lead.status == LeadStatus.do_not_contact:
            raise ComplianceError("Lead is marked do-not-contact.")
        if channel in (Channel.voice, Channel.sms):
            if self.settings.tcpa_require_consent and not lead.tcpa_consent:
                raise ComplianceError(
                    "TCPA consent missing; cannot place outbound call/SMS."
                )
        # Quiet hours (lead's local time approximated via dealership timezone)
        tz = ZoneInfo(self.settings.timezone)
        now = datetime.now(tz).time()
        start = time(self.settings.quiet_hours_start, 0)
        end = time(self.settings.quiet_hours_end, 0)
        in_quiet = (now >= start) or (now < end) if start > end else (start <= now < end)
        if channel in (Channel.voice, Channel.sms) and in_quiet:
            raise ComplianceError("Quiet hours — outbound voice/SMS suppressed.")

    # ------------------------------------------------------------------
    # Outbound
    # ------------------------------------------------------------------

    async def send(
        self,
        db: Session,
        lead: Lead,
        channel: Channel,
        objective: str,
        custom_instructions: str | None = None,
        subject_override: str | None = None,
        body_override: str | None = None,
    ) -> Communication:
        self._check_outbound_allowed(lead, channel)

        ctx = AgentContext(
            lead=lead,
            channel=channel,
            objective=objective,
            custom_instructions=custom_instructions,
            history=list(lead.communications)[-10:],
        )

        if body_override:
            drafted = {"subject": subject_override or "", "body": body_override}
        else:
            drafted = self.agent.compose(ctx)

        provider_id = None
        provider_status = "queued"
        meta: dict[str, Any] = {}

        if channel == Channel.sms:
            if not lead.phone:
                raise ValueError("Lead has no phone number.")
            r = self.sms.send(lead.phone, drafted["body"])
            provider_id, provider_status = r.sid, r.status
            meta["mock"] = r.mock
        elif channel == Channel.email:
            if not lead.email:
                raise ValueError("Lead has no email.")
            subject = subject_override or drafted.get("subject") or "Hello from Iron Trail Chevrolet"
            r = await self.email.send(lead.email, subject, drafted["body"])
            provider_id, provider_status = r.message_id, r.status
            meta["mock"] = r.mock
        elif channel == Channel.voice:
            if not lead.phone:
                raise ValueError("Lead has no phone number.")
            r = self.voice.place_call(lead.phone)
            provider_id, provider_status = r.sid, r.status
            meta["mock"] = r.mock
            meta["opening_line"] = drafted["body"]
        else:
            raise ValueError(f"Unsupported channel: {channel}")

        comm = Communication(
            lead_id=lead.id,
            channel=channel,
            direction=Direction.outbound,
            subject=subject_override or drafted.get("subject"),
            body=drafted["body"],
            ai_generated=body_override is None,
            provider_message_id=provider_id,
            provider_status=provider_status,
            meta=meta,
        )
        db.add(comm)

        lead.last_contacted_at = datetime.utcnow()
        if lead.status == LeadStatus.new:
            lead.status = LeadStatus.contacted
        db.commit()
        db.refresh(comm)

        # Mirror into CRM (best-effort, non-blocking failure)
        try:
            await self.crm.log_activity(
                lead.crm_id or f"local-{lead.id}",
                {
                    "type": channel.value,
                    "direction": "outbound",
                    "subject": comm.subject,
                    "body": comm.body,
                    "occurred_at": comm.created_at.isoformat(),
                    "agent": self.settings.agent_name,
                },
            )
        except Exception as exc:
            logger.warning("CRM activity log failed: %s", exc)

        return comm

    # ------------------------------------------------------------------
    # Inbound
    # ------------------------------------------------------------------

    async def handle_inbound_message(
        self,
        db: Session,
        lead: Lead,
        channel: Channel,
        text: str,
        audio_url: str | None = None,
    ) -> tuple[Communication, Communication]:
        """Log inbound message, generate AI reply, send it.

        Returns (inbound_comm, outbound_comm).
        """
        inbound = Communication(
            lead_id=lead.id,
            channel=channel,
            direction=Direction.inbound,
            body=text,
            transcript=text if channel == Channel.voice else None,
            audio_url=audio_url,
            ai_generated=False,
        )
        db.add(inbound)
        db.commit()
        db.refresh(inbound)

        ctx = AgentContext(
            lead=lead,
            channel=channel,
            objective="custom",
            history=list(lead.communications)[-10:],
        )
        reply = self.agent.reply(ctx, text)

        next_action = reply.get("next_action")
        if next_action == "do_not_contact":
            lead.do_not_contact = True
            lead.status = LeadStatus.do_not_contact
            db.commit()
            return inbound, inbound  # don't reply if asked to stop
        if next_action == "human_handoff":
            lead.notes = (lead.notes or "") + "\n[HUMAN HANDOFF requested]"
            db.commit()

        outbound = await self.send(
            db,
            lead,
            channel,
            objective="custom",
            body_override=reply["body"],
            subject_override=reply.get("subject"),
        )

        if next_action == "appointment_set" and lead.status not in (
            LeadStatus.appointment_confirmed,
            LeadStatus.sold,
        ):
            lead.status = LeadStatus.appointment_set
            db.commit()

        return inbound, outbound

    # ------------------------------------------------------------------
    # Voice flow helpers (Twilio webhooks)
    # ------------------------------------------------------------------

    def opening_twiml_for(self, lead: Lead, objective: str = "first_touch") -> str:
        ctx = AgentContext(lead=lead, channel=Channel.voice, objective=objective)
        msg = self.agent.compose(ctx)["body"]
        return synthesize_speech_twiml(msg)

    def followup_twiml(self, message: str) -> str:
        return synthesize_speech_twiml(message)

    async def transcribe_recording(self, audio_url: str) -> str:
        return await self.whisper.transcribe_url(audio_url)
