"""Shared fixtures for the Ochno Operated tests."""

from __future__ import annotations

from collections.abc import Callable, Coroutine
import json
from pathlib import Path
import time
from typing import Any

from homeassistant.components.application_credentials import (
    ClientCredential,
    async_import_client_credential,
)
from homeassistant.core import HomeAssistant
from homeassistant.setup import async_setup_component
import pytest
from pytest_homeassistant_custom_component.common import MockConfigEntry
from pytest_homeassistant_custom_component.syrupy import HomeAssistantSnapshotExtension
from pytest_homeassistant_custom_component.test_util.aiohttp import AiohttpClientMocker
from syrupy.assertion import SnapshotAssertion

from custom_components.ochno.const import DOMAIN, HUBS_URL

CLIENT_ID = "test-client-id"
CLIENT_SECRET = "test-client-secret"
USER_ID = "user-1"
HUB_ID = "hub-1"
HUB_URL = f"{HUBS_URL}/{HUB_ID}"

FIXTURES = Path(__file__).parent / "fixtures"


def load_json(name: str) -> Any:
    """Load a JSON fixture."""
    return json.loads((FIXTURES / name).read_text())


@pytest.fixture(autouse=True)
def auto_enable_custom_integrations(enable_custom_integrations: None) -> None:
    """Let Home Assistant load the integration from custom_components."""


@pytest.fixture
def snapshot(snapshot: SnapshotAssertion) -> SnapshotAssertion:
    """Return a snapshot assertion that uses Home Assistant's format.

    Both syrupy and Home Assistant's test plugin define this fixture, and
    which wins depends on install order; defining it here settles it.
    """
    return snapshot.use_extension(HomeAssistantSnapshotExtension)


@pytest.fixture
def hubs() -> list[dict[str, Any]]:
    """Return the hub list Ochno sends."""
    return load_json("hubs.json")


@pytest.fixture
def hub() -> dict[str, Any]:
    """One hub with its details, as Ochno returns it."""
    return load_json("hub.json")


@pytest.fixture
async def setup_credentials(hass: HomeAssistant) -> None:
    """Store an Ochno client ID and secret in Home Assistant."""
    assert await async_setup_component(hass, "application_credentials", {})
    await async_import_client_credential(
        hass, DOMAIN, ClientCredential(CLIENT_ID, CLIENT_SECRET), DOMAIN
    )


@pytest.fixture
def expires_at() -> float:
    """When the stored access token expires."""
    return time.time() + 3600


@pytest.fixture
def config_entry(expires_at: float) -> MockConfigEntry:
    """Return a set-up Ochno account."""
    return MockConfigEntry(
        domain=DOMAIN,
        title="Ochno Operated",
        unique_id=USER_ID,
        data={
            "auth_implementation": DOMAIN,
            "token": {
                "access_token": "stored-access-token",
                "refresh_token": "stored-refresh-token",
                "token_type": "Bearer",
                "expires_in": 3600,
                "expires_at": expires_at,
            },
        },
    )


@pytest.fixture
def mock_ochno(
    aioclient_mock: AiohttpClientMocker,
    hubs: list[dict[str, Any]],
    hub: dict[str, Any],
) -> AiohttpClientMocker:
    """Answer the hub requests the integration makes."""
    aioclient_mock.get(HUBS_URL, json=hubs)
    aioclient_mock.get(HUB_URL, json=hub)
    return aioclient_mock


type SetupIntegration = Callable[[], Coroutine[Any, Any, MockConfigEntry]]


@pytest.fixture
def setup_integration(
    hass: HomeAssistant,
    setup_credentials: None,
    config_entry: MockConfigEntry,
) -> SetupIntegration:
    """Set up the integration with the mocked responses registered so far."""

    async def _setup() -> MockConfigEntry:
        config_entry.add_to_hass(hass)
        await hass.config_entries.async_setup(config_entry.entry_id)
        await hass.async_block_till_done()
        return config_entry

    return _setup
