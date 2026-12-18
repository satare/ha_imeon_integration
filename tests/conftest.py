"""Common fixtures for the Imeon (local, read-only) tests."""

from __future__ import annotations

from collections.abc import Generator
import json
from pathlib import Path
from typing import Any
from unittest.mock import patch

import pytest
from pytest_homeassistant_custom_component.common import MockConfigEntry
from pytest_homeassistant_custom_component.test_util.aiohttp import AiohttpClientMocker

from custom_components.imeon_local.const import DOMAIN
from homeassistant.const import CONF_HOST, CONF_PASSWORD, CONF_USERNAME
from homeassistant.core import HomeAssistant

FIXTURES = Path(__file__).parent / "fixtures"
HOST = "192.168.1.50"
BASE = f"http://{HOST}"
SERIAL = "IM0000TEST0001"
JSON = {"Content-Type": "application/json"}
HTML = {"Content-Type": "text/html"}
USER_INPUT = {CONF_HOST: HOST, CONF_USERNAME: "user@local", CONF_PASSWORD: "secret"}


def load(name: str) -> dict[str, Any]:
    """Load a JSON fixture."""
    return json.loads((FIXTURES / name).read_text(encoding="utf-8"))


@pytest.fixture(autouse=True)
def auto_enable_custom_integrations(enable_custom_integrations: None) -> None:
    """Load the integration from custom_components."""


@pytest.fixture
def mock_setup_entry() -> Generator[None]:
    """Do not set the entry up when testing the config flow."""
    with patch("custom_components.imeon_local.async_setup_entry", return_value=True):
        yield


def mock_inverter(
    aioclient_mock: AiohttpClientMocker,
    *,
    login: dict[str, Any] | None = None,
    scenario: str = "night",
) -> None:
    """Register the answers of a working inverter."""
    aioclient_mock.clear_requests()
    aioclient_mock.post(
        f"{BASE}/login", json=login or {"accessGranted": True}, headers=JSON
    )
    aioclient_mock.get(f"{BASE}/data", json=load("data.json"), headers=JSON)
    aioclient_mock.get(
        f"{BASE}/imeon-status",
        json=load(f"imeon_status_{scenario}.json"),
        headers=JSON,
    )
    aioclient_mock.get(
        f"{BASE}/data-lithium",
        json=load(f"data_lithium_{scenario}.json"),
        headers=JSON,
    )


@pytest.fixture
def config_entry() -> MockConfigEntry:
    """A config entry for the test inverter."""
    return MockConfigEntry(
        domain=DOMAIN, title=f"Imeon {SERIAL}", unique_id=SERIAL, data=USER_INPUT
    )


@pytest.fixture
async def setup_integration(
    hass: HomeAssistant,
    aioclient_mock: AiohttpClientMocker,
    config_entry: MockConfigEntry,
) -> MockConfigEntry:
    """Set the integration up against the night scenario."""
    mock_inverter(aioclient_mock)
    config_entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(config_entry.entry_id)
    await hass.async_block_till_done()
    return config_entry
