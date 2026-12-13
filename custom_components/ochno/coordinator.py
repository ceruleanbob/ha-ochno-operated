"""Polls Ochno for every hub of the account."""

from __future__ import annotations

import asyncio
import logging
from typing import Any

from aiohttp import ClientError, ClientResponseError
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import (
    ConfigEntryAuthFailed,
    OAuth2TokenRequestBaseError,
    OAuth2TokenRequestReauthError,
)
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from .api import OchnoApi
from .const import DOMAIN, UPDATE_INTERVAL

_LOGGER = logging.getLogger(__name__)

type OchnoData = dict[str, dict[str, Any]]


class OchnoCoordinator(DataUpdateCoordinator[OchnoData]):
    """Hub details keyed by hub id.

    Hubs added to the account after setup appear when the entry is reloaded.
    """

    config_entry: ConfigEntry

    def __init__(self, hass: HomeAssistant, entry: ConfigEntry, api: OchnoApi) -> None:
        super().__init__(
            hass,
            _LOGGER,
            config_entry=entry,
            name=DOMAIN,
            update_interval=UPDATE_INTERVAL,
        )
        self.api = api
        self._config_locks: dict[str, asyncio.Lock] = {}

    def config_lock(self, hub_id: str) -> asyncio.Lock:
        """Held while a hub's config is read, changed and sent back."""
        return self._config_locks.setdefault(hub_id, asyncio.Lock())

    async def _async_update_data(self) -> OchnoData:
        try:
            hubs: OchnoData = {}
            for summary in await self.api.async_get_hubs():
                hub_id = summary.get("id")
                if not hub_id:
                    continue
                details = await self.api.async_get_hub(hub_id)
                hubs[hub_id] = {**summary, **details}
        except OAuth2TokenRequestReauthError:
            # Ochno refused to renew the sign-in; this starts re-authentication.
            raise
        except OAuth2TokenRequestBaseError as err:
            raise UpdateFailed("Cannot renew the Ochno sign-in") from err
        except ClientResponseError as err:
            if err.status in (401, 403):
                raise ConfigEntryAuthFailed("Ochno no longer accepts the sign-in") from err
            raise UpdateFailed(f"Ochno returned HTTP {err.status}") from err
        except (ClientError, TimeoutError) as err:
            raise UpdateFailed(f"Cannot reach Ochno: {err}") from err
        return hubs

    def async_set_hub_config(self, hub_id: str, config: dict[str, Any]) -> None:
        """Show a config just sent to Ochno without waiting for the next poll."""
        hub = self.data.get(hub_id)
        if hub is None:
            return
        data = {**(hub.get("data") or {}), "config": config}
        self.async_set_updated_data({**self.data, hub_id: {**hub, "data": data}})
