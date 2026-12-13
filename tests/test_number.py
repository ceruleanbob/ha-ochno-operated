"""Tests for the power reporting interval."""

from __future__ import annotations

from http import HTTPStatus
from typing import Any

from homeassistant.components.number import (
    ATTR_VALUE,
    DOMAIN as NUMBER_DOMAIN,
    SERVICE_SET_VALUE,
)
from homeassistant.const import ATTR_ENTITY_ID
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError, ServiceValidationError
import pytest
from pytest_homeassistant_custom_component.test_util.aiohttp import AiohttpClientMocker

from custom_components.ochno.const import HUBS_URL

from .conftest import HUB_URL, SetupIntegration

CONFIG_URL = f"{HUB_URL}/config"
ENTITY_ID = "number.charger_power_reporting_interval"

pytestmark = pytest.mark.usefixtures("mock_ochno")


def _sent_configs(aioclient_mock: AiohttpClientMocker) -> list[dict[str, Any]]:
    return [
        body
        for method, url, body, _ in aioclient_mock.mock_calls
        if method == "PUT" and str(url) == CONFIG_URL
    ]


async def _set(hass: HomeAssistant, value: float) -> None:
    await hass.services.async_call(
        NUMBER_DOMAIN,
        SERVICE_SET_VALUE,
        {ATTR_ENTITY_ID: ENTITY_ID, ATTR_VALUE: value},
        blocking=True,
    )


async def test_set_interval(
    hass: HomeAssistant,
    setup_integration: SetupIntegration,
    aioclient_mock: AiohttpClientMocker,
) -> None:
    """The new interval is sent with every other setting unchanged."""
    aioclient_mock.put(CONFIG_URL, json={})
    await setup_integration()
    state = hass.states.get(ENTITY_ID)
    assert float(state.state) == 600
    assert state.attributes["unit_of_measurement"] == "s"

    await _set(hass, 60)

    [config] = _sent_configs(aioclient_mock)
    assert config["powerinterval"] == 60
    assert config["enabledports"] == [True, True, True, True]
    assert config["powerbalancingmode"] == "fairshare"
    assert "t" not in config
    assert float(hass.states.get(ENTITY_ID).state) == 60


async def test_interval_and_port_change_both_kept(
    hass: HomeAssistant,
    setup_integration: SetupIntegration,
    aioclient_mock: AiohttpClientMocker,
) -> None:
    """Changing the interval after a port does not undo the port."""
    aioclient_mock.put(CONFIG_URL, json={})
    await setup_integration()

    await hass.services.async_call(
        "switch", "turn_off", {ATTR_ENTITY_ID: "switch.charger_port_4"}, blocking=True
    )
    await _set(hass, 120)

    _, second = _sent_configs(aioclient_mock)
    assert second["enabledports"] == [True, True, True, False]
    assert second["powerinterval"] == 120


async def test_out_of_range_is_refused(
    hass: HomeAssistant,
    setup_integration: SetupIntegration,
    aioclient_mock: AiohttpClientMocker,
) -> None:
    """Values outside 60 to 3600 s never reach Ochno."""
    await setup_integration()
    with pytest.raises(ServiceValidationError):
        await _set(hass, 10)
    assert _sent_configs(aioclient_mock) == []


async def test_refused_change_reports_an_error(
    hass: HomeAssistant,
    setup_integration: SetupIntegration,
    aioclient_mock: AiohttpClientMocker,
) -> None:
    """If Ochno refuses, the user sees an error and the value does not move."""
    aioclient_mock.put(CONFIG_URL, status=HTTPStatus.BAD_REQUEST)
    await setup_integration()

    with pytest.raises(HomeAssistantError, match="did not accept"):
        await _set(hass, 60)
    assert float(hass.states.get(ENTITY_ID).state) == 600


async def test_no_entity_without_the_setting(
    hass: HomeAssistant,
    setup_integration: SetupIntegration,
    aioclient_mock: AiohttpClientMocker,
    hubs: list[dict[str, Any]],
    hub: dict[str, Any],
) -> None:
    """A hub that does not report the setting gets no entity for it."""
    del hub["data"]["config"]["powerinterval"]
    aioclient_mock.clear_requests()
    aioclient_mock.get(HUBS_URL, json=hubs)
    aioclient_mock.get(HUB_URL, json=hub)
    await setup_integration()
    assert hass.states.get(ENTITY_ID) is None
