"""Diagnostics for the Imeon (local, read-only) integration.

The download contains the raw JSON answered by the inverter. It is the
reference to check how the sensors are computed (sign conventions, units).
Credentials, host and serial number are redacted.
"""

from __future__ import annotations

from dataclasses import asdict
from typing import Any

from homeassistant.components.diagnostics import async_redact_data
from homeassistant.const import CONF_HOST, CONF_PASSWORD, CONF_USERNAME
from homeassistant.core import HomeAssistant

from .coordinator import ImeonConfigEntry

TO_REDACT = {
    CONF_HOST,
    CONF_PASSWORD,
    CONF_USERNAME,
    "serial",
    "serial_number",
    "mac",
    "ip",
    # /imeon-status: network identity of the inverter
    "state_ethernet",  # message = local IP address
    "state_wifi",  # ssid
    "state_hotspot",
    "ssid",
    # /data-lithium: battery and BMS serial / part numbers
    "battery-sn",
    "battery-pn",
    "bms-sn",
    "bms-pn",
}


async def async_get_config_entry_diagnostics(
    hass: HomeAssistant, entry: ImeonConfigEntry
) -> dict[str, Any]:
    """Return diagnostics for a config entry."""
    coordinator = entry.runtime_data
    data = coordinator.data
    computed = {
        name: getattr(data, name)
        for name in (
            "grid_power",
            "battery_power",
            "battery_status",
            "grid_import_power",
            "grid_export_power",
            "grid_state",
            "house_power",
        )
    }
    measured = {k: v for k, v in asdict(data).items() if k != "raw"}
    return {
        "entry": async_redact_data(dict(entry.data), TO_REDACT),
        "inverter": {
            "model": coordinator.info.model,
            "software": coordinator.info.software,
        },
        "last_update_success": coordinator.last_update_success,
        "measured": measured,
        "computed": computed,
        "raw": async_redact_data(data.raw, TO_REDACT),
    }
