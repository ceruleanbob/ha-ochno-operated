"""Diagnostics: the hub data the integration receives, minus anything identifying."""

from __future__ import annotations

from typing import Any

from homeassistant.components.diagnostics import async_redact_data
from homeassistant.core import HomeAssistant

from .coordinator import OchnoConfigEntry

TO_REDACT = {
    # Sign-in
    "token",
    "access_token",
    "refresh_token",
    # Account and hub identity
    "id",
    "accountId",
    "spaceId",
    "spaceIds",
    "hwId",
    "serialNumber",
    "customid",
    "name",
    # Network
    "ethernetmac",
    "wifimac",
    "mac",
    "ip",
    "gateway",
    "netmask",
    "dns",
    "ssid",
}


async def async_get_config_entry_diagnostics(
    hass: HomeAssistant, entry: OchnoConfigEntry
) -> dict[str, Any]:
    """Return diagnostics for a config entry."""
    return {
        "entry": async_redact_data(entry.data, TO_REDACT),
        # Keyed by position: hub ids are redacted.
        "hubs": [async_redact_data(hub, TO_REDACT) for hub in entry.runtime_data.data.values()],
    }
