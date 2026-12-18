"""Data update coordinator for the Imeon (local, read-only) integration."""

from __future__ import annotations

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryAuthFailed
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from .api import (
    ImeonAuthError,
    ImeonClient,
    ImeonData,
    ImeonError,
    ImeonSessionExpiredError,
    InverterInfo,
)
from .const import DEFAULT_SCAN_INTERVAL, DOMAIN, LOGGER

type ImeonConfigEntry = ConfigEntry[ImeonCoordinator]


class ImeonCoordinator(DataUpdateCoordinator[ImeonData]):
    """Poll one inverter.

    On any failure the update fails, so Home Assistant marks every entity as
    unavailable: an old snapshot is never re-published as fresh data.
    """

    config_entry: ImeonConfigEntry

    def __init__(
        self,
        hass: HomeAssistant,
        entry: ImeonConfigEntry,
        client: ImeonClient,
        info: InverterInfo,
    ) -> None:
        """Initialize the coordinator."""
        super().__init__(
            hass,
            LOGGER,
            config_entry=entry,
            name=DOMAIN,
            update_interval=DEFAULT_SCAN_INTERVAL,
        )
        self.client = client
        self.info = info

    async def _async_update_data(self) -> ImeonData:
        """Fetch a snapshot, logging in again once if the session expired."""
        try:
            if not self.client.logged_in:
                await self.client.login()
            try:
                return await self.client.get_data()
            except ImeonSessionExpiredError:
                LOGGER.debug("Session expired, logging in again")
                await self.client.login()
                return await self.client.get_data()
        except ImeonAuthError as err:
            raise ConfigEntryAuthFailed(
                translation_domain=DOMAIN, translation_key="invalid_auth"
            ) from err
        except ImeonError as err:
            raise UpdateFailed(
                translation_domain=DOMAIN,
                translation_key="update_failed",
                translation_placeholders={"error": str(err)},
            ) from err
