from datetime import datetime
import enum

from sqlalchemy import (
    Column,
    DateTime,
    Enum,
    Float,
    ForeignKey,
    Integer,
    String,
    Text,
    Boolean,
    JSON,
)
from sqlalchemy.orm import relationship

from app.database import Base


class Channel(str, enum.Enum):
    voice = "voice"
    sms = "sms"
    email = "email"
    note = "note"


class Direction(str, enum.Enum):
    inbound = "inbound"
    outbound = "outbound"


class LeadStatus(str, enum.Enum):
    new = "new"
    contacted = "contacted"
    engaged = "engaged"
    appointment_set = "appointment_set"
    appointment_confirmed = "appointment_confirmed"
    sold = "sold"
    lost = "lost"
    do_not_contact = "do_not_contact"


class LeadSource(str, enum.Enum):
    website = "website"
    walk_in = "walk_in"
    phone_in = "phone_in"
    third_party = "third_party"
    service = "service"
    repeat_customer = "repeat_customer"


class Intent(str, enum.Enum):
    sales = "sales"
    service = "service"
    parts = "parts"
    finance = "finance"
    trade_in = "trade_in"
    other = "other"


class Lead(Base):
    __tablename__ = "leads"

    id = Column(Integer, primary_key=True)
    crm_id = Column(String, index=True, nullable=True)
    first_name = Column(String, nullable=False)
    last_name = Column(String, nullable=False, default="")
    email = Column(String, index=True, nullable=True)
    phone = Column(String, index=True, nullable=True)
    source = Column(Enum(LeadSource), default=LeadSource.website)
    status = Column(Enum(LeadStatus), default=LeadStatus.new, index=True)
    intent = Column(Enum(Intent), default=Intent.sales)
    vehicle_of_interest = Column(String, nullable=True)
    trade_in = Column(String, nullable=True)
    notes = Column(Text, default="")
    tcpa_consent = Column(Boolean, default=False)
    do_not_contact = Column(Boolean, default=False)
    last_contacted_at = Column(DateTime, nullable=True)
    next_followup_at = Column(DateTime, nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    communications = relationship(
        "Communication", back_populates="lead", cascade="all, delete-orphan"
    )
    appointments = relationship(
        "Appointment", back_populates="lead", cascade="all, delete-orphan"
    )

    @property
    def full_name(self) -> str:
        return f"{self.first_name} {self.last_name}".strip()


class Communication(Base):
    __tablename__ = "communications"

    id = Column(Integer, primary_key=True)
    lead_id = Column(Integer, ForeignKey("leads.id"), index=True)
    channel = Column(Enum(Channel), nullable=False, index=True)
    direction = Column(Enum(Direction), nullable=False)
    subject = Column(String, nullable=True)
    body = Column(Text, default="")
    transcript = Column(Text, nullable=True)
    audio_url = Column(String, nullable=True)
    duration_seconds = Column(Float, nullable=True)
    sentiment = Column(String, nullable=True)
    ai_generated = Column(Boolean, default=True)
    provider_message_id = Column(String, nullable=True)
    provider_status = Column(String, nullable=True)
    meta = Column(JSON, default=dict)
    created_at = Column(DateTime, default=datetime.utcnow, index=True)

    lead = relationship("Lead", back_populates="communications")


class Appointment(Base):
    __tablename__ = "appointments"

    id = Column(Integer, primary_key=True)
    lead_id = Column(Integer, ForeignKey("leads.id"))
    appointment_type = Column(String, default="test_drive")
    scheduled_for = Column(DateTime, nullable=False)
    confirmed = Column(Boolean, default=False)
    notes = Column(Text, default="")
    crm_appointment_id = Column(String, nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow)

    lead = relationship("Lead", back_populates="appointments")


class InventoryVehicle(Base):
    __tablename__ = "inventory"

    id = Column(Integer, primary_key=True)
    stock_number = Column(String, unique=True, index=True)
    vin = Column(String, index=True)
    year = Column(Integer)
    make = Column(String, default="Chevrolet")
    model = Column(String)
    trim = Column(String, nullable=True)
    body_style = Column(String, nullable=True)
    color_exterior = Column(String, nullable=True)
    mileage = Column(Integer, default=0)
    price = Column(Float, default=0.0)
    is_new = Column(Boolean, default=True)
    status = Column(String, default="available")
    photo_url = Column(String, nullable=True)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)


class AgentRun(Base):
    __tablename__ = "agent_runs"

    id = Column(Integer, primary_key=True)
    lead_id = Column(Integer, ForeignKey("leads.id"))
    objective = Column(String)  # e.g. "first_touch", "followup_3day", "appointment_confirm"
    channel = Column(Enum(Channel))
    status = Column(String, default="queued")  # queued | running | completed | failed
    started_at = Column(DateTime, default=datetime.utcnow)
    completed_at = Column(DateTime, nullable=True)
    result = Column(JSON, default=dict)
    error = Column(Text, nullable=True)
