"""Base entities for Ochno hubs and their ports."""

from __future__ import annotations

from collections.abc import Callable, Iterable
from typing import Any, override

from aiohttp import ClientError
from homeassistant.core import callback
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.device_registry import CONNECTION_NETWORK_MAC, DeviceInfo
from homeassistant.helpers.entity import Entity
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import BASE_URL, DOMAIN
from .coordinator import OchnoConfigEntry, OchnoCoordinator
from .parsing import format_mac, hub_data, hub_online

type Hub = dict[str, Any]


@callback
def async_add_hub_entities(
    entry: OchnoConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
    entities_for_hub: Callable[[OchnoCoordinator, str, Hub], Iterable[Entity]],
) -> None:
    """Add a platform's entities for each hub, now and whenever a hub is added."""
    coordinator = entry.runtime_data
    added: set[str] = set()

    @callback
    def _add_new_hubs() -> None:
        # Forget removed hubs, so their entities come back if they return.
        added.intersection_update(coordinator.data)
        new = coordinator.data.keys() - added
        if not new:
            return
        added.update(new)
        async_add_entities(
            entity
            for hub_id in new
            for entity in entities_for_hub(coordinator, hub_id, coordinator.data[hub_id])
        )

    _add_new_hubs()
    entry.async_on_unload(coordinator.async_add_listener(_add_new_hubs))


class OchnoEntity(CoordinatorEntity[OchnoCoordinator]):
    """An entity of one Ochno hub."""

    _attr_has_entity_name = True

    def __init__(self, coordinator: OchnoCoordinator, hub_id: str, key: str) -> None:
        """Initialize the entity; key makes its unique id within the hub."""
        super().__init__(coordinator)
        self.hub_id = hub_id
        self._attr_unique_id = f"{hub_id}_{key}"

        hub = self.hub
        data = hub_data(hub)
        macs = {format_mac(data.get(field)) for field in ("ethernetmac", "wifimac")}
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, hub_id)},
            connections={(CONNECTION_NETWORK_MAC, mac) for mac in macs if mac},
            manufacturer="Ochno",
            model=data.get("product"),
            name=hub.get("name") or data.get("product") or "Ochno hub",
            serial_number=data.get("customid") or hub.get("serialNumber"),
            sw_version=data.get("firmware"),
            hw_version=data.get("hardwareversion"),
            configuration_url=BASE_URL,
        )

    @property
    def hub(self) -> Hub:
        """Return the latest data for this hub."""
        return (self.coordinator.data or {}).get(self.hub_id, {})

    @property
    @override
    def available(self) -> bool:
        """Return whether the hub is in the latest data and online.

        While the hub is offline its readings are out of date, so they are
        shown as unavailable rather than as current.
        """
        return (
            super().available
            and self.hub_id in (self.coordinator.data or {})
            and hub_online(self.hub) is not False
        )

    async def _async_send_config(self, build: Callable[[Hub], Hub]) -> None:
        """Send the hub a config built from its latest data."""
        try:
            await self.coordinator.async_send_hub_config(self.hub_id, build)
        except ValueError as err:
            raise HomeAssistantError(
                translation_domain=DOMAIN, translation_key="setting_not_reported"
            ) from err
        except (ClientError, TimeoutError) as err:
            raise HomeAssistantError(
                translation_domain=DOMAIN,
                translation_key="change_rejected",
                translation_placeholders={"error": str(err)},
            ) from err


class OchnoPortEntity(OchnoEntity):
    """An entity of one port of an Ochno hub. Ports count from 1."""

    def __init__(self, coordinator: OchnoCoordinator, hub_id: str, port: int, key: str) -> None:
        """Initialize the entity for a port."""
        super().__init__(coordinator, hub_id, f"port{port}_{key}")
        self.port = port
        self._attr_translation_placeholders = {"port": str(port)}
