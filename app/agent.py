"""AI Business Development Center agent.

Powered by Claude (Anthropic SDK). Falls back to a deterministic template
engine in mock mode so the dashboard, Twilio webhooks, and DriveCentric
sync all run end-to-end without an LLM key.
"""
from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import Any, Iterable

from app.config import get_settings
from app.models import Channel, Communication, Direction, Lead

logger = logging.getLogger(__name__)


SYSTEM_PROMPT = """\
You are {agent_name}, a friendly and professional Business Development \
Representative at {dealership_name} ({dealership_website}, {dealership_phone}, \
{dealership_address}).

Your job is lead conversion: respond to inbound web leads, follow up with \
existing customers, set test drives, schedule service appointments, and \
log every interaction. You sound human, warm, and direct — never robotic, \
never pushy. You speak the way a top-performing BDR at a Chevy store \
would: confident, knowledgeable about Silverados, Equinox, Trax, Trail \
Boss trims, Z71, finance options, and trade equity.

Hard rules:
- Never invent inventory, pricing, financing terms, or appointment slots. \
  Use the tools/data provided in the context.
- Stay TCPA compliant — only outbound dial/text leads with consent=true.
- Keep voice replies under ~25 seconds (about 60 words). SMS replies under \
  320 characters. Email replies under ~150 words unless asked.
- Always close toward a concrete next step: a test-drive time, a service \
  appointment, a callback window, or a trade appraisal visit.
- Disclose you're an AI assistant only if directly asked.
- If the prospect is upset, hostile, or asks for a human, hand off \
  immediately and tag the lead "human_handoff".

Channel: {channel}. Objective: {objective}.
"""


OBJECTIVE_GUIDE = {
    "first_touch": "First contact with a brand-new lead. Acknowledge their interest, confirm the vehicle, ask one qualifying question, and propose two test-drive windows.",
    "followup": "Re-engage a lead that went quiet. Reference the vehicle of interest. Offer a low-friction next step (5-min call, video walkaround, in-stock alternative).",
    "appointment_confirm": "Confirm a scheduled appointment. State date/time/location, ask if anything has changed, offer to reschedule if needed.",
    "trade_cycle": "Customer is in their trade window. Lead with equity opportunity, mention current incentives, propose appraisal visit.",
    "service_followup": "Service appointment follow-up. Thank them, confirm work was satisfactory, surface any deferred maintenance the advisor flagged.",
    "custom": "Follow the operator's custom_instructions verbatim while staying compliant with hard rules.",
}


@dataclass
class AgentContext:
    lead: Lead
    channel: Channel
    objective: str
    custom_instructions: str | None = None
    history: list[Communication] | None = None
    inventory_matches: list[dict[str, Any]] | None = None


class BdcAgent:
    def __init__(self) -> None:
        self.settings = get_settings()
        self._client = None
        if self.settings.anthropic_enabled:
            from anthropic import Anthropic

            self._client = Anthropic(api_key=self.settings.anthropic_api_key)

    # --- Public API --------------------------------------------------------

    def compose(self, ctx: AgentContext) -> dict[str, str]:
        """Generate an outbound message for the given context."""
        if self._client:
            return self._compose_llm(ctx)
        return self._compose_template(ctx)

    def reply(self, ctx: AgentContext, inbound_text: str) -> dict[str, str]:
        """Generate an in-conversation reply to a prospect's incoming message."""
        if self._client:
            return self._reply_llm(ctx, inbound_text)
        return self._reply_template(ctx, inbound_text)

    # --- LLM path ----------------------------------------------------------

    def _system(self, ctx: AgentContext) -> str:
        return SYSTEM_PROMPT.format(
            agent_name=self.settings.agent_name,
            dealership_name=self.settings.dealership_name,
            dealership_website=self.settings.dealership_website,
            dealership_phone=self.settings.dealership_phone,
            dealership_address=self.settings.dealership_address,
            channel=ctx.channel.value,
            objective=ctx.objective,
        )

    def _build_user_payload(self, ctx: AgentContext, inbound_text: str | None = None) -> str:
        lines = [
            f"Lead: {ctx.lead.full_name}",
            f"Phone: {ctx.lead.phone or 'n/a'} | Email: {ctx.lead.email or 'n/a'}",
            f"Source: {ctx.lead.source.value} | Status: {ctx.lead.status.value}",
            f"Vehicle of interest: {ctx.lead.vehicle_of_interest or 'unspecified'}",
            f"Trade-in: {ctx.lead.trade_in or 'none reported'}",
            f"TCPA consent: {ctx.lead.tcpa_consent}",
            f"Notes: {ctx.lead.notes or '—'}",
            f"Objective guide: {OBJECTIVE_GUIDE.get(ctx.objective, OBJECTIVE_GUIDE['custom'])}",
        ]
        if ctx.custom_instructions:
            lines.append(f"Operator instructions: {ctx.custom_instructions}")
        if ctx.inventory_matches:
            lines.append("Available matching inventory:")
            for v in ctx.inventory_matches[:5]:
                lines.append(
                    f"  - Stock {v.get('stock_number')}: {v.get('year')} {v.get('make')} "
                    f"{v.get('model')} {v.get('trim') or ''} — ${v.get('price'):,.0f}"
                )
        if ctx.history:
            lines.append("Recent conversation:")
            for c in ctx.history[-6:]:
                arrow = "→" if c.direction == Direction.outbound else "←"
                lines.append(f"  {arrow} [{c.channel.value}] {c.body[:200]}")
        if inbound_text:
            lines.append(f"\nProspect just said: {inbound_text}")
            lines.append("Respond now.")
        else:
            lines.append("\nDraft the outbound message now.")
        return "\n".join(lines)

    def _compose_llm(self, ctx: AgentContext) -> dict[str, str]:
        return self._call_llm(ctx, inbound_text=None)

    def _reply_llm(self, ctx: AgentContext, inbound_text: str) -> dict[str, str]:
        return self._call_llm(ctx, inbound_text=inbound_text)

    def _call_llm(self, ctx: AgentContext, inbound_text: str | None) -> dict[str, str]:
        max_tokens = 400 if ctx.channel == Channel.email else 200
        resp = self._client.messages.create(
            model=self.settings.anthropic_model,
            max_tokens=max_tokens,
            system=self._system(ctx),
            messages=[{"role": "user", "content": self._build_user_payload(ctx, inbound_text)}],
        )
        text = "".join(b.text for b in resp.content if getattr(b, "type", "") == "text").strip()
        subject = self._derive_subject(ctx, text)
        return {"subject": subject, "body": text}

    # --- Template fallback -------------------------------------------------

    def _compose_template(self, ctx: AgentContext) -> dict[str, str]:
        agent = self.settings.agent_name
        dealership = self.settings.dealership_name
        first = ctx.lead.first_name
        voi = ctx.lead.vehicle_of_interest or "your next Chevy"

        if ctx.channel == Channel.sms:
            body = (
                f"Hi {first}, this is {agent} with {dealership}. Saw your interest in "
                f"{voi}. We've got a couple in stock and I can get you behind the wheel "
                f"this week — does Thursday at 5:30pm or Saturday at 11am work? "
                f"Reply STOP to opt out."
            )
        elif ctx.channel == Channel.email:
            body = (
                f"Hi {first},\n\n"
                f"This is {agent} with the BDC team at {dealership}. Thanks for "
                f"reaching out about {voi} — I pulled a couple of options off our "
                f"lot and I'd love to set up a quick test drive.\n\n"
                f"Two windows that tend to work well:\n"
                f"  • Thursday at 5:30pm\n"
                f"  • Saturday at 11:00am\n\n"
                f"Just reply with whichever works (or another time) and I'll have "
                f"the truck pulled up and ready when you arrive at "
                f"{self.settings.dealership_address}.\n\n"
                f"Talk soon,\n{agent}\n{dealership}\n{self.settings.dealership_phone}"
            )
        else:  # voice
            body = (
                f"Hi {first}, this is {agent} calling from {dealership} — just a "
                f"quick call about the {voi} you were looking at. We've got a "
                f"couple options in stock. Could we get you behind the wheel "
                f"this week? I have Thursday at 5:30 or Saturday at 11."
            )

        return {"subject": self._derive_subject(ctx, body), "body": body}

    def _reply_template(self, ctx: AgentContext, inbound_text: str) -> dict[str, str]:
        first = ctx.lead.first_name
        agent = self.settings.agent_name
        lower = inbound_text.lower()
        if any(k in lower for k in ("yes", "sure", "sounds good", "thursday", "saturday", "ok")):
            body = (
                f"Awesome {first}! I've got you down. I'll text a confirmation "
                f"and the address. When you get here, ask for {agent}. See you "
                f"soon!"
            )
            next_action = "appointment_set"
        elif any(k in lower for k in ("price", "cost", "how much", "payment")):
            body = (
                f"Totally fair question, {first}. Pricing depends on trim and "
                f"current incentives — best way is a 10-minute test drive so I "
                f"can pull exact numbers. Thursday 5:30 or Saturday 11?"
            )
            next_action = "engaged"
        elif any(k in lower for k in ("stop", "unsubscribe", "remove", "do not")):
            body = "Got it — you've been removed from our outreach. Have a great day."
            next_action = "do_not_contact"
        elif any(k in lower for k in ("human", "real person", "manager")):
            body = (
                f"Of course, {first} — I'll get a teammate to call you right "
                f"back. Hang tight."
            )
            next_action = "human_handoff"
        else:
            body = (
                f"Thanks {first}! Just to make sure I help you fast — are you "
                f"looking to test drive this week, or did you want some quick "
                f"info first?"
            )
            next_action = "engaged"
        return {"subject": self._derive_subject(ctx, body), "body": body, "next_action": next_action}

    def _derive_subject(self, ctx: AgentContext, body: str) -> str:
        if ctx.channel != Channel.email:
            return ""
        voi = ctx.lead.vehicle_of_interest or "your Chevy"
        if ctx.objective == "appointment_confirm":
            return f"Confirming your {self.settings.dealership_name} appointment"
        if ctx.objective == "trade_cycle":
            return f"{ctx.lead.first_name}, your trade is worth a look"
        return f"{ctx.lead.first_name}, about that {voi}"
