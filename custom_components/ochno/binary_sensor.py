"""Binary sensors for Ochno hubs: online, and whether each port is in use."""

from __future__ import annotations

from homeassistant.components.binary_sensor import (
    BinarySensorDeviceClass,
    BinarySensorEntity,
)
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import OchnoConfigEntry
from .coordinator import OchnoCoordinator
from .entity import OchnoEntity, OchnoPortEntity
from .parsing import hub_data, port_count, port_is_connected


async def async_setup_entry(
    hass: HomeAssistant,
    entry: OchnoConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    coordinator = entry.runtime_data
    entities: list[BinarySensorEntity] = []
    for hub_id, hub in coordinator.data.items():
        entities.append(OchnoOnline(coordinator, hub_id))
        entities.extend(
            OchnoPortConnected(coordinator, hub_id, port) for port in range(1, port_count(hub) + 1)
        )
    async_add_entities(entities)


class OchnoOnline(OchnoEntity, BinarySensorEntity):
    """Whether the hub is connected to Ochno's cloud."""

    _attr_device_class = BinarySensorDeviceClass.CONNECTIVITY
    _attr_entity_category = EntityCategory.DIAGNOSTIC
    _attr_translation_key = "online"

    def __init__(self, coordinator: OchnoCoordinator, hub_id: str) -> None:
        super().__init__(coordinator, hub_id, "online")

    @property
    def is_on(self) -> bool | None:
        presence = hub_data(self.hub).get("presence")
        return None if presence is None else bool(presence)


class OchnoPortConnected(OchnoPortEntity, BinarySensorEntity):
    _attr_device_class = BinarySensorDeviceClass.PLUG
    _attr_translation_key = "port_connected"

    def __init__(self, coordinator: OchnoCoordinator, hub_id: str, port: int) -> None:
        super().__init__(coordinator, hub_id, port, "connected")

    @property
    def is_on(self) -> bool | None:
        return port_is_connected(self.hub, self.port)
