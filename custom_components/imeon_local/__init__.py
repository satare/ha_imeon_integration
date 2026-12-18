"""The Imeon (local, read-only) integration."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

import aiohttp

from homeassistant.const import CONF_HOST, CONF_PASSWORD, CONF_USERNAME, Platform
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryAuthFailed, ConfigEntryNotReady
from homeassistant.helpers.aiohttp_client import async_create_clientsession

from .api import ImeonAuthError, ImeonClient, ImeonError
from .const import DOMAIN
from .coordinator import ImeonConfigEntry, ImeonCoordinator

PLATFORMS: list[Platform] = [Platform.SENSOR]


def create_client(
    hass: HomeAssistant, data: Mapping[str, Any], *, auto_cleanup: bool = True
) -> ImeonClient:
    """Create a client with its own session and cookie jar.

    The inverter is usually reached by IP address, hence ``unsafe=True``
    (aiohttp otherwise refuses cookies set by an IP host).

    Home Assistant owns the session: created during entry setup, it is
    detached automatically when the entry is unloaded. With
    ``auto_cleanup=False`` the caller must call ``client.session.detach()``.
    """
    session = async_create_clientsession(
        hass, auto_cleanup=auto_cleanup, cookie_jar=aiohttp.CookieJar(unsafe=True)
    )
    return ImeonClient(
        session, data[CONF_HOST], data[CONF_USERNAME], data[CONF_PASSWORD]
    )


async def async_setup_entry(hass: HomeAssistant, entry: ImeonConfigEntry) -> bool:
    """Set up an inverter from a config entry."""
    client = create_client(hass, entry.data)
    try:
        await client.login()
        info = await client.get_info()
    except ImeonAuthError as err:
        raise ConfigEntryAuthFailed(
            translation_domain=DOMAIN, translation_key="invalid_auth"
        ) from err
    except ImeonError as err:
        raise ConfigEntryNotReady(
            translation_domain=DOMAIN,
            translation_key="cannot_connect",
            translation_placeholders={"error": str(err)},
        ) from err

    coordinator = ImeonCoordinator(hass, entry, client, info)
    await coordinator.async_config_entry_first_refresh()
    entry.runtime_data = coordinator

    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    return True


async def async_unload_entry(hass: HomeAssistant, entry: ImeonConfigEntry) -> bool:
    """Unload a config entry."""
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
