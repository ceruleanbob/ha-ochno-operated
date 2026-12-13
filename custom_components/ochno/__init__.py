"""Ochno Operated: Ochno hubs through Ochno's cloud API."""

from __future__ import annotations

from homeassistant.const import Platform
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryNotReady
from homeassistant.helpers import config_entry_oauth2_flow

from .api import OchnoApi
from .const import DOMAIN
from .coordinator import OchnoConfigEntry, OchnoCoordinator

PLATFORMS = [Platform.BINARY_SENSOR, Platform.SENSOR, Platform.SWITCH]


async def async_setup_entry(hass: HomeAssistant, entry: OchnoConfigEntry) -> bool:
    """Set up Ochno Operated from a config entry."""
    implementation = await config_entry_oauth2_flow.async_get_config_entry_implementation(
        hass, entry
    )
    session = config_entry_oauth2_flow.OAuth2Session(hass, entry, implementation)
    try:
        # Token errors already say whether to retry or to sign in again.
        await session.async_ensure_token_valid()
    except TimeoutError as err:
        raise ConfigEntryNotReady(translation_domain=DOMAIN, translation_key="timeout") from err

    coordinator = OchnoCoordinator(hass, entry, OchnoApi(session))
    await coordinator.async_config_entry_first_refresh()
    entry.runtime_data = coordinator

    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    return True


async def async_unload_entry(hass: HomeAssistant, entry: OchnoConfigEntry) -> bool:
    """Unload a config entry."""
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
