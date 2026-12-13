"""Client for the parts of the Ochno Operated API this integration uses."""

from __future__ import annotations

from typing import Any

from homeassistant.helpers import config_entry_oauth2_flow

from .const import HUBS_URL
from .parsing import unwrap


class OchnoApi:
    """Make signed-in requests to Ochno."""

    def __init__(self, session: config_entry_oauth2_flow.OAuth2Session) -> None:
        """Initialize the client."""
        self._session = session

    async def _request(self, method: str, url: str, **kwargs: Any) -> Any:
        """Make a request and return the unwrapped JSON body."""
        # async_request refreshes the access token first when it has expired.
        resp = await self._session.async_request(
            method, url, headers={"Accept": "application/json"}, **kwargs
        )
        resp.raise_for_status()
        if resp.status == 204:
            return None
        return unwrap(await resp.json(content_type=None))

    async def async_get_hubs(self) -> list[dict[str, Any]]:
        """Return the account's hubs."""
        hubs = await self._request("GET", HUBS_URL)
        return [hub for hub in hubs if isinstance(hub, dict)] if isinstance(hubs, list) else []

    async def async_get_hub(self, hub_id: str) -> dict[str, Any]:
        """Return one hub with its details."""
        hub = await self._request("GET", f"{HUBS_URL}/{hub_id}")
        return hub if isinstance(hub, dict) else {}

    async def async_put_hub_config(self, hub_id: str, config: dict[str, Any]) -> None:
        """Replace a hub's config."""
        await self._request("PUT", f"{HUBS_URL}/{hub_id}/config", json=config)
