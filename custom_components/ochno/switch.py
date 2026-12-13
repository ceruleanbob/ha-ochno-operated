"""Switches that turn an Ochno hub's ports on and off."""

from __future__ import annotations

from collections.abc import Iterator
from typing import Any, override

from homeassistant.components.switch import SwitchEntity
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .coordinator import OchnoConfigEntry, OchnoCoordinator
from .entity import Hub, OchnoPortEntity, async_add_hub_entities
from .parsing import config_with_port, hub_config, port_count, port_enabled

# Each change sends the hub's whole config: one at a time.
PARALLEL_UPDATES = 1


async def async_setup_entry(
    hass: HomeAssistant,
    entry: OchnoConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up a switch for each port of each hub."""

    def entities(coordinator: OchnoCoordinator, hub_id: str, hub: Hub) -> Iterator[SwitchEntity]:
        if isinstance(hub_config(hub).get("enabledports"), list):
            for port in range(1, port_count(hub) + 1):
                yield OchnoPortSwitch(coordinator, hub_id, port)

    async_add_hub_entities(entry, async_add_entities, entities)


class OchnoPortSwitch(OchnoPortEntity, SwitchEntity):
    """A port's entry in the hub's "Enabled ports" setting."""

    _attr_translation_key = "port"

    def __init__(self, coordinator: OchnoCoordinator, hub_id: str, port: int) -> None:
        """Initialize the switch."""
        # The key is "enabled" to keep the unique id of version 0.1.
        super().__init__(coordinator, hub_id, port, "enabled")

    @property
    @override
    def is_on(self) -> bool | None:
        """Return whether the port is turned on."""
        return port_enabled(self.hub, self.port)

    @override
    async def async_turn_on(self, **kwargs: Any) -> None:
        """Turn the port on."""
        await self._async_send_config(lambda hub: config_with_port(hub, self.port, True))

    @override
    async def async_turn_off(self, **kwargs: Any) -> None:
        """Turn the port off."""
        await self._async_send_config(lambda hub: config_with_port(hub, self.port, False))
