"""Sensors for the Imeon (local, read-only) integration.

One physical quantity = one sensor. Power sensors are instantaneous (W); the
API has no energy counters, so kWh must be obtained with Home Assistant's
Riemann sum integration helper (see README).
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorEntityDescription,
    SensorStateClass,
)
from homeassistant.const import (
    PERCENTAGE,
    EntityCategory,
    UnitOfElectricCurrent,
    UnitOfElectricPotential,
    UnitOfPower,
    UnitOfTemperature,
)
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.helpers.typing import StateType

from .api import ImeonData
from .const import BATTERY_STATUS_OPTIONS, GRID_STATE_OPTIONS
from .coordinator import ImeonConfigEntry
from .entity import ImeonEntity

# All entities share one coordinator: no per-entity polling.
PARALLEL_UPDATES = 0


@dataclass(frozen=True, kw_only=True)
class ImeonSensorEntityDescription(SensorEntityDescription):
    """Describe an Imeon sensor."""

    value_fn: Callable[[ImeonData], StateType]


def _power(
    key: str, value_fn: Callable[[ImeonData], StateType], **kwargs: object
) -> ImeonSensorEntityDescription:
    return ImeonSensorEntityDescription(
        key=key,
        translation_key=key,
        native_unit_of_measurement=UnitOfPower.WATT,
        device_class=SensorDeviceClass.POWER,
        state_class=SensorStateClass.MEASUREMENT,
        suggested_display_precision=0,
        value_fn=value_fn,
        **kwargs,  # type: ignore[arg-type]
    )


def _temperature(
    key: str, value_fn: Callable[[ImeonData], StateType], **kwargs: object
) -> ImeonSensorEntityDescription:
    return ImeonSensorEntityDescription(
        key=key,
        translation_key=key,
        native_unit_of_measurement=UnitOfTemperature.CELSIUS,
        device_class=SensorDeviceClass.TEMPERATURE,
        state_class=SensorStateClass.MEASUREMENT,
        suggested_display_precision=1,
        value_fn=value_fn,
        **kwargs,  # type: ignore[arg-type]
    )


SENSORS: tuple[ImeonSensorEntityDescription, ...] = (
    # Solar
    _power("pv_power", lambda d: d.pv_power),
    # Grid (measured, signed: > 0 import, < 0 export)
    _power("grid_power", lambda d: d.grid_power),
    _power("grid_import_power", lambda d: d.grid_import_power),
    _power("grid_export_power", lambda d: d.grid_export_power),
    ImeonSensorEntityDescription(
        key="grid_state",
        translation_key="grid_state",
        device_class=SensorDeviceClass.ENUM,
        options=GRID_STATE_OPTIONS,
        value_fn=lambda d: d.grid_state,
    ),
    # House (energy balance pv + grid - battery)
    _power("house_power", lambda d: d.house_power),
    # Battery
    _power("battery_power", lambda d: d.battery_power),
    _power("battery_charge_power", lambda d: d.battery_charge_power),
    _power("battery_discharge_power", lambda d: d.battery_discharge_power),
    ImeonSensorEntityDescription(
        key="battery_soc",
        translation_key="battery_soc",
        native_unit_of_measurement=PERCENTAGE,
        device_class=SensorDeviceClass.BATTERY,
        state_class=SensorStateClass.MEASUREMENT,
        suggested_display_precision=0,
        value_fn=lambda d: d.battery_soc,
    ),
    ImeonSensorEntityDescription(
        key="battery_status",
        translation_key="battery_status",
        device_class=SensorDeviceClass.ENUM,
        options=BATTERY_STATUS_OPTIONS,
        value_fn=lambda d: d.battery_status,
    ),
    _temperature("battery_temperature", lambda d: d.battery_temperature),
    # Diagnostic: raw values, useful to check the computations above
    ImeonSensorEntityDescription(
        key="battery_voltage",
        translation_key="battery_voltage",
        native_unit_of_measurement=UnitOfElectricPotential.VOLT,
        device_class=SensorDeviceClass.VOLTAGE,
        state_class=SensorStateClass.MEASUREMENT,
        suggested_display_precision=2,
        entity_category=EntityCategory.DIAGNOSTIC,
        value_fn=lambda d: d.battery_voltage,
    ),
    ImeonSensorEntityDescription(
        key="battery_current",
        translation_key="battery_current",
        native_unit_of_measurement=UnitOfElectricCurrent.AMPERE,
        device_class=SensorDeviceClass.CURRENT,
        state_class=SensorStateClass.MEASUREMENT,
        suggested_display_precision=2,
        entity_category=EntityCategory.DIAGNOSTIC,
        value_fn=lambda d: d.battery_current,
    ),
    _temperature(
        "battery_min_cell_temperature",
        lambda d: d.battery_min_cell_temperature,
        entity_category=EntityCategory.DIAGNOSTIC,
    ),
    _temperature(
        "battery_max_cell_temperature",
        lambda d: d.battery_max_cell_temperature,
        entity_category=EntityCategory.DIAGNOSTIC,
    ),
    _power(
        "inverter_grid_power",
        lambda d: d.inverter_grid_power,
        entity_category=EntityCategory.DIAGNOSTIC,
    ),
    _power(
        "retrofit_power",
        lambda d: d.retrofit_power,
        entity_category=EntityCategory.DIAGNOSTIC,
        entity_registry_enabled_default=False,
    ),
)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ImeonConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Create the sensors of one inverter."""
    coordinator = entry.runtime_data
    async_add_entities(ImeonSensor(coordinator, description) for description in SENSORS)


class ImeonSensor(ImeonEntity, SensorEntity):
    """An Imeon measurement."""

    entity_description: ImeonSensorEntityDescription

    @property
    def native_value(self) -> StateType:
        """Return the current value."""
        return self.entity_description.value_fn(self.coordinator.data)
