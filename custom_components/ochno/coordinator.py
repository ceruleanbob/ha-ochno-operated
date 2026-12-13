"""Polls Ochno for every hub of the account."""

from __future__ import annotations

import asyncio
from collections.abc import Callable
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

    async def async_send_hub_config(
        self, hub_id: str, build: Callable[[dict[str, Any]], dict[str, Any]]
    ) -> None:
        """Send Ochno a config built from the hub's latest data, and show it.

        The whole config is sent, so it is built inside a per-hub lock: a
        change made a moment ago is included rather than undone.
        """
        async with self._config_locks.setdefault(hub_id, asyncio.Lock()):
            hub = self.data[hub_id]
            config = build(hub)
            await self.api.async_put_hub_config(hub_id, config)
            # Shown at once rather than after the next poll.
            data = {**(hub.get("data") or {}), "config": config}
            self.async_set_updated_data({**self.data, hub_id: {**hub, "data": data}})
