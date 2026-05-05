# Iron Trail Chevrolet — AI Business Development Center Agent

A working, end-to-end AI BDC agent for [Iron Trail Chevrolet](https://www.irontrailchevrolet.com).
The agent calls, texts, and emails prospects with a tuned automotive sales
persona, logs every touchpoint, syncs to DriveCentric CRM and the dealership's
DMS, and exposes a single-page dashboard for the BDC manager.

Built to deliver against the asks from the discovery meeting (per the
transcript provided): multi-modal communication (phone / SMS / email), CRM +
DMS integration, TCPA-compliant outreach, and a dashboard that tracks every
interaction. Whisper is wired in for speech-to-text in the voice flow as
requested.

---

## Architecture

```
                   ┌─────────────────────────────────────────────────┐
                   │           Dashboard  (HTML/JS, /static)          │
                   └────────────────┬────────────────────────────────┘
                                    │ REST
┌──────────────┐      ┌─────────────▼──────────────┐      ┌────────────────────┐
│  Twilio      │◄────►│   FastAPI (app/main.py)    │◄────►│  DriveCentric CRM  │
│  Voice + SMS │      │   - Routes & webhooks      │      │  (app/integrations │
└──────┬───────┘      │   - Compliance gate        │      │   /crm.py)         │
       │              │   - BdcService orchestrator │      └────────────────────┘
       │ rec.wav      │                            │
       ▼              │   ┌──────────────────────┐ │      ┌────────────────────┐
┌──────────────┐      │   │  BdcAgent (Claude)   │ │◄────►│  DMS (CDK/Reynolds │
│  Whisper     │─────►│   │  (app/agent.py)      │ │      │  /Dealertrack)     │
│  STT         │      │   └──────────────────────┘ │      └────────────────────┘
└──────────────┘      │            │                │
                      │   SQLite (leads, comms,    │      ┌────────────────────┐
                      │   appointments, inventory) │      │  SMTP (email)      │
                      └────────────────────────────┘      └────────────────────┘
```

- **`app/main.py`** — FastAPI entrypoint, REST API, Twilio voice/SMS webhooks, inbound email webhook.
- **`app/services.py`** — Orchestration: compliance check → agent draft → channel send → DB log → CRM sync.
- **`app/agent.py`** — `BdcAgent` (Claude-backed, with safe template fallback). Tuned system prompt for an automotive BDR.
- **`app/integrations/`** — Pluggable adapters: Twilio voice, Twilio SMS, SMTP, OpenAI/local Whisper, DriveCentric CRM, generic DMS.
- **`app/models.py`** — SQLAlchemy models: `Lead`, `Communication`, `Appointment`, `InventoryVehicle`, `AgentRun`.
- **`static/`** — Dashboard SPA (vanilla HTML/CSS/JS — no build step).

### Mock-mode safety net

Every external integration falls back to a **mock implementation** when its
credentials are absent. That means you can clone this repo and `./run.sh` —
the dashboard, lead workflow, AI drafting, and webhooks all work end-to-end
with zero paid API keys for demos. Set the relevant envs in `.env` to swap
each mock for the live provider.

---

## Quick start

```bash
git clone <this repo>
cd bdragent
./run.sh                  # creates venv, installs deps, copies .env, runs uvicorn
```

Open <http://localhost:8000> for the dashboard. The seed data includes:

- Brian Schacht (the prospect from the meeting transcript) with a sample
  inbound + AI-drafted reply already in his thread.
- 4 additional leads across sales / service / trade-cycle / appointment-set states.
- 5 inventory vehicles (Silverado 1500 Trail Boss, Equinox RS, used Silverado, Trax LT, Tahoe Z71).

### Run the test suite

```bash
source .venv/bin/activate
pytest -q
```

Tests cover: API status, seeded data, lead creation, AI drafting, mock SMS
send, TCPA compliance gating, inbound SMS → AI reply round-trip, dashboard HTML.

### Docker

```bash
cp .env.example .env       # fill in your keys
docker compose up --build
```

---

## Going live

Edit `.env` to switch any integration from mock to live:

| Capability | Mock-mode behavior | To go live, set |
|---|---|---|
| LLM drafting | Deterministic templates | `ANTHROPIC_API_KEY` (uses `claude-opus-4-7`) |
| Voice STT (Whisper) | Returns canned transcript | `OPENAI_API_KEY` **or** `WHISPER_LOCAL_URL` (whisper.cpp server) |
| Outbound voice + SMS | Logs `MOCK-…` SIDs | `TWILIO_ACCOUNT_SID`, `TWILIO_AUTH_TOKEN`, `TWILIO_FROM_NUMBER`, `PUBLIC_BASE_URL` |
| Email | Logs locally | `SMTP_HOST`, `SMTP_PORT`, `SMTP_USERNAME`, `SMTP_PASSWORD` |
| DriveCentric CRM sync | In-memory acks | `DRIVECENTRIC_API_KEY`, `DRIVECENTRIC_DEALER_ID` |
| DMS sync (CDK / Reynolds / Dealertrack) | Returns demo data | `DMS_PROVIDER`, `DMS_API_BASE`, `DMS_API_KEY` |

### Twilio webhook URLs (when you go live)

Point your Twilio number at:

- **Voice** (outbound URL): `${PUBLIC_BASE_URL}/api/twilio/voice`
- **Voice** (status callback): `${PUBLIC_BASE_URL}/api/twilio/recording`
- **SMS inbound**: `${PUBLIC_BASE_URL}/api/twilio/sms`

Use `ngrok http 8000` (or a Cloudflare Tunnel) in development to expose `PUBLIC_BASE_URL`.

### Whisper

Two paths supported:

1. **Hosted** — set `OPENAI_API_KEY`, the agent uses `whisper-1` via the OpenAI Python SDK.
2. **Self-hosted** — run [`whisper.cpp`](https://github.com/ggerganov/whisper.cpp)'s HTTP server and set `WHISPER_LOCAL_URL=http://localhost:8080`. Useful when call recordings can't leave the dealer's network.

---

## What the agent does (mapped to the meeting transcript)

| Meeting ask | Where it lives in the code |
|---|---|
| "AI BDC agents can perform like multiple human salespeople, calls/texts/emails" | `app/services.py::BdcService.send` orchestrates voice/SMS/email; `app/agent.py` drafts in-channel-appropriate copy |
| "AI handles inbound lead follow-ups to schedule test drives" | Inbound SMS webhook (`/api/twilio/sms`) and inbound voice turn (`/api/twilio/voice/turn`) → `handle_inbound_message` |
| "DriveCentric CRM integration" | `app/integrations/crm.py` (Bearer auth, partner v1 endpoints) |
| "AI builds are custom to each client's workflows" | `Settings` (env-driven dealership branding, agent name, hours, compliance rules) |
| "Respects TCPA compliance" | `BdcService._check_outbound_allowed` — consent gate + quiet hours |
| "Trade cycle follow-up" | `app/integrations/dms.py::get_trade_cycle_candidates` + `objective="trade_cycle"` |
| "Service advisor agent upsells based on vehicle condition" | `objective="service_followup"` + DMS RO history |
| "Dashboard tracking communications" | `static/` SPA + `/api/communications`, `/api/stats` |
| "Whisper voice model" | `app/integrations/voice.py::WhisperClient` (OpenAI Whisper or local whisper.cpp) |

---

## API reference (selected)

| Method & path | Purpose |
|---|---|
| `GET /api/status` | Integration health (which channels are live vs. mock) |
| `GET /api/stats` | Dashboard KPIs |
| `GET/POST/PATCH /api/leads[/{id}]` | Lead CRUD (auto-syncs to DriveCentric) |
| `GET /api/communications?lead_id=…` | Communication log |
| `POST /api/agent/preview` | Draft a message without sending (dashboard preview) |
| `POST /api/agent/send` | Generate and send via channel (sms/email/voice) |
| `POST /api/agent/call` | Place an outbound call |
| `POST /api/transcribe` | Whisper STT for an audio URL or base64 blob |
| `POST /api/twilio/voice` | TwiML for outbound call opening line |
| `POST /api/twilio/voice/turn` | Mid-call turn — STT + AI reply + continue |
| `POST /api/twilio/sms` | Inbound SMS → AI reply |
| `POST /api/email/inbound` | Inbound email webhook (SendGrid Inbound Parse / Mailgun) |
| `POST /api/appointments` | Create appointment + sync to CRM |
| `GET /api/inventory` | Available inventory (DMS-backed when configured) |

---

## Customizing the agent persona

The system prompt is in `app/agent.py::SYSTEM_PROMPT`. Variables are supplied
from `Settings`, so you can rebrand for another rooftop without touching code:

```env
DEALERSHIP_NAME=Iron Trail Chevrolet
AGENT_NAME=Riley
DEALERSHIP_PHONE=+12182834083
DEALERSHIP_ADDRESS=2419 Highway 169, Virginia, MN 55792
```

`OBJECTIVE_GUIDE` defines the playbook for each campaign type
(`first_touch`, `followup`, `appointment_confirm`, `trade_cycle`,
`service_followup`, `custom`).

---

## Compliance notes

- **TCPA** — outbound calls and SMS are blocked unless `Lead.tcpa_consent = True`.
- **Quiet hours** — voice/SMS suppressed between 9 PM and 8 AM dealership-local
  by default (configurable via `QUIET_HOURS_START` / `QUIET_HOURS_END`).
- **STOP / unsubscribe** — inbound replies that contain "stop", "unsubscribe",
  "remove", or "do not" automatically flip the lead to `do_not_contact` and
  suppress further outreach.
- **Human handoff** — inbound replies asking for "human", "manager", or
  "real person" tag the lead and flag for the BDC manager.

---

## License

Proprietary — built for Iron Trail Chevrolet.
