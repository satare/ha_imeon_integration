"""Config flow for the Imeon (local, read-only) integration."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

import probatio

from homeassistant.config_entries import ConfigFlow, ConfigFlowResult
from homeassistant.const import CONF_HOST, CONF_PASSWORD, CONF_USERNAME
from homeassistant.helpers.selector import (
    TextSelector,
    TextSelectorConfig,
    TextSelectorType,
)

from . import create_client
from .api import (
    ImeonAuthError,
    ImeonConnectionError,
    ImeonError,
    ImeonResponseError,
    InverterInfo,
)
from .const import DOMAIN, LOGGER

_TEXT = TextSelector()
_EMAIL = TextSelector(
    TextSelectorConfig(type=TextSelectorType.EMAIL, autocomplete="username")
)
_PASSWORD = TextSelector(
    TextSelectorConfig(type=TextSelectorType.PASSWORD, autocomplete="current-password")
)
USER_SCHEMA = probatio.Schema(
    {
        probatio.Required(CONF_HOST): _TEXT,
        probatio.Required(CONF_USERNAME): _EMAIL,
        probatio.Required(CONF_PASSWORD): _PASSWORD,
    }
)
REAUTH_SCHEMA = probatio.Schema(
    {
        probatio.Required(CONF_USERNAME): _EMAIL,
        probatio.Required(CONF_PASSWORD): _PASSWORD,
    }
)


class ImeonConfigFlow(ConfigFlow, domain=DOMAIN):
    """Handle a config flow for an Imeon inverter."""

    VERSION = 1

    async def _async_validate(
        self, data: Mapping[str, Any]
    ) -> tuple[InverterInfo | None, dict[str, str]]:
        """Log in and read the serial number. Return (info, errors)."""
        # No config entry here: detach the session ourselves.
        client = create_client(self.hass, data, auto_cleanup=False)
        try:
            await client.login()
            info = await client.get_info()
        except ImeonAuthError:
            return None, {"base": "invalid_auth"}
        except ImeonConnectionError:
            return None, {"base": "cannot_connect"}
        except ImeonResponseError:
            return None, {"base": "invalid_response"}
        except ImeonError:
            LOGGER.exception("Unexpected error while validating the inverter")
            return None, {"base": "unknown"}
        finally:
            client.session.detach()
        return info, {}

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Ask for host and credentials."""
        errors: dict[str, str] = {}
        if user_input is not None:
            self._async_abort_entries_match({CONF_HOST: user_input[CONF_HOST]})
            info, errors = await self._async_validate(user_input)
            if info is not None:
                await self.async_set_unique_id(info.serial)
                self._abort_if_unique_id_configured(
                    updates={CONF_HOST: user_input[CONF_HOST]}
                )
                return self.async_create_entry(
                    title=f"Imeon {info.serial}", data=user_input
                )
        return self.async_show_form(
            step_id="user",
            data_schema=self.add_suggested_values_to_schema(USER_SCHEMA, user_input),
            errors=errors,
        )

    async def async_step_reauth(
        self, entry_data: Mapping[str, Any]
    ) -> ConfigFlowResult:
        """Start re-authentication after the inverter refused the credentials."""
        return await self.async_step_reauth_confirm()

    async def async_step_reauth_confirm(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Ask for new credentials."""
        entry = self._get_reauth_entry()
        errors: dict[str, str] = {}
        if user_input is not None:
            info, errors = await self._async_validate({**entry.data, **user_input})
            if info is not None:
                await self.async_set_unique_id(info.serial)
                self._abort_if_unique_id_mismatch(reason="wrong_inverter")
                return self.async_update_reload_and_abort(
                    entry, data_updates=user_input
                )
        return self.async_show_form(
            step_id="reauth_confirm",
            data_schema=self.add_suggested_values_to_schema(
                REAUTH_SCHEMA, {CONF_USERNAME: entry.data[CONF_USERNAME]}
            ),
            description_placeholders={"host": entry.data[CONF_HOST]},
            errors=errors,
        )
