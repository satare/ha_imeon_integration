"""Tests for diagnostics."""

from __future__ import annotations

import json

from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.imeon_local.diagnostics import (
    async_get_config_entry_diagnostics,
)
from homeassistant.core import HomeAssistant

from .conftest import HOST, SERIAL


async def test_diagnostics(
    hass: HomeAssistant, setup_integration: MockConfigEntry
) -> None:
    """Raw payloads are included; secrets and identifiers are not."""
    diag = await async_get_config_entry_diagnostics(hass, setup_integration)
    dumped = json.dumps(diag)
    for secret in ("secret", "user@local", HOST, SERIAL, "00000000000001", "MyWifi"):
        assert secret not in dumped
    assert diag["measured"]["meter_power"] == 400
    assert diag["computed"]["house_power"] == 484
    assert diag["raw"]["imeon-status"]["state_meter"] == {"message": "400W"}
    assert diag["raw"]["imeon-status"]["state_ethernet"] == "**REDACTED**"
    assert diag["raw"]["data-lithium"]["battery_model"] == "imeon4850"
    assert diag["last_update_success"] is True
