"""Tests for the port switches."""

from __future__ import annotations

from http import HTTPStatus
from typing import Any

from homeassistant.components.switch import (
    DOMAIN as SWITCH_DOMAIN,
    SERVICE_TURN_OFF,
    SERVICE_TURN_ON,
)
from homeassistant.const import ATTR_ENTITY_ID, STATE_OFF, STATE_ON
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
import pytest
from pytest_homeassistant_custom_component.test_util.aiohttp import AiohttpClientMocker

from custom_components.ochno.const import HUBS_URL

from .conftest import HUB_URL, SetupIntegration

CONFIG_URL = f"{HUB_URL}/config"

pytestmark = pytest.mark.usefixtures("mock_ochno")


def _sent_configs(aioclient_mock: AiohttpClientMocker) -> list[dict[str, Any]]:
    """Return the bodies of the settings changes sent to Ochno, in order."""
    return [
        body
        for method, url, body, _ in aioclient_mock.mock_calls
        if method == "PUT" and str(url) == CONFIG_URL
    ]


async def _switch(hass: HomeAssistant, service: str, entity_id: str) -> None:
    await hass.services.async_call(
        SWITCH_DOMAIN, service, {ATTR_ENTITY_ID: entity_id}, blocking=True
    )


async def test_turn_off_sends_whole_config(
    hass: HomeAssistant,
    setup_integration: SetupIntegration,
    aioclient_mock: AiohttpClientMocker,
) -> None:
    """Turning a port off sends every setting, with only that port changed."""
    aioclient_mock.put(CONFIG_URL, json={})
    await setup_integration()
    assert hass.states.get("switch.charger_port_2").state == STATE_ON

    await _switch(hass, SERVICE_TURN_OFF, "switch.charger_port_2")

    [config] = _sent_configs(aioclient_mock)
    assert config["enabledports"] == [True, False, True, True]
    assert config["powerbalancingmode"] == "fairshare"
    assert config["chargingprotocols"] == {"SPR": True, "EPR": True, "PPS": True, "LQC": True}
    assert "t" not in config
    assert "certprovisioned" not in config
    # Shown at once, without waiting for the next poll.
    assert hass.states.get("switch.charger_port_2").state == STATE_OFF


async def test_second_change_keeps_the_first(
    hass: HomeAssistant,
    setup_integration: SetupIntegration,
    aioclient_mock: AiohttpClientMocker,
) -> None:
    """Two changes before the next poll do not undo each other."""
    aioclient_mock.put(CONFIG_URL, json={})
    await setup_integration()

    await _switch(hass, SERVICE_TURN_OFF, "switch.charger_port_1")
    await _switch(hass, SERVICE_TURN_OFF, "switch.charger_port_3")

    first, second = _sent_configs(aioclient_mock)
    assert first["enabledports"] == [False, True, True, True]
    assert second["enabledports"] == [False, True, False, True]


async def test_turn_on(
    hass: HomeAssistant,
    setup_integration: SetupIntegration,
    aioclient_mock: AiohttpClientMocker,
    hubs: list[dict[str, Any]],
    hub: dict[str, Any],
) -> None:
    """Turning a port on sets it to true."""
    hub["data"]["config"]["enabledports"] = [True, True, True, False]
    aioclient_mock.clear_requests()
    aioclient_mock.get(HUBS_URL, json=hubs)
    aioclient_mock.get(HUB_URL, json=hub)
    aioclient_mock.put(CONFIG_URL, json={})
    await setup_integration()
    assert hass.states.get("switch.charger_port_4").state == STATE_OFF

    await _switch(hass, SERVICE_TURN_ON, "switch.charger_port_4")

    [config] = _sent_configs(aioclient_mock)
    assert config["enabledports"] == [True, True, True, True]
    assert hass.states.get("switch.charger_port_4").state == STATE_ON


async def test_refused_change_reports_an_error(
    hass: HomeAssistant,
    setup_integration: SetupIntegration,
    aioclient_mock: AiohttpClientMocker,
) -> None:
    """If Ochno refuses, the user sees an error and the switch does not move."""
    aioclient_mock.put(CONFIG_URL, status=HTTPStatus.BAD_REQUEST)
    await setup_integration()

    with pytest.raises(HomeAssistantError, match="did not accept"):
        await _switch(hass, SERVICE_TURN_OFF, "switch.charger_port_2")

    assert hass.states.get("switch.charger_port_2").state == STATE_ON
