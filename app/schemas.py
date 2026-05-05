from datetime import datetime
from typing import Any, Optional

from pydantic import BaseModel, EmailStr, Field

from app.models import Channel, Direction, Intent, LeadSource, LeadStatus


class LeadCreate(BaseModel):
    first_name: str
    last_name: str = ""
    email: Optional[EmailStr] = None
    phone: Optional[str] = None
    source: LeadSource = LeadSource.website
    intent: Intent = Intent.sales
    vehicle_of_interest: Optional[str] = None
    trade_in: Optional[str] = None
    notes: str = ""
    tcpa_consent: bool = False


class LeadUpdate(BaseModel):
    first_name: Optional[str] = None
    last_name: Optional[str] = None
    email: Optional[EmailStr] = None
    phone: Optional[str] = None
    status: Optional[LeadStatus] = None
    intent: Optional[Intent] = None
    vehicle_of_interest: Optional[str] = None
    trade_in: Optional[str] = None
    notes: Optional[str] = None
    tcpa_consent: Optional[bool] = None
    do_not_contact: Optional[bool] = None
    next_followup_at: Optional[datetime] = None


class LeadOut(BaseModel):
    id: int
    crm_id: Optional[str]
    first_name: str
    last_name: str
    email: Optional[str]
    phone: Optional[str]
    source: LeadSource
    status: LeadStatus
    intent: Intent
    vehicle_of_interest: Optional[str]
    trade_in: Optional[str]
    notes: str
    tcpa_consent: bool
    do_not_contact: bool
    last_contacted_at: Optional[datetime]
    next_followup_at: Optional[datetime]
    created_at: datetime

    class Config:
        from_attributes = True


class CommunicationOut(BaseModel):
    id: int
    lead_id: int
    channel: Channel
    direction: Direction
    subject: Optional[str]
    body: str
    transcript: Optional[str]
    audio_url: Optional[str]
    duration_seconds: Optional[float]
    sentiment: Optional[str]
    ai_generated: bool
    provider_status: Optional[str]
    created_at: datetime

    class Config:
        from_attributes = True


class AppointmentCreate(BaseModel):
    lead_id: int
    appointment_type: str = "test_drive"
    scheduled_for: datetime
    notes: str = ""


class AppointmentOut(BaseModel):
    id: int
    lead_id: int
    appointment_type: str
    scheduled_for: datetime
    confirmed: bool
    notes: str
    created_at: datetime

    class Config:
        from_attributes = True


class SendMessageRequest(BaseModel):
    lead_id: int
    channel: Channel
    objective: str = Field(
        default="first_touch",
        description="first_touch | followup | appointment_confirm | trade_cycle | service_followup | custom",
    )
    custom_instructions: Optional[str] = None
    subject: Optional[str] = None  # Email override
    body_override: Optional[str] = None


class CallRequest(BaseModel):
    lead_id: int
    objective: str = "first_touch"
    custom_instructions: Optional[str] = None


class TranscriptionRequest(BaseModel):
    audio_url: Optional[str] = None
    audio_b64: Optional[str] = None


class DashboardStats(BaseModel):
    total_leads: int
    new_leads: int
    appointments_set: int
    contacts_today: int
    by_status: dict[str, int]
    by_channel: dict[str, int]


class IntegrationStatus(BaseModel):
    anthropic: bool
    whisper: bool
    twilio: bool
    smtp: bool
    drivecentric: bool
    dms: bool
    notes: dict[str, str] = {}


class AgentReply(BaseModel):
    message: str
    next_action: Optional[str] = None
    metadata: dict[str, Any] = {}
