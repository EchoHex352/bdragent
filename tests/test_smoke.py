"""Smoke tests — confirm the full stack runs end-to-end in mock mode."""
from __future__ import annotations

import os
import sys
import tempfile

# Use a throwaway DB per test session.
_tmp_db = tempfile.NamedTemporaryFile(suffix=".db", delete=False)
os.environ["DATABASE_URL"] = f"sqlite:///{_tmp_db.name}"
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from fastapi.testclient import TestClient  # noqa: E402

from app.database import init_db  # noqa: E402
from app.main import app  # noqa: E402
from app.seed import seed_database  # noqa: E402


def setup_module(module):
    init_db()
    seed_database()


def test_status_endpoint():
    with TestClient(app) as client:
        r = client.get("/api/status")
        assert r.status_code == 200
        data = r.json()
        # In CI without secrets, all should be False (mock mode).
        for k in ("anthropic", "whisper", "twilio", "smtp", "drivecentric", "dms"):
            assert k in data


def test_seed_loaded():
    with TestClient(app) as client:
        r = client.get("/api/leads")
        assert r.status_code == 200
        leads = r.json()
        assert len(leads) >= 5
        names = {l["first_name"] for l in leads}
        assert "Brian" in names


def test_stats():
    with TestClient(app) as client:
        r = client.get("/api/stats")
        assert r.status_code == 200
        s = r.json()
        assert s["total_leads"] >= 5
        assert "by_status" in s
        assert "by_channel" in s


def test_create_lead_and_send_sms():
    with TestClient(app) as client:
        r = client.post(
            "/api/leads",
            json={
                "first_name": "Test",
                "last_name": "Buyer",
                "phone": "+15551234567",
                "email": "test@example.com",
                "tcpa_consent": True,
                "vehicle_of_interest": "Trax LT",
            },
        )
        assert r.status_code == 200
        lead_id = r.json()["id"]

        # Preview a draft (no send)
        r = client.post(
            "/api/agent/preview",
            json={"lead_id": lead_id, "channel": "sms", "objective": "first_touch"},
        )
        assert r.status_code == 200
        assert "Trax" in r.json()["message"] or "Iron Trail" in r.json()["message"]

        # Send via mock SMS
        r = client.post(
            "/api/agent/send",
            json={"lead_id": lead_id, "channel": "sms", "objective": "first_touch"},
        )
        assert r.status_code == 200
        comm = r.json()
        assert comm["channel"] == "sms"
        assert comm["direction"] == "outbound"
        assert comm["provider_status"] in ("queued", "sent", "delivered")


def test_compliance_blocks_no_consent():
    with TestClient(app) as client:
        r = client.post(
            "/api/leads",
            json={"first_name": "NoConsent", "phone": "+15555550199", "tcpa_consent": False},
        )
        lead_id = r.json()["id"]
        r = client.post(
            "/api/agent/send",
            json={"lead_id": lead_id, "channel": "sms", "objective": "first_touch"},
        )
        assert r.status_code == 409
        assert "TCPA" in r.text


def test_inbound_sms_triggers_reply():
    with TestClient(app) as client:
        # Use the seed Brian (TCPA consented)
        r = client.get("/api/leads")
        brian = next(l for l in r.json() if l["first_name"] == "Brian")
        r = client.post(
            "/api/twilio/sms",
            data={"From": brian["phone"], "Body": "Yes Thursday at 5:30 works"},
        )
        assert r.status_code == 200
        # An outbound reply should be logged
        r = client.get(f"/api/communications?lead_id={brian['id']}")
        comms = r.json()
        assert any(c["direction"] == "outbound" and c["channel"] == "sms" for c in comms)


def test_dashboard_html_loads():
    with TestClient(app) as client:
        r = client.get("/")
        assert r.status_code == 200
        assert "Iron Trail Chevrolet" in r.text
        assert "BDC" in r.text
