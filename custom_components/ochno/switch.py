"""Switches that turn an Ochno hub's ports on and off."""

from __future__ import annotations

from typing import Any

from aiohttp import ClientError
from homeassistant.components.switch import SwitchEntity
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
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
        await self._async_set_enabled(True)

    async def async_turn_off(self, **kwargs: Any) -> None:
        await self._async_set_enabled(False)

    async def _async_set_enabled(self, enabled: bool) -> None:
        # The whole config is sent, so build it inside the lock: a change to
        # another port a moment ago must be included, not undone.
        async with self.coordinator.config_lock(self.hub_id):
            try:
                config = config_with_port(self.hub, self.port, enabled)
                await self.coordinator.api.async_put_hub_config(self.hub_id, config)
            except ValueError as err:
                raise HomeAssistantError(str(err)) from err
            except (ClientError, TimeoutError) as err:
                raise HomeAssistantError(f"Ochno did not accept the change: {err}") from err
            self.coordinator.async_set_hub_config(self.hub_id, config)
