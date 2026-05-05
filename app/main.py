"""FastAPI entrypoint: dashboard, REST API, Twilio webhooks."""
from __future__ import annotations

import logging
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Optional

from fastapi import Depends, FastAPI, Form, HTTPException, Request
from fastapi.responses import HTMLResponse, PlainTextResponse, Response
from fastapi.staticfiles import StaticFiles
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.config import get_settings
from app.database import get_db, init_db
from app.models import (
    Appointment,
    Channel,
    Communication,
    Direction,
    InventoryVehicle,
    Intent,
    Lead,
    LeadSource,
    LeadStatus,
)
from app.schemas import (
    AgentReply,
    AppointmentCreate,
    AppointmentOut,
    CallRequest,
    CommunicationOut,
    DashboardStats,
    IntegrationStatus,
    LeadCreate,
    LeadOut,
    LeadUpdate,
    SendMessageRequest,
    TranscriptionRequest,
)
from app.seed import seed_database
from app.services import BdcService, ComplianceError

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
logger = logging.getLogger(__name__)

BASE_DIR = Path(__file__).resolve().parent.parent

app = FastAPI(
    title="Iron Trail Chevrolet — BDC Agent",
    description="AI Business Development Center agent: voice + SMS + email with CRM/DMS sync.",
    version="1.0.0",
)

service = BdcService()


@app.on_event("startup")
def _startup() -> None:
    init_db()
    seed_database()


# ---------------------------------------------------------------------------
# Dashboard (HTML)
# ---------------------------------------------------------------------------

app.mount("/static", StaticFiles(directory=str(BASE_DIR / "static")), name="static")


@app.get("/", response_class=HTMLResponse)
def dashboard() -> HTMLResponse:
    html = (BASE_DIR / "static" / "index.html").read_text()
    return HTMLResponse(html)


# ---------------------------------------------------------------------------
# Status
# ---------------------------------------------------------------------------

@app.get("/api/status", response_model=IntegrationStatus)
def integration_status() -> IntegrationStatus:
    s = get_settings()
    notes = {}
    if not s.anthropic_enabled:
        notes["anthropic"] = "Set ANTHROPIC_API_KEY for live LLM. Running in template fallback mode."
    if not s.whisper_enabled:
        notes["whisper"] = "Set OPENAI_API_KEY or WHISPER_LOCAL_URL for live STT."
    if not s.twilio_enabled:
        notes["twilio"] = "Set TWILIO_* envs to place real calls/SMS."
    if not s.smtp_enabled:
        notes["smtp"] = "Set SMTP_* envs to send real email."
    if not s.drivecentric_enabled:
        notes["drivecentric"] = "Set DRIVECENTRIC_API_KEY + DRIVECENTRIC_DEALER_ID for live CRM sync."
    if not s.dms_enabled:
        notes["dms"] = "Set DMS_API_BASE + DMS_API_KEY for live DMS sync."
    return IntegrationStatus(
        anthropic=s.anthropic_enabled,
        whisper=s.whisper_enabled,
        twilio=s.twilio_enabled,
        smtp=s.smtp_enabled,
        drivecentric=s.drivecentric_enabled,
        dms=s.dms_enabled,
        notes=notes,
    )


# ---------------------------------------------------------------------------
# Leads
# ---------------------------------------------------------------------------

@app.get("/api/leads", response_model=list[LeadOut])
def list_leads(
    status: Optional[LeadStatus] = None,
    q: Optional[str] = None,
    db: Session = Depends(get_db),
) -> list[LeadOut]:
    query = db.query(Lead)
    if status:
        query = query.filter(Lead.status == status)
    if q:
        like = f"%{q.lower()}%"
        query = query.filter(
            (func.lower(Lead.first_name).like(like))
            | (func.lower(Lead.last_name).like(like))
            | (func.lower(Lead.email).like(like))
            | (Lead.phone.like(f"%{q}%"))
        )
    return query.order_by(Lead.updated_at.desc()).limit(200).all()


@app.post("/api/leads", response_model=LeadOut)
async def create_lead(payload: LeadCreate, db: Session = Depends(get_db)) -> LeadOut:
    lead = Lead(**payload.model_dump())
    db.add(lead)
    db.commit()
    db.refresh(lead)

    try:
        crm = await service.crm.upsert_lead(
            {
                "first_name": lead.first_name,
                "last_name": lead.last_name,
                "email": lead.email,
                "phone": lead.phone,
                "source": lead.source.value,
                "intent": lead.intent.value,
                "vehicle_of_interest": lead.vehicle_of_interest,
                "tcpa_consent": lead.tcpa_consent,
            }
        )
        lead.crm_id = str(crm.get("id"))
        db.commit()
    except Exception as exc:
        logger.warning("CRM upsert failed (continuing): %s", exc)

    return lead


@app.get("/api/leads/{lead_id}", response_model=LeadOut)
def get_lead(lead_id: int, db: Session = Depends(get_db)) -> LeadOut:
    lead = db.get(Lead, lead_id)
    if not lead:
        raise HTTPException(404, "Lead not found")
    return lead


@app.patch("/api/leads/{lead_id}", response_model=LeadOut)
def update_lead(lead_id: int, payload: LeadUpdate, db: Session = Depends(get_db)) -> LeadOut:
    lead = db.get(Lead, lead_id)
    if not lead:
        raise HTTPException(404, "Lead not found")
    for k, v in payload.model_dump(exclude_unset=True).items():
        setattr(lead, k, v)
    db.commit()
    db.refresh(lead)
    return lead


# ---------------------------------------------------------------------------
# Communications
# ---------------------------------------------------------------------------

@app.get("/api/communications", response_model=list[CommunicationOut])
def list_communications(
    lead_id: Optional[int] = None,
    channel: Optional[Channel] = None,
    limit: int = 100,
    db: Session = Depends(get_db),
) -> list[CommunicationOut]:
    query = db.query(Communication)
    if lead_id:
        query = query.filter(Communication.lead_id == lead_id)
    if channel:
        query = query.filter(Communication.channel == channel)
    return query.order_by(Communication.created_at.desc()).limit(limit).all()


@app.post("/api/agent/send", response_model=CommunicationOut)
async def agent_send(req: SendMessageRequest, db: Session = Depends(get_db)) -> CommunicationOut:
    lead = db.get(Lead, req.lead_id)
    if not lead:
        raise HTTPException(404, "Lead not found")
    try:
        comm = await service.send(
            db,
            lead,
            req.channel,
            req.objective,
            custom_instructions=req.custom_instructions,
            subject_override=req.subject,
            body_override=req.body_override,
        )
    except ComplianceError as ce:
        raise HTTPException(409, str(ce))
    except ValueError as ve:
        raise HTTPException(400, str(ve))
    return comm


@app.post("/api/agent/call", response_model=CommunicationOut)
async def agent_call(req: CallRequest, db: Session = Depends(get_db)) -> CommunicationOut:
    lead = db.get(Lead, req.lead_id)
    if not lead:
        raise HTTPException(404, "Lead not found")
    try:
        comm = await service.send(
            db,
            lead,
            Channel.voice,
            req.objective,
            custom_instructions=req.custom_instructions,
        )
    except ComplianceError as ce:
        raise HTTPException(409, str(ce))
    except ValueError as ve:
        raise HTTPException(400, str(ve))
    return comm


@app.post("/api/agent/preview", response_model=AgentReply)
def agent_preview(req: SendMessageRequest, db: Session = Depends(get_db)) -> AgentReply:
    """Draft a message without sending — useful for dashboard preview pane."""
    from app.agent import AgentContext

    lead = db.get(Lead, req.lead_id)
    if not lead:
        raise HTTPException(404, "Lead not found")
    ctx = AgentContext(
        lead=lead,
        channel=req.channel,
        objective=req.objective,
        custom_instructions=req.custom_instructions,
        history=list(lead.communications)[-10:],
    )
    drafted = service.agent.compose(ctx)
    return AgentReply(message=drafted["body"], metadata={"subject": drafted.get("subject", "")})


# ---------------------------------------------------------------------------
# Whisper transcription
# ---------------------------------------------------------------------------

@app.post("/api/transcribe")
async def transcribe(req: TranscriptionRequest) -> dict:
    if req.audio_url:
        text = await service.whisper.transcribe_url(req.audio_url)
    elif req.audio_b64:
        text = await service.whisper.transcribe_b64(req.audio_b64)
    else:
        raise HTTPException(400, "Provide audio_url or audio_b64")
    return {"text": text}


# ---------------------------------------------------------------------------
# Twilio webhooks (voice + SMS)
# ---------------------------------------------------------------------------

@app.post("/api/twilio/voice")
async def twilio_voice_entry(
    request: Request,
    db: Session = Depends(get_db),
) -> Response:
    """First-leg TwiML for an outbound call. Plays the agent opener and records reply."""
    form = await request.form()
    to = form.get("To") or form.get("Called")
    lead = db.query(Lead).filter(Lead.phone == to).first()
    if not lead:
        twiml = service.followup_twiml("Hello, this is Iron Trail Chevrolet. Goodbye.")
    else:
        twiml = service.opening_twiml_for(lead)
    return Response(content=twiml, media_type="application/xml")


@app.post("/api/twilio/voice/turn")
async def twilio_voice_turn(
    request: Request,
    db: Session = Depends(get_db),
) -> Response:
    """Mid-call turn: Twilio posted the caller's recording, we transcribe, reply, loop."""
    form = await request.form()
    recording_url = form.get("RecordingUrl")
    from_number = form.get("From")
    lead = db.query(Lead).filter(Lead.phone == from_number).first()
    if not lead:
        twiml = service.followup_twiml("Thanks for calling, goodbye.")
        return Response(content=twiml, media_type="application/xml")

    transcript = ""
    if recording_url:
        try:
            transcript = await service.transcribe_recording(f"{recording_url}.wav")
        except Exception as exc:
            logger.warning("Whisper transcribe failed: %s", exc)

    if not transcript:
        twiml = service.followup_twiml(
            f"Thanks {lead.first_name}, I'll send you a text with a couple of times. Talk soon."
        )
        return Response(content=twiml, media_type="application/xml")

    inbound, outbound = await service.handle_inbound_message(
        db, lead, Channel.voice, transcript, audio_url=recording_url
    )
    twiml = service.followup_twiml(outbound.body)
    return Response(content=twiml, media_type="application/xml")


@app.post("/api/twilio/recording")
async def twilio_recording_status(request: Request) -> PlainTextResponse:
    form = await request.form()
    logger.info(
        "Twilio recording: sid=%s status=%s url=%s",
        form.get("RecordingSid"),
        form.get("RecordingStatus"),
        form.get("RecordingUrl"),
    )
    return PlainTextResponse("ok")


@app.post("/api/twilio/sms")
async def twilio_sms_inbound(
    From: str = Form(...),
    Body: str = Form(...),
    db: Session = Depends(get_db),
) -> Response:
    """Inbound SMS webhook — log and reply via the agent."""
    lead = db.query(Lead).filter(Lead.phone == From).first()
    if not lead:
        # Auto-create unknown number as a new lead
        lead = Lead(first_name="Unknown", phone=From, source=LeadSource.phone_in, tcpa_consent=True)
        db.add(lead)
        db.commit()
        db.refresh(lead)

    await service.handle_inbound_message(db, lead, Channel.sms, Body)
    # Empty TwiML — we already sent via REST; avoids double-reply.
    return Response(content="<Response/>", media_type="application/xml")


# ---------------------------------------------------------------------------
# Inbound email webhook (e.g. SendGrid Inbound Parse / Mailgun)
# ---------------------------------------------------------------------------

@app.post("/api/email/inbound")
async def email_inbound(
    request: Request,
    db: Session = Depends(get_db),
) -> dict:
    payload = await request.json() if request.headers.get("content-type", "").startswith("application/json") else dict(await request.form())
    from_email = payload.get("from") or payload.get("From")
    subject = payload.get("subject") or payload.get("Subject", "")
    body = payload.get("text") or payload.get("body") or payload.get("plain", "")

    lead = db.query(Lead).filter(Lead.email == from_email).first()
    if not lead:
        lead = Lead(first_name="Unknown", email=from_email, source=LeadSource.website, tcpa_consent=False)
        db.add(lead)
        db.commit()
        db.refresh(lead)

    await service.handle_inbound_message(db, lead, Channel.email, f"{subject}\n\n{body}")
    return {"ok": True}


# ---------------------------------------------------------------------------
# Appointments
# ---------------------------------------------------------------------------

@app.post("/api/appointments", response_model=AppointmentOut)
async def create_appointment(payload: AppointmentCreate, db: Session = Depends(get_db)) -> AppointmentOut:
    lead = db.get(Lead, payload.lead_id)
    if not lead:
        raise HTTPException(404, "Lead not found")
    appt = Appointment(**payload.model_dump())
    db.add(appt)
    lead.status = LeadStatus.appointment_set
    db.commit()
    db.refresh(appt)

    try:
        crm = await service.crm.create_appointment(
            lead.crm_id or f"local-{lead.id}",
            {
                "type": appt.appointment_type,
                "scheduled_for": appt.scheduled_for.isoformat(),
                "notes": appt.notes,
            },
        )
        appt.crm_appointment_id = str(crm.get("id"))
        db.commit()
    except Exception as exc:
        logger.warning("CRM appointment sync failed: %s", exc)

    return appt


@app.get("/api/appointments", response_model=list[AppointmentOut])
def list_appointments(db: Session = Depends(get_db)) -> list[AppointmentOut]:
    return db.query(Appointment).order_by(Appointment.scheduled_for.asc()).all()


# ---------------------------------------------------------------------------
# Inventory (DriveCentric/DMS-backed; falls back to local seed)
# ---------------------------------------------------------------------------

@app.get("/api/inventory")
def list_inventory(model: Optional[str] = None, db: Session = Depends(get_db)) -> list[dict]:
    query = db.query(InventoryVehicle).filter(InventoryVehicle.status == "available")
    if model:
        query = query.filter(InventoryVehicle.model.ilike(f"%{model}%"))
    rows = query.all()
    return [
        {
            "stock_number": r.stock_number,
            "vin": r.vin,
            "year": r.year,
            "make": r.make,
            "model": r.model,
            "trim": r.trim,
            "price": r.price,
            "mileage": r.mileage,
            "is_new": r.is_new,
        }
        for r in rows
    ]


# ---------------------------------------------------------------------------
# Dashboard stats
# ---------------------------------------------------------------------------

@app.get("/api/stats", response_model=DashboardStats)
def stats(db: Session = Depends(get_db)) -> DashboardStats:
    today_start = datetime.combine(date.today(), datetime.min.time())
    contacts_today = (
        db.query(func.count(Communication.id))
        .filter(Communication.created_at >= today_start)
        .scalar()
        or 0
    )

    by_status_rows = db.query(Lead.status, func.count(Lead.id)).group_by(Lead.status).all()
    by_channel_rows = (
        db.query(Communication.channel, func.count(Communication.id))
        .group_by(Communication.channel)
        .all()
    )

    return DashboardStats(
        total_leads=db.query(func.count(Lead.id)).scalar() or 0,
        new_leads=db.query(func.count(Lead.id)).filter(Lead.status == LeadStatus.new).scalar() or 0,
        appointments_set=db.query(func.count(Appointment.id)).scalar() or 0,
        contacts_today=contacts_today,
        by_status={s.value: c for s, c in by_status_rows},
        by_channel={c.value: n for c, n in by_channel_rows},
    )
