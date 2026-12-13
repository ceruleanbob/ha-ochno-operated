"""Tests for signing in to Ochno."""

from __future__ import annotations

from http import HTTPStatus
import json
from pathlib import Path
import re
from unittest.mock import patch
from urllib.parse import parse_qs, urlparse

from homeassistant.config_entries import SOURCE_USER
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.helpers import config_entry_oauth2_flow
import pytest
from pytest_homeassistant_custom_component.common import MockConfigEntry
from pytest_homeassistant_custom_component.test_util.aiohttp import AiohttpClientMocker
from pytest_homeassistant_custom_component.typing import ClientSessionGenerator

from custom_components.ochno.application_credentials import (
    async_get_description_placeholders,
)
from custom_components.ochno.const import DOMAIN, OAUTH2_AUTHORIZE, OAUTH2_TOKEN, USERINFO_URL

from .conftest import CLIENT_ID, USER_ID

REDIRECT_URI = "https://example.com/auth/external/callback"
TRANSLATIONS = (
    Path(__file__).parents[1] / "custom_components" / "ochno" / "translations" / "en.json"
)

pytestmark = pytest.mark.usefixtures("setup_credentials", "current_request_with_host")


@pytest.fixture(autouse=True)
def mock_setup_entry():
    """Do not set up the entry the flow creates."""
    with patch("custom_components.ochno.async_setup_entry", return_value=True) as mock:
        yield mock


async def _sign_in(
    hass: HomeAssistant,
    hass_client_no_auth: ClientSessionGenerator,
    flow_id: str,
    url: str,
) -> None:
    """Check the sign-in link, then come back from Ochno with a code."""
    query = parse_qs(urlparse(url).query)
    assert url.startswith(OAUTH2_AUTHORIZE)
    assert query["client_id"] == [CLIENT_ID]
    assert query["response_type"] == ["code"]
    assert query["redirect_uri"] == [REDIRECT_URI]
    assert query["scope"] == ["sub email hubs:read hubs:write"]

    state = config_entry_oauth2_flow._encode_jwt(
        hass, {"flow_id": flow_id, "redirect_uri": REDIRECT_URI}
    )
    assert query["state"] == [state]
    client = await hass_client_no_auth()
    resp = await client.get(f"/auth/external/callback?code=the-code&state={state}")
    assert resp.status == HTTPStatus.OK


def _mock_tokens(aioclient_mock: AiohttpClientMocker) -> None:
    """Ochno's token response in its documented camelCase shape."""
    aioclient_mock.post(
        OAUTH2_TOKEN,
        json={
            "data": {
                "accessToken": "new-access",
                "refreshToken": "new-refresh",
                "accessTokenExpiresAt": "2099-01-01T00:00:00.000Z",
            }
        },
    )


async def test_full_flow(
    hass: HomeAssistant,
    hass_client_no_auth: ClientSessionGenerator,
    aioclient_mock: AiohttpClientMocker,
) -> None:
    """Signing in creates an entry keyed on the Ochno user."""
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": SOURCE_USER})
    assert result["type"] is FlowResultType.EXTERNAL_STEP
    await _sign_in(hass, hass_client_no_auth, result["flow_id"], result["url"])

    _mock_tokens(aioclient_mock)
    aioclient_mock.get(USERINFO_URL, json={"sub": USER_ID, "email": "me@example.com"})
    result = await hass.config_entries.flow.async_configure(result["flow_id"])

    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["title"] == "Ochno Operated (me@example.com)"
    assert result["result"].unique_id == USER_ID
    token = result["data"]["token"]
    assert token["access_token"] == "new-access"
    assert token["refresh_token"] == "new-refresh"
    assert token["token_type"] == "Bearer"

    # The code was exchanged with a form post that names the grant.
    [(_, _, form, _)] = [c for c in aioclient_mock.mock_calls if c[0] == "POST"]
    assert form["grant_type"] == "authorization_code"
    assert form["code"] == "the-code"
    assert form["redirect_uri"] == REDIRECT_URI


async def test_flow_without_userinfo(
    hass: HomeAssistant,
    hass_client_no_auth: ClientSessionGenerator,
    aioclient_mock: AiohttpClientMocker,
) -> None:
    """If Ochno will not say who the user is, the entry is still created."""
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": SOURCE_USER})
    await _sign_in(hass, hass_client_no_auth, result["flow_id"], result["url"])

    _mock_tokens(aioclient_mock)
    aioclient_mock.get(USERINFO_URL, status=HTTPStatus.FORBIDDEN)
    result = await hass.config_entries.flow.async_configure(result["flow_id"])

    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["title"] == "Ochno Operated"
    assert result["result"].unique_id is None


async def test_already_configured(
    hass: HomeAssistant,
    hass_client_no_auth: ClientSessionGenerator,
    aioclient_mock: AiohttpClientMocker,
    config_entry: MockConfigEntry,
) -> None:
    """The same Ochno account cannot be added twice."""
    config_entry.add_to_hass(hass)
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": SOURCE_USER})
    await _sign_in(hass, hass_client_no_auth, result["flow_id"], result["url"])

    _mock_tokens(aioclient_mock)
    aioclient_mock.get(USERINFO_URL, json={"sub": USER_ID})
    result = await hass.config_entries.flow.async_configure(result["flow_id"])

    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "already_configured"


async def test_wrong_client_secret(
    hass: HomeAssistant,
    hass_client_no_auth: ClientSessionGenerator,
    aioclient_mock: AiohttpClientMocker,
) -> None:
    """Ochno refusing the code exchange ends the flow as unauthorised."""
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": SOURCE_USER})
    await _sign_in(hass, hass_client_no_auth, result["flow_id"], result["url"])

    aioclient_mock.post(OAUTH2_TOKEN, status=HTTPStatus.UNAUTHORIZED, text="invalid_client")
    result = await hass.config_entries.flow.async_configure(result["flow_id"])

    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "oauth_unauthorized"


async def test_token_response_without_token(
    hass: HomeAssistant,
    hass_client_no_auth: ClientSessionGenerator,
    aioclient_mock: AiohttpClientMocker,
) -> None:
    """A token response with no access token ends the flow as failed."""
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": SOURCE_USER})
    await _sign_in(hass, hass_client_no_auth, result["flow_id"], result["url"])

    aioclient_mock.post(OAUTH2_TOKEN, json={"data": {"message": "nope"}})
    result = await hass.config_entries.flow.async_configure(result["flow_id"])

    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "oauth_failed"


@pytest.mark.parametrize(
    ("user_id", "reason"),
    [(USER_ID, "reauth_successful"), ("someone-else", "wrong_account")],
)
async def test_reauth(
    hass: HomeAssistant,
    hass_client_no_auth: ClientSessionGenerator,
    aioclient_mock: AiohttpClientMocker,
    config_entry: MockConfigEntry,
    user_id: str,
    reason: str,
) -> None:
    """Signing in again updates the entry, but only for the same account."""
    config_entry.add_to_hass(hass)
    result = await config_entry.start_reauth_flow(hass)
    assert result["step_id"] == "reauth_confirm"

    result = await hass.config_entries.flow.async_configure(result["flow_id"], {})
    await _sign_in(hass, hass_client_no_auth, result["flow_id"], result["url"])

    _mock_tokens(aioclient_mock)
    aioclient_mock.get(USERINFO_URL, json={"sub": user_id})
    result = await hass.config_entries.flow.async_configure(result["flow_id"])

    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == reason
    expected = "new-access" if reason == "reauth_successful" else "stored-access-token"
    assert config_entry.data["token"]["access_token"] == expected


async def test_credentials_form_placeholders(hass: HomeAssistant) -> None:
    """Every placeholder in the setup instructions gets a value."""
    placeholders = await async_get_description_placeholders(hass)
    description = json.loads(TRANSLATIONS.read_text())["application_credentials"]["description"]
    assert set(re.findall(r"{(\w+)}", description)) == set(placeholders)
    assert placeholders["redirect_uri"] == "https://my.home-assistant.io/redirect/oauth"
    assert placeholders["scopes"] == "sub, email, hubs:read, hubs:write"
