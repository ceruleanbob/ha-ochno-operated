"""Polls Ochno for every hub of the account."""

from __future__ import annotations

import asyncio
from collections.abc import Callable
import logging
from typing import Any, override

from aiohttp import ClientError, ClientResponseError
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import (
    ConfigEntryAuthFailed,
    OAuth2TokenRequestBaseError,
    OAuth2TokenRequestReauthError,
)
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from .api import OchnoApi
from .const import DOMAIN, UPDATE_INTERVAL

_LOGGER = logging.getLogger(__name__)

type OchnoData = dict[str, dict[str, Any]]
type OchnoConfigEntry = ConfigEntry[OchnoCoordinator]


class OchnoCoordinator(DataUpdateCoordinator[OchnoData]):
    """Fetch every hub of the account, keyed by hub id."""

    config_entry: OchnoConfigEntry

    def __init__(self, hass: HomeAssistant, entry: OchnoConfigEntry, api: OchnoApi) -> None:
        """Initialize the coordinator."""
        super().__init__(
            hass,
            _LOGGER,
            config_entry=entry,
            name=DOMAIN,
            update_interval=UPDATE_INTERVAL,
        )
        self.api = api
        self._config_locks: dict[str, asyncio.Lock] = {}

    @override
    async def _async_update_data(self) -> OchnoData:
        """Fetch the hub list, then each hub's details."""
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
            raise UpdateFailed(
                translation_domain=DOMAIN, translation_key="token_renewal_failed"
            ) from err
        except ClientResponseError as err:
            if err.status in (401, 403):
                raise ConfigEntryAuthFailed(
                    translation_domain=DOMAIN, translation_key="auth_failed"
                ) from err
            raise UpdateFailed(
                translation_domain=DOMAIN,
                translation_key="api_error",
                translation_placeholders={"status": str(err.status)},
            ) from err
        except (ClientError, TimeoutError) as err:
            raise UpdateFailed(
                translation_domain=DOMAIN,
                translation_key="cannot_connect",
                translation_placeholders={"error": str(err)},
            ) from err

        if self.data is not None:
            self._remove_devices(self.data.keys() - hubs.keys())
        return hubs

    def _remove_devices(self, hub_ids: set[str]) -> None:
        """Remove the devices of hubs no longer in the account."""
        device_registry = dr.async_get(self.hass)
        for hub_id in hub_ids:
            device = device_registry.async_get_device_by_identifier(
                (DOMAIN, hub_id), self.config_entry.entry_id
            )
            if device is not None:
                _LOGGER.info("Removing %s: it is no longer in the Ochno account", device.name)
                device_registry.async_update_device(
                    device.id, remove_config_entry_id=self.config_entry.entry_id
                )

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
