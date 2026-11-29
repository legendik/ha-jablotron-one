"""Config flow for Jablotron One."""

from __future__ import annotations

import logging
from collections.abc import Mapping
from typing import Any

import voluptuous as vol
from homeassistant.config_entries import ConfigFlow, ConfigFlowResult
from homeassistant.const import CONF_PASSWORD, CONF_USERNAME
from homeassistant.helpers.aiohttp_client import async_get_clientsession

from .api import AuthenticationError, JablotronOneClient, JablotronOneError
from .const import CONF_PIN_CODE, DOMAIN

STEP_USER_SCHEMA = vol.Schema(
    {
        vol.Required(CONF_USERNAME): str,
        vol.Required(CONF_PASSWORD): str,
        vol.Optional(CONF_PIN_CODE): str,
    }
)
STEP_REAUTH_SCHEMA = vol.Schema({vol.Required(CONF_PASSWORD): str})

_LOGGER = logging.getLogger(__name__)


class JablotronOneConfigFlow(ConfigFlow, domain=DOMAIN):
    """Handle the initial setup of Jablotron One."""

    VERSION = 1

    async def _async_try_login(self, data: Mapping[str, Any]) -> tuple[dict[str, str], str]:
        """Log in with the given credentials; return form errors and their detail."""

        client = JablotronOneClient(
            session=async_get_clientsession(self.hass),
            username=data[CONF_USERNAME],
            password=data[CONF_PASSWORD],
            pin_code=data.get(CONF_PIN_CODE),
        )
        try:
            await client.async_login()
        except AuthenticationError as error:
            _LOGGER.warning("Jablotron One login rejected: %s", error)
            return {"base": "invalid_auth"}, str(error)
        except JablotronOneError as error:
            _LOGGER.exception("Jablotron One login failed")
            return {"base": "api_error"}, str(error)
        return {}, ""

    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """Collect MyJablotron credentials and verify them."""

        errors: dict[str, str] = {}
        detail = ""
        if user_input is not None:
            await self.async_set_unique_id(user_input[CONF_USERNAME].lower())
            self._abort_if_unique_id_configured()
            errors, detail = await self._async_try_login(user_input)
            if not errors:
                return self.async_create_entry(title="Jablotron One", data=user_input)

        return self.async_show_form(
            step_id="user",
            data_schema=STEP_USER_SCHEMA,
            errors=errors,
            description_placeholders={"detail": detail},
        )

    async def async_step_reauth(self, entry_data: Mapping[str, Any]) -> ConfigFlowResult:
        """Start re-authentication after the cloud rejected the stored credentials."""

        return await self.async_step_reauth_confirm()

    async def async_step_reauth_confirm(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Ask for the new MyJablotron password."""

        entry = self._get_reauth_entry()
        errors: dict[str, str] = {}
        detail = ""
        if user_input is not None:
            errors, detail = await self._async_try_login({**entry.data, **user_input})
            if not errors:
                return self.async_update_reload_and_abort(entry, data_updates=user_input)

        return self.async_show_form(
            step_id="reauth_confirm",
            data_schema=STEP_REAUTH_SCHEMA,
            errors=errors,
            description_placeholders={"username": entry.data[CONF_USERNAME], "detail": detail},
        )
