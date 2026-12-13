"""Base entities for Ochno hubs and their ports."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from aiohttp import ClientError
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.device_registry import CONNECTION_NETWORK_MAC, DeviceInfo
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import BASE_URL, DOMAIN
from .coordinator import OchnoCoordinator
from .parsing import format_mac, hub_data


class OchnoEntity(CoordinatorEntity[OchnoCoordinator]):
    """An entity of one Ochno hub."""

    _attr_has_entity_name = True

    def __init__(self, coordinator: OchnoCoordinator, hub_id: str, key: str) -> None:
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
    def hub(self) -> dict[str, Any]:
        return (self.coordinator.data or {}).get(self.hub_id, {})

    @property
    def available(self) -> bool:
        return super().available and self.hub_id in (self.coordinator.data or {})

    async def _async_send_config(self, build: Callable[[dict[str, Any]], dict[str, Any]]) -> None:
        try:
            await self.coordinator.async_send_hub_config(self.hub_id, build)
        except ValueError as err:
            raise HomeAssistantError(str(err)) from err
        except (ClientError, TimeoutError) as err:
            raise HomeAssistantError(f"Ochno did not accept the change: {err}") from err


class OchnoPortEntity(OchnoEntity):
    """An entity of one port of an Ochno hub. Ports count from 1."""

    def __init__(self, coordinator: OchnoCoordinator, hub_id: str, port: int, key: str) -> None:
        super().__init__(coordinator, hub_id, f"port{port}_{key}")
        self.port = port
        self._attr_translation_placeholders = {"port": str(port)}
