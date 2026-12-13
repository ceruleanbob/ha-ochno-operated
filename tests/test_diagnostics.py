"""Tests for the diagnostics download."""

from __future__ import annotations

import json

from homeassistant.core import HomeAssistant
import pytest
from pytest_homeassistant_custom_component.components.diagnostics import (
    get_diagnostics_for_config_entry,
)
from pytest_homeassistant_custom_component.typing import ClientSessionGenerator

from .conftest import HUB_ID, SetupIntegration


@pytest.mark.usefixtures("mock_ochno")
async def test_diagnostics_hide_identifying_data(
    hass: HomeAssistant,
    hass_client: ClientSessionGenerator,
    setup_integration: SetupIntegration,
) -> None:
    """Hub settings and readings are included; tokens, ids and addresses are not."""
    entry = await setup_integration()
    diagnostics = await get_diagnostics_for_config_entry(hass, hass_client, entry)
    text = json.dumps(diagnostics)

    for secret in (
        "stored-access-token",
        "stored-refresh-token",
        HUB_ID,
        "account-1",
        "10000000000000001",
        "02000000AA01",
        "192.0.2.10",
    ):
        assert secret not in text

    [hub] = diagnostics["hubs"]
    assert hub["data"]["config"]["powerinterval"] == 600
    assert hub["connections"]["usb1"]["charging"]["measuredpower"] == 17.03
