"""Sign-in flow for Ochno Operated, including signing in again."""

from __future__ import annotations

from collections.abc import Mapping
import logging
from typing import Any

from aiohttp import ClientError
from homeassistant.config_entries import SOURCE_REAUTH, ConfigFlowResult
from homeassistant.helpers import config_entry_oauth2_flow
from homeassistant.helpers.aiohttp_client import async_get_clientsession

from .const import DOMAIN, SCOPES, USERINFO_URL
from .parsing import user_identity

DEFAULT_TITLE = "Ochno Operated"


class OAuth2FlowHandler(config_entry_oauth2_flow.AbstractOAuth2FlowHandler, domain=DOMAIN):
    DOMAIN = DOMAIN

    @property
    def logger(self) -> logging.Logger:
        return logging.getLogger(__name__)

    @property
    def extra_authorize_data(self) -> dict[str, Any]:
        return {"scope": " ".join(SCOPES)}

    async def async_step_reauth(self, entry_data: Mapping[str, Any]) -> ConfigFlowResult:
        return await self.async_step_reauth_confirm()

    async def async_step_reauth_confirm(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        if user_input is None:
            return self.async_show_form(step_id="reauth_confirm")
        return await self.async_step_user()

    async def _async_get_identity(self, access_token: str) -> tuple[str | None, str | None]:
        """The Ochno user's id and email; (None, None) if Ochno will not say."""
        session = async_get_clientsession(self.hass)
        try:
            async with session.get(
                USERINFO_URL, headers={"Authorization": f"Bearer {access_token}"}
            ) as resp:
                if resp.status >= 400:
                    self.logger.warning("Ochno userinfo returned HTTP %s", resp.status)
                    return None, None
                return user_identity(await resp.json(content_type=None))
        except (ClientError, ValueError):
            self.logger.warning("Could not read the Ochno user", exc_info=True)
            return None, None

    async def async_oauth_create_entry(self, data: dict[str, Any]) -> ConfigFlowResult:
        # Without a user id the entry has no unique id, so the same account
        # could be added twice; that is better than refusing to set up.
        user_id, email = await self._async_get_identity(data["token"]["access_token"])

        if user_id:
            await self.async_set_unique_id(user_id)
            if self.source == SOURCE_REAUTH:
                self._abort_if_unique_id_mismatch(reason="wrong_account")
            else:
                self._abort_if_unique_id_configured()

        if self.source == SOURCE_REAUTH:
            return self.async_update_reload_and_abort(self._get_reauth_entry(), data=data)

        title = f"{DEFAULT_TITLE} ({email})" if email else DEFAULT_TITLE
        return self.async_create_entry(title=title, data=data)
