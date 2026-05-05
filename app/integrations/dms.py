"""Generic DMS adapter (CDK / Reynolds & Reynolds / Dealertrack).

DMS APIs vary by vendor; this adapter normalizes the operations the BDC
agent needs: pulling RO/service history for follow-ups, querying inventory,
and writing customer records. Configure DMS_PROVIDER + DMS_API_BASE to
switch backends; the mock backend ships with realistic seed data.
"""
from __future__ import annotations

import logging
from typing import Any

import httpx

from app.config import get_settings

logger = logging.getLogger(__name__)


class DmsClient:
    def __init__(self) -> None:
        self.settings = get_settings()
        self.enabled = self.settings.dms_enabled
        self.provider = self.settings.dms_provider
        self._client: httpx.AsyncClient | None = None

    async def _http(self) -> httpx.AsyncClient:
        if self._client is None:
            self._client = httpx.AsyncClient(
                base_url=self.settings.dms_api_base,
                headers={
                    "Authorization": f"Bearer {self.settings.dms_api_key}",
                    "Accept": "application/json",
                },
                timeout=20.0,
            )
        return self._client

    async def close(self) -> None:
        if self._client:
            await self._client.aclose()
            self._client = None

    async def get_service_history(self, customer_id: str) -> list[dict[str, Any]]:
        if not self.enabled:
            return [
                {"ro_number": "RO-MOCK-1", "vehicle": "2021 Silverado 1500", "mileage": 41200, "service": "Oil change"},
            ]
        client = await self._http()
        resp = await client.get(f"/customers/{customer_id}/repair-orders")
        resp.raise_for_status()
        return resp.json().get("repair_orders", [])

    async def get_trade_cycle_candidates(self) -> list[dict[str, Any]]:
        """Customers due for trade based on equity / mileage / months-in-service."""
        if not self.enabled:
            return []
        client = await self._http()
        resp = await client.get("/analytics/trade-cycle")
        resp.raise_for_status()
        return resp.json().get("candidates", [])

    async def search_inventory(self, query: dict[str, Any]) -> list[dict[str, Any]]:
        if not self.enabled:
            return []
        client = await self._http()
        resp = await client.get("/inventory", params=query)
        resp.raise_for_status()
        return resp.json().get("vehicles", [])
