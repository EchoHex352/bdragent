"""DriveCentric CRM integration adapter.

DriveCentric publicly announced a partner API program (per the meeting
transcript, GA September 2025). This client targets the documented v1
endpoints and falls back to a mock that mirrors the contract so the rest
of the system can run end-to-end without live credentials.
"""
from __future__ import annotations

import logging
from typing import Any

import httpx

from app.config import get_settings

logger = logging.getLogger(__name__)


class DriveCentricClient:
    def __init__(self) -> None:
        self.settings = get_settings()
        self.enabled = self.settings.drivecentric_enabled
        self._client: httpx.AsyncClient | None = None

    async def _http(self) -> httpx.AsyncClient:
        if self._client is None:
            self._client = httpx.AsyncClient(
                base_url=self.settings.drivecentric_api_base,
                headers={
                    "Authorization": f"Bearer {self.settings.drivecentric_api_key}",
                    "X-Dealer-Id": self.settings.drivecentric_dealer_id,
                    "Accept": "application/json",
                },
                timeout=20.0,
            )
        return self._client

    async def close(self) -> None:
        if self._client:
            await self._client.aclose()
            self._client = None

    # ---------- Leads ----------

    async def upsert_lead(self, lead: dict[str, Any]) -> dict[str, Any]:
        """Create or update a lead. Returns CRM-side lead record with `id`."""
        if not self.enabled:
            return {
                "id": f"DC-MOCK-{lead.get('phone') or lead.get('email') or 'lead'}",
                "status": "ok",
                "mock": True,
            }
        client = await self._http()
        resp = await client.post("/leads", json=lead)
        resp.raise_for_status()
        return resp.json()

    async def get_lead(self, crm_id: str) -> dict[str, Any] | None:
        if not self.enabled:
            return {"id": crm_id, "mock": True}
        client = await self._http()
        resp = await client.get(f"/leads/{crm_id}")
        if resp.status_code == 404:
            return None
        resp.raise_for_status()
        return resp.json()

    async def log_activity(self, crm_id: str, payload: dict[str, Any]) -> dict[str, Any]:
        """Append a phone/SMS/email touchpoint to the lead's CRM activity feed."""
        if not self.enabled:
            logger.info("[mock crm] activity for %s: %s", crm_id, payload.get("type"))
            return {"id": "MOCK", "mock": True}
        client = await self._http()
        resp = await client.post(f"/leads/{crm_id}/activities", json=payload)
        resp.raise_for_status()
        return resp.json()

    async def create_appointment(self, crm_id: str, payload: dict[str, Any]) -> dict[str, Any]:
        if not self.enabled:
            return {"id": f"DC-APPT-MOCK-{crm_id}", "mock": True}
        client = await self._http()
        resp = await client.post(f"/leads/{crm_id}/appointments", json=payload)
        resp.raise_for_status()
        return resp.json()

    async def search_inventory(self, query: dict[str, Any]) -> list[dict[str, Any]]:
        if not self.enabled:
            return []
        client = await self._http()
        resp = await client.get("/inventory", params=query)
        resp.raise_for_status()
        return resp.json().get("results", [])
