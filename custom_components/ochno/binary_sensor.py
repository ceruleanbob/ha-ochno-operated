"""Binary sensors for Ochno hubs: online, and whether each port is in use."""

from __future__ import annotations

from collections.abc import Iterator
from typing import override

from homeassistant.components.binary_sensor import (
    BinarySensorDeviceClass,
    BinarySensorEntity,
)
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .coordinator import OchnoConfigEntry, OchnoCoordinator
from .entity import Hub, OchnoEntity, OchnoPortEntity, async_add_hub_entities
from .parsing import hub_online, port_count, port_is_connected

# Values come from the coordinator, so there is nothing to limit.
PARALLEL_UPDATES = 0


async def async_setup_entry(
    hass: HomeAssistant,
    entry: OchnoConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up the binary sensors for each hub."""

    def entities(
        coordinator: OchnoCoordinator, hub_id: str, hub: Hub
    ) -> Iterator[BinarySensorEntity]:
        yield OchnoOnline(coordinator, hub_id)
        for port in range(1, port_count(hub) + 1):
            yield OchnoPortConnected(coordinator, hub_id, port)

    async_add_hub_entities(entry, async_add_entities, entities)


class OchnoOnline(OchnoEntity, BinarySensorEntity):
    """Whether the hub is connected to Ochno's cloud."""

    _attr_device_class = BinarySensorDeviceClass.CONNECTIVITY
    _attr_entity_category = EntityCategory.DIAGNOSTIC
    _attr_translation_key = "online"

    def __init__(self, coordinator: OchnoCoordinator, hub_id: str) -> None:
        """Initialize the sensor."""
        super().__init__(coordinator, hub_id, "online")

    @property
    @override
    def available(self) -> bool:
        """Return whether the hub is in the latest data.

        Unlike the hub's other entities, this stays available while the hub
        is offline: that is what it reports.
        """
        return self.coordinator.last_update_success and self.hub_id in self.coordinator.data

    @property
    @override
    def is_on(self) -> bool | None:
        """Return whether the hub is online."""
        return hub_online(self.hub)


class OchnoPortConnected(OchnoPortEntity, BinarySensorEntity):
    """Whether something is plugged into a port."""

    _attr_device_class = BinarySensorDeviceClass.PLUG
    _attr_translation_key = "port_connected"

    def __init__(self, coordinator: OchnoCoordinator, hub_id: str, port: int) -> None:
        """Initialize the sensor."""
        super().__init__(coordinator, hub_id, port, "connected")

    @property
    @override
    def is_on(self) -> bool | None:
        """Return whether something is plugged in."""
        return port_is_connected(self.hub, self.port)
