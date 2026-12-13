"""Switches that turn an Ochno hub's ports on and off."""

from __future__ import annotations

from typing import Any

from homeassistant.components.switch import SwitchEntity
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import OchnoConfigEntry
from .coordinator import OchnoCoordinator
from .entity import OchnoPortEntity
from .parsing import config_with_port, hub_config, port_count, port_enabled


async def async_setup_entry(
    hass: HomeAssistant,
    entry: OchnoConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    coordinator = entry.runtime_data
    async_add_entities(
        OchnoPortSwitch(coordinator, hub_id, port)
        for hub_id, hub in coordinator.data.items()
        if isinstance(hub_config(hub).get("enabledports"), list)
        for port in range(1, port_count(hub) + 1)
    )


class OchnoPortSwitch(OchnoPortEntity, SwitchEntity):
    """A port's entry in the hub's "Enabled ports" setting."""

    _attr_translation_key = "port"

    def __init__(self, coordinator: OchnoCoordinator, hub_id: str, port: int) -> None:
        # The key is "enabled" to keep the unique id of version 0.1.
        super().__init__(coordinator, hub_id, port, "enabled")

    @property
    def is_on(self) -> bool | None:
        return port_enabled(self.hub, self.port)

    async def async_turn_on(self, **kwargs: Any) -> None:
        await self._async_send_config(lambda hub: config_with_port(hub, self.port, True))

    async def async_turn_off(self, **kwargs: Any) -> None:
        await self._async_send_config(lambda hub: config_with_port(hub, self.port, False))
