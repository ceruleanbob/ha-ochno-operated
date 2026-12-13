"""OAuth2 against Ochno Operated, adapted to its token endpoint."""

from __future__ import annotations

import logging
import secrets
from typing import Any, override

from homeassistant.components.application_credentials import (
    AuthorizationServer,
    ClientCredential,
)
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import OAuth2TokenRequestConnectionError
from homeassistant.helpers import config_entry_oauth2_flow

from .const import OAUTH2_AUTHORIZE, OAUTH2_TOKEN, SCOPES
from .parsing import normalise_token

_LOGGER = logging.getLogger(__name__)


async def async_get_authorization_server(hass: HomeAssistant) -> AuthorizationServer:
    """Return Ochno's OAuth2 endpoints."""
    return AuthorizationServer(authorize_url=OAUTH2_AUTHORIZE, token_url=OAUTH2_TOKEN)


async def async_get_description_placeholders(hass: HomeAssistant) -> dict[str, str]:
    """Return the values for the setup instructions on the credentials form."""
    return {
        "redirect_uri": config_entry_oauth2_flow.MY_AUTH_CALLBACK_PATH,
        "scopes": ", ".join(SCOPES),
    }


async def async_get_auth_implementation(
    hass: HomeAssistant, auth_domain: str, credential: ClientCredential
) -> config_entry_oauth2_flow.AbstractOAuth2Implementation:
    """Return the OAuth2 implementation for Ochno."""
    return OchnoOAuth2Implementation(
        hass,
        auth_domain,
        credential.client_id,
        credential.client_secret,
        OAUTH2_AUTHORIZE,
        OAUTH2_TOKEN,
    )


class OchnoOAuth2Implementation(config_entry_oauth2_flow.LocalOAuth2Implementation):
    """Accepts Ochno's token response shapes (see parsing.normalise_token).

    Requests and errors are left to Home Assistant: a 4xx from Ochno starts
    re-authentication, a 5xx or no response is retried.
    """

    @override
    async def async_resolve_external_data(self, external_data: Any) -> dict[str, Any]:
        """Exchange the authorization code for a token."""
        body = await self._token_request(
            {
                "grant_type": "authorization_code",
                "code": external_data["code"],
                "redirect_uri": external_data["state"]["redirect_uri"],
                # Required by Ochno's integration guide. Ochno does not do
                # PKCE, so the value is never checked against anything.
                "codeVerifier": secrets.token_urlsafe(32),
            }
        )
        return self._normalise(body)

    @override
    async def _async_refresh_token(self, token: dict[str, Any]) -> dict[str, Any]:
        """Get a new access token with the refresh token."""
        body = await self._token_request(
            {"grant_type": "refresh_token", "refresh_token": token["refresh_token"]}
        )
        # Keep the old refresh token if Ochno did not send a new one.
        return {**token, **self._normalise(body)}

    def _normalise(self, body: Any) -> dict[str, Any]:
        """Return a standard token, or raise if Ochno sent none."""
        try:
            return normalise_token(body)
        except ValueError as err:
            _LOGGER.warning("%s", err)
            raise OAuth2TokenRequestConnectionError(domain=self.service_domain) from err
