"""Sensors for Ochno hubs: per-port charging figures and temperature protection."""

from __future__ import annotations

from collections.abc import Callable, Iterator
from dataclasses import dataclass
from typing import Any, override

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorEntityDescription,
    SensorStateClass,
)
from homeassistant.const import (
    EntityCategory,
    UnitOfElectricCurrent,
    UnitOfElectricPotential,
    UnitOfPower,
)
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .coordinator import OchnoConfigEntry, OchnoCoordinator
from .entity import Hub, OchnoEntity, OchnoPortEntity, async_add_hub_entities
from .parsing import (
    allocated_power,
    from_milli,
    hub_state,
    port_charging,
    port_count,
    port_is_connected,
    requested_power,
    to_float,
)

# Values come from the coordinator, so there is nothing to limit.
PARALLEL_UPDATES = 0


@dataclass(frozen=True, kw_only=True)
class OchnoPortSensorDescription(SensorEntityDescription):
    """Reads one value from a port's charging details."""

    value_fn: Callable[[dict[str, Any]], Any]
    attributes_fn: Callable[[dict[str, Any]], dict[str, Any]] | None = None
    # Reported while nothing is plugged in; None shows as unknown.
    empty_value: Any = 0


PORT_SENSORS: tuple[OchnoPortSensorDescription, ...] = (
    OchnoPortSensorDescription(
        key="power",
        translation_key="port_power",
        device_class=SensorDeviceClass.POWER,
        state_class=SensorStateClass.MEASUREMENT,
        native_unit_of_measurement=UnitOfPower.WATT,
        suggested_display_precision=1,
        value_fn=lambda charging: to_float(charging.get("measuredpower")),
        attributes_fn=requested_power,
    ),
    OchnoPortSensorDescription(
        key="voltage",
        translation_key="port_voltage",
        device_class=SensorDeviceClass.VOLTAGE,
        state_class=SensorStateClass.MEASUREMENT,
        native_unit_of_measurement=UnitOfElectricPotential.VOLT,
        suggested_display_precision=2,
        value_fn=lambda charging: from_milli(charging.get("measuredvoltage")),
    ),
    OchnoPortSensorDescription(
        key="current",
        translation_key="port_current",
        device_class=SensorDeviceClass.CURRENT,
        state_class=SensorStateClass.MEASUREMENT,
        native_unit_of_measurement=UnitOfElectricCurrent.AMPERE,
        suggested_display_precision=2,
        value_fn=lambda charging: from_milli(charging.get("measuredcurrent")),
    ),
    OchnoPortSensorDescription(
        key="allocated_power",
        translation_key="port_allocated_power",
        device_class=SensorDeviceClass.POWER,
        state_class=SensorStateClass.MEASUREMENT,
        native_unit_of_measurement=UnitOfPower.WATT,
        value_fn=allocated_power,
    ),
    OchnoPortSensorDescription(
        key="charging_mode",
        translation_key="port_charging_mode",
        entity_category=EntityCategory.DIAGNOSTIC,
        value_fn=lambda charging: charging.get("mode"),
        empty_value=None,
    ),
)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: OchnoConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up the sensors for each hub."""

    def entities(coordinator: OchnoCoordinator, hub_id: str, hub: Hub) -> Iterator[SensorEntity]:
        for port in range(1, port_count(hub) + 1):
            for description in PORT_SENSORS:
                yield OchnoPortSensor(coordinator, hub_id, port, description)
        if "otp" in hub_state(hub):
            yield OchnoTemperatureProtection(coordinator, hub_id)

    async_add_hub_entities(entry, async_add_entities, entities)


class OchnoPortSensor(OchnoPortEntity, SensorEntity):
    """One charging figure of a port."""

    entity_description: OchnoPortSensorDescription

    def __init__(
        self,
        coordinator: OchnoCoordinator,
        hub_id: str,
        port: int,
        description: OchnoPortSensorDescription,
    ) -> None:
        """Initialize the sensor."""
        super().__init__(coordinator, hub_id, port, description.key)
        self.entity_description = description

    @property
    @override
    def native_value(self) -> Any:
        """Return the value, or the empty value while nothing is plugged in."""
        if port_is_connected(self.hub, self.port) is False:
            return self.entity_description.empty_value
        charging = port_charging(self.hub, self.port)
        return self.entity_description.value_fn(charging) if charging else None

    @property
    @override
    def extra_state_attributes(self) -> dict[str, Any] | None:
        """Return what the plugged-in device requested, for the power sensor."""
        if self.entity_description.attributes_fn is None:
            return None
        return self.entity_description.attributes_fn(port_charging(self.hub, self.port))


class OchnoTemperatureProtection(OchnoEntity, SensorEntity):
    """The hub's over-temperature protection state, such as "normal"."""

    _attr_entity_category = EntityCategory.DIAGNOSTIC
    _attr_translation_key = "over_temperature_protection"

    def __init__(self, coordinator: OchnoCoordinator, hub_id: str) -> None:
        """Initialize the sensor."""
        super().__init__(coordinator, hub_id, "otp")

    @property
    @override
    def native_value(self) -> str | None:
        """Return the protection state."""
        return hub_state(self.hub).get("otp")
