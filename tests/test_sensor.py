"""Tests for the sensors."""

from __future__ import annotations

import pytest
from pytest_homeassistant_custom_component.common import MockConfigEntry

from homeassistant.core import HomeAssistant
from homeassistant.helpers import device_registry as dr, entity_registry as er

from .conftest import SERIAL

EXPECTED = {
    "sensor.imeon_solar_power": ("0.0", "W"),
    "sensor.imeon_grid_power": ("400.0", "W"),
    "sensor.imeon_grid_import_power": ("400.0", "W"),
    "sensor.imeon_grid_export_power": ("0.0", "W"),
    "sensor.imeon_grid_state": ("importing", None),
    "sensor.imeon_house_consumption": ("484.0", "W"),
    "sensor.imeon_battery_power": ("-84.0", "W"),
    "sensor.imeon_battery_charge_power": ("0.0", "W"),
    "sensor.imeon_battery_discharge_power": ("84.0", "W"),
    "sensor.imeon_battery_state_of_charge": ("42.0", "%"),
    "sensor.imeon_battery_status": ("discharging", None),
    "sensor.imeon_battery_temperature": ("21.2", "°C"),
    "sensor.imeon_battery_voltage": ("49.42", "V"),
    "sensor.imeon_battery_current": ("-1.7", "A"),
    "sensor.imeon_battery_min_cell_temperature": ("20.8", "°C"),
    "sensor.imeon_battery_max_cell_temperature": ("21.2", "°C"),
    "sensor.imeon_inverter_grid_port_power": ("-25.0", "W"),
}


@pytest.mark.usefixtures("setup_integration")
async def test_sensors(hass: HomeAssistant) -> None:
    """Every sensor has its value and unit, one entity per quantity."""
    for entity_id, (state, unit) in EXPECTED.items():
        current = hass.states.get(entity_id)
        assert current is not None, entity_id
        assert current.state == state, entity_id
        assert current.attributes.get("unit_of_measurement") == unit, entity_id
    imeon = [s.entity_id for s in hass.states.async_all("sensor")]
    assert sorted(imeon) == sorted(EXPECTED)  # retrofit disabled by default


async def test_registry(
    hass: HomeAssistant,
    setup_integration: MockConfigEntry,
    entity_registry: er.EntityRegistry,
    device_registry: dr.DeviceRegistry,
) -> None:
    """Unique ids are built on the serial; the device is described once."""
    entry = entity_registry.async_get("sensor.imeon_grid_power")
    assert entry is not None
    assert entry.unique_id == f"{SERIAL}_grid_power"
    retrofit = entity_registry.async_get("sensor.imeon_retrofit_power")
    assert retrofit is not None
    assert retrofit.disabled_by is er.RegistryEntryDisabler.INTEGRATION

    devices = dr.async_entries_for_config_entry(
        device_registry, setup_integration.entry_id
    )
    assert len(devices) == 1
    device = devices[0]
    assert device.identifiers == {("imeon_local", SERIAL)}
    assert device.manufacturer == "Imeon Energy"
    assert device.model == "IMEON 3.6"
    assert device.sw_version == "1.8.0.0"
    assert device.configuration_url == "http://192.168.1.50"
