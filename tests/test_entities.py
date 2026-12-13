"""Tests for the sensors and binary sensors."""

from __future__ import annotations

from typing import Any
from unittest.mock import patch

from homeassistant.const import STATE_OFF, STATE_ON, STATE_UNAVAILABLE, STATE_UNKNOWN, Platform
from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er
import pytest
from pytest_homeassistant_custom_component.common import snapshot_platform
from pytest_homeassistant_custom_component.test_util.aiohttp import AiohttpClientMocker
from syrupy.assertion import SnapshotAssertion

from custom_components.ochno.const import HUBS_URL

from .conftest import HUB_ID, HUB_URL, SetupIntegration

pytestmark = pytest.mark.usefixtures("mock_ochno")


def _state(hass: HomeAssistant, entity_id: str) -> str:
    state = hass.states.get(entity_id)
    assert state is not None, f"{entity_id} does not exist"
    return state.state


async def test_hub_entities(hass: HomeAssistant, setup_integration: SetupIntegration) -> None:
    """Hub-wide entities reflect Ochno's data."""
    await setup_integration()
    assert _state(hass, "binary_sensor.charger_online") == STATE_ON
    assert _state(hass, "sensor.charger_over_temperature_protection") == "normal"


async def test_charging_port(hass: HomeAssistant, setup_integration: SetupIntegration) -> None:
    """A charging port reports power in W, voltage in V and current in A."""
    await setup_integration()
    assert _state(hass, "binary_sensor.charger_port_1_connected") == STATE_ON
    assert float(_state(hass, "sensor.charger_port_1_power")) == 17.03
    assert float(_state(hass, "sensor.charger_port_1_voltage")) == 9.208
    assert float(_state(hass, "sensor.charger_port_1_current")) == 1.85
    assert float(_state(hass, "sensor.charger_port_1_allocated_power")) == 27
    assert _state(hass, "sensor.charger_port_1_charging_mode") == "SPR"

    power = hass.states.get("sensor.charger_port_1_power")
    assert power.attributes["unit_of_measurement"] == "W"
    assert power.attributes["requested_voltage"] == 9.0
    assert power.attributes["requested_current"] == 3.0
    assert power.attributes["requested_power"] == 27.0
    # Only the power sensor carries the request.
    assert "requested_power" not in hass.states.get("sensor.charger_port_1_voltage").attributes


async def test_null_allocated_power_reads_zero(
    hass: HomeAssistant, setup_integration: SetupIntegration
) -> None:
    """Ochno's null allocation is shown as 0 W, as its console does."""
    await setup_integration()
    assert float(_state(hass, "sensor.charger_port_3_allocated_power")) == 0
    assert float(_state(hass, "sensor.charger_port_3_power")) == 20.03


async def test_empty_port(hass: HomeAssistant, setup_integration: SetupIntegration) -> None:
    """An empty port reads 0 and has no charging mode."""
    await setup_integration()
    assert _state(hass, "binary_sensor.charger_port_4_connected") == STATE_OFF
    assert float(_state(hass, "sensor.charger_port_4_power")) == 0
    assert float(_state(hass, "sensor.charger_port_4_voltage")) == 0
    assert float(_state(hass, "sensor.charger_port_4_allocated_power")) == 0
    assert _state(hass, "sensor.charger_port_4_charging_mode") == STATE_UNKNOWN


async def test_unique_ids_are_stable(
    hass: HomeAssistant,
    setup_integration: SetupIntegration,
    entity_registry: er.EntityRegistry,
) -> None:
    """Unique ids match earlier versions, so existing entities carry on."""
    await setup_integration()
    expected = {
        "binary_sensor.charger_online": f"{HUB_ID}_online",
        "binary_sensor.charger_port_2_connected": f"{HUB_ID}_port2_connected",
        "sensor.charger_port_2_allocated_power": f"{HUB_ID}_port2_allocated_power",
        "sensor.charger_over_temperature_protection": f"{HUB_ID}_otp",
        "switch.charger_port_2": f"{HUB_ID}_port2_enabled",
    }
    for entity_id, unique_id in expected.items():
        assert entity_registry.async_get(entity_id).unique_id == unique_id


async def test_entity_count(
    hass: HomeAssistant,
    setup_integration: SetupIntegration,
    entity_registry: er.EntityRegistry,
) -> None:
    """One online sensor, one protection sensor, and 7 entities per port."""
    entry = await setup_integration()
    entities = er.async_entries_for_config_entry(entity_registry, entry.entry_id)
    assert len(entities) == 2 + 4 * 7


async def test_offline_hub(
    hass: HomeAssistant,
    setup_integration: SetupIntegration,
    aioclient_mock: AiohttpClientMocker,
    hubs: list[dict[str, Any]],
    hub: dict[str, Any],
) -> None:
    """While the hub is offline its readings are unavailable, not stale."""
    hub["data"]["presence"] = False
    aioclient_mock.clear_requests()
    aioclient_mock.get(HUBS_URL, json=hubs)
    aioclient_mock.get(HUB_URL, json=hub)
    await setup_integration()

    assert _state(hass, "binary_sensor.charger_online") == STATE_OFF
    assert _state(hass, "sensor.charger_port_1_power") == STATE_UNAVAILABLE
    assert _state(hass, "binary_sensor.charger_port_1_connected") == STATE_UNAVAILABLE
    assert _state(hass, "switch.charger_port_1") == STATE_UNAVAILABLE


@pytest.mark.parametrize("platform", [Platform.BINARY_SENSOR, Platform.SENSOR, Platform.SWITCH])
async def test_snapshots(
    hass: HomeAssistant,
    setup_integration: SetupIntegration,
    entity_registry: er.EntityRegistry,
    snapshot: SnapshotAssertion,
    platform: Platform,
) -> None:
    """Every entity's registry entry and state match the saved snapshot."""
    with patch("custom_components.ochno.PLATFORMS", [platform]):
        entry = await setup_integration()
    await snapshot_platform(hass, entity_registry, snapshot, entry.entry_id)
