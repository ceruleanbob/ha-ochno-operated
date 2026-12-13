"""How often an Ochno hub reports its power readings to Ochno."""

from __future__ import annotations

from homeassistant.components.number import NumberDeviceClass, NumberEntity, NumberMode
from homeassistant.const import EntityCategory, UnitOfTime
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import OchnoConfigEntry
from .coordinator import OchnoCoordinator
from .entity import OchnoEntity
from .parsing import editable_config, hub_config, to_float


async def async_setup_entry(
    hass: HomeAssistant,
    entry: OchnoConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    coordinator = entry.runtime_data
    async_add_entities(
        OchnoPowerInterval(coordinator, hub_id)
        for hub_id, hub in coordinator.data.items()
        if "powerinterval" in hub_config(hub)
    )


class OchnoPowerInterval(OchnoEntity, NumberEntity):
    """The hub's "powerinterval" setting: seconds between power reports.

    The power, voltage and current sensors are only as fresh as this. The
    integration polls Ochno every 60 s, so shorter would not show sooner.
    """

    _attr_entity_category = EntityCategory.CONFIG
    _attr_translation_key = "power_interval"
    _attr_device_class = NumberDeviceClass.DURATION
    _attr_native_unit_of_measurement = UnitOfTime.SECONDS
    _attr_native_min_value = 60
    _attr_native_max_value = 3600
    _attr_native_step = 60
    _attr_mode = NumberMode.BOX

    def __init__(self, coordinator: OchnoCoordinator, hub_id: str) -> None:
        super().__init__(coordinator, hub_id, "power_interval")

    @property
    def native_value(self) -> float | None:
        return to_float(hub_config(self.hub).get("powerinterval"))

    async def async_set_native_value(self, value: float) -> None:
        await self._async_send_config(
            lambda hub: editable_config(hub) | {"powerinterval": int(value)}
        )
