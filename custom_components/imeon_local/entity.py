"""Base entity for the Imeon (local, read-only) integration."""

from __future__ import annotations

from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.entity import EntityDescription
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import DOMAIN
from .coordinator import ImeonCoordinator


class ImeonEntity(CoordinatorEntity[ImeonCoordinator]):
    """Common device information for all entities of one inverter."""

    _attr_has_entity_name = True

    def __init__(
        self, coordinator: ImeonCoordinator, description: EntityDescription
    ) -> None:
        """Initialize the entity."""
        super().__init__(coordinator)
        self.entity_description = description
        info = coordinator.info
        self._attr_unique_id = f"{info.serial}_{description.key}"
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, info.serial)},
            name="Imeon",
            manufacturer="Imeon Energy",
            model=info.model,
            sw_version=info.software,
            serial_number=info.serial,
            configuration_url=coordinator.client.base_url,
        )
