"""Tests for setting up and refreshing the integration."""

from __future__ import annotations

import copy
from datetime import timedelta
from http import HTTPStatus
import time
from typing import Any

from freezegun.api import FrozenDateTimeFactory
from homeassistant.config_entries import SOURCE_REAUTH, ConfigEntryState
from homeassistant.core import HomeAssistant
from homeassistant.helpers import device_registry as dr
import pytest
from pytest_homeassistant_custom_component.common import async_fire_time_changed
from pytest_homeassistant_custom_component.test_util.aiohttp import AiohttpClientMocker

from custom_components.ochno.const import DOMAIN, HUBS_URL, OAUTH2_TOKEN

from .conftest import HUB_ID, HUB_URL, SetupIntegration


@pytest.mark.usefixtures("mock_ochno")
async def test_setup_and_unload(
    hass: HomeAssistant,
    setup_integration: SetupIntegration,
    device_registry: dr.DeviceRegistry,
) -> None:
    """The hub becomes a device, and the entry unloads cleanly."""
    entry = await setup_integration()
    assert entry.state is ConfigEntryState.LOADED

    device = device_registry.async_get_device_by_identifier((DOMAIN, HUB_ID), entry.entry_id)
    assert device is not None
    assert device.name == "Charger"
    assert device.manufacturer == "Ochno"
    assert device.model == "O-PH-4"
    assert device.serial_number == "10000000000000001"
    assert device.sw_version == "1.0.0"
    assert (dr.CONNECTION_NETWORK_MAC, "02:00:00:00:aa:01") in device.connections

    assert await hass.config_entries.async_unload(entry.entry_id)
    await hass.async_block_till_done()
    assert entry.state is ConfigEntryState.NOT_LOADED


@pytest.mark.parametrize("expires_at", [time.time() - 60])
async def test_expired_sign_in_asks_to_sign_in_again(
    hass: HomeAssistant,
    setup_integration: SetupIntegration,
    aioclient_mock: AiohttpClientMocker,
) -> None:
    """Ochno refusing the token refresh starts a re-authentication."""
    aioclient_mock.post(
        OAUTH2_TOKEN,
        status=HTTPStatus.BAD_REQUEST,
        json={"error": "invalid_grant"},
    )
    entry = await setup_integration()

    assert entry.state is ConfigEntryState.SETUP_ERROR
    flows = hass.config_entries.flow.async_progress()
    assert [flow["context"]["source"] for flow in flows] == [SOURCE_REAUTH]


@pytest.mark.parametrize("expires_at", [time.time() - 60])
async def test_refreshed_token_is_stored(
    hass: HomeAssistant,
    setup_integration: SetupIntegration,
    mock_ochno: AiohttpClientMocker,
) -> None:
    """A refreshed Ochno token is normalised and saved; the old refresh token is kept."""
    mock_ochno.post(
        OAUTH2_TOKEN,
        json={"data": {"accessToken": "new-access", "accessTokenExpiresAt": time.time() + 1800}},
    )
    entry = await setup_integration()

    assert entry.state is ConfigEntryState.LOADED
    token = entry.data["token"]
    assert token["access_token"] == "new-access"
    assert token["refresh_token"] == "stored-refresh-token"
    assert 1700 < token["expires_in"] <= 1800

    # The secret was sent as a form field, never in the URL.
    _, url, form, _ = next(c for c in mock_ochno.mock_calls if c[0] == "POST")
    assert str(url) == OAUTH2_TOKEN
    assert form["client_secret"] == "test-client-secret"
    assert form["grant_type"] == "refresh_token"


async def test_ochno_unreachable_retries_setup(
    hass: HomeAssistant,
    setup_integration: SetupIntegration,
    aioclient_mock: AiohttpClientMocker,
) -> None:
    """A server error at start-up means "try again later"."""
    aioclient_mock.get(HUBS_URL, status=HTTPStatus.INTERNAL_SERVER_ERROR)
    entry = await setup_integration()
    assert entry.state is ConfigEntryState.SETUP_RETRY


@pytest.mark.usefixtures("mock_ochno")
async def test_api_refusal_while_running_asks_to_sign_in_again(
    hass: HomeAssistant,
    setup_integration: SetupIntegration,
    aioclient_mock: AiohttpClientMocker,
    freezer: FrozenDateTimeFactory,
) -> None:
    """A 401 from the API on a later poll starts a re-authentication."""
    entry = await setup_integration()
    assert entry.state is ConfigEntryState.LOADED

    aioclient_mock.clear_requests()
    aioclient_mock.get(HUBS_URL, status=HTTPStatus.UNAUTHORIZED)
    aioclient_mock.get(HUB_URL, status=HTTPStatus.UNAUTHORIZED)
    freezer.tick(timedelta(seconds=61))
    async_fire_time_changed(hass)
    await hass.async_block_till_done()

    flows = hass.config_entries.flow.async_progress()
    assert [flow["context"]["source"] for flow in flows] == [SOURCE_REAUTH]


@pytest.mark.usefixtures("mock_ochno")
async def test_entities_unavailable_when_ochno_fails(
    hass: HomeAssistant,
    setup_integration: SetupIntegration,
    aioclient_mock: AiohttpClientMocker,
    freezer: FrozenDateTimeFactory,
) -> None:
    """A failed poll marks the entities unavailable until Ochno answers again."""
    await setup_integration()
    assert hass.states.get("binary_sensor.charger_online").state == "on"

    aioclient_mock.clear_requests()
    aioclient_mock.get(HUBS_URL, status=HTTPStatus.BAD_GATEWAY)
    freezer.tick(timedelta(seconds=61))
    async_fire_time_changed(hass)
    await hass.async_block_till_done()

    assert hass.states.get("binary_sensor.charger_online").state == "unavailable"


async def test_hubs_added_and_removed_without_reload(
    hass: HomeAssistant,
    setup_integration: SetupIntegration,
    aioclient_mock: AiohttpClientMocker,
    freezer: FrozenDateTimeFactory,
    device_registry: dr.DeviceRegistry,
    hubs: list[dict[str, Any]],
    hub: dict[str, Any],
) -> None:
    """A hub added to the account appears; a removed one goes, with its device."""
    aioclient_mock.get(HUBS_URL, json=hubs)
    aioclient_mock.get(HUB_URL, json=hub)
    entry = await setup_integration()

    # A different hub: its own id, name and network addresses.
    second = copy.deepcopy(hub) | {"id": "hub-2", "name": "Desk"}
    second["data"] |= {"ethernetmac": "02000000BB01", "wifimac": "02000000BB02"}
    aioclient_mock.clear_requests()
    aioclient_mock.get(HUBS_URL, json=[*hubs, {"id": "hub-2", "name": "Desk"}])
    aioclient_mock.get(HUB_URL, json=hub)
    aioclient_mock.get(f"{HUBS_URL}/hub-2", json=second)
    freezer.tick(timedelta(seconds=61))
    async_fire_time_changed(hass)
    await hass.async_block_till_done()

    assert hass.states.get("sensor.desk_port_1_power") is not None
    assert device_registry.async_get_device_by_identifier((DOMAIN, "hub-2"), entry.entry_id)

    aioclient_mock.clear_requests()
    aioclient_mock.get(HUBS_URL, json=hubs)
    aioclient_mock.get(HUB_URL, json=hub)
    freezer.tick(timedelta(seconds=61))
    async_fire_time_changed(hass)
    await hass.async_block_till_done()

    assert device_registry.async_get_device_by_identifier((DOMAIN, "hub-2"), entry.entry_id) is None
    assert hass.states.get("sensor.desk_port_1_power") is None
    assert device_registry.async_get_device_by_identifier((DOMAIN, HUB_ID), entry.entry_id)
