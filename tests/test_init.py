"""Tests for setup, unload and update failure handling."""

from __future__ import annotations

from datetime import timedelta

import aiohttp
from freezegun.api import FrozenDateTimeFactory
import pytest
from pytest_homeassistant_custom_component.common import (
    MockConfigEntry,
    async_fire_time_changed,
)
from pytest_homeassistant_custom_component.test_util.aiohttp import (
    AiohttpClientMocker,
    AiohttpClientMockResponse,
)
from yarl import URL

from custom_components.imeon_local.const import DOMAIN
from homeassistant.config_entries import SOURCE_REAUTH, ConfigEntryState
from homeassistant.const import STATE_UNAVAILABLE
from homeassistant.core import HomeAssistant

from .conftest import BASE, HTML, JSON, load, mock_inverter

GRID = "sensor.imeon_grid_import_power"


async def test_setup_and_unload(
    hass: HomeAssistant, setup_integration: MockConfigEntry
) -> None:
    """Entry loads and unloads.

    Session cleanup is done by Home Assistant (auto_cleanup) and cannot be
    observed here: the test HTTP mock replaces the session factory.
    """
    entry = setup_integration
    assert entry.state is ConfigEntryState.LOADED
    assert await hass.config_entries.async_unload(entry.entry_id)
    await hass.async_block_till_done()
    assert entry.state is ConfigEntryState.NOT_LOADED


@pytest.mark.parametrize(
    ("login_kwargs", "state"),
    [
        ({"exc": aiohttp.ClientConnectionError()}, ConfigEntryState.SETUP_RETRY),
        ({"json": {"accessGranted": False}}, ConfigEntryState.SETUP_ERROR),
    ],
)
async def test_setup_failures(
    hass: HomeAssistant,
    aioclient_mock: AiohttpClientMocker,
    config_entry: MockConfigEntry,
    login_kwargs: dict,
    state: ConfigEntryState,
) -> None:
    """Unreachable inverter retries; refused credentials start a reauth."""
    aioclient_mock.post(f"{BASE}/login", **login_kwargs)
    config_entry.add_to_hass(hass)
    await hass.config_entries.async_setup(config_entry.entry_id)
    await hass.async_block_till_done()
    assert config_entry.state is state
    if state is ConfigEntryState.SETUP_ERROR:
        flows = hass.config_entries.flow.async_progress_by_handler(DOMAIN)
        assert [f["context"]["source"] for f in flows] == [SOURCE_REAUTH]


async def _tick(hass: HomeAssistant, freezer: FrozenDateTimeFactory) -> None:
    freezer.tick(timedelta(seconds=61))
    async_fire_time_changed(hass)
    await hass.async_block_till_done()


async def test_failed_update_makes_entities_unavailable(
    hass: HomeAssistant,
    aioclient_mock: AiohttpClientMocker,
    setup_integration: MockConfigEntry,
    freezer: FrozenDateTimeFactory,
) -> None:
    """A failed read never re-publishes the previous values."""
    assert hass.states.get(GRID).state == "400.0"

    aioclient_mock.clear_requests()
    aioclient_mock.get(f"{BASE}/imeon-status", exc=aiohttp.ClientConnectionError())
    await _tick(hass, freezer)
    assert hass.states.get(GRID).state == STATE_UNAVAILABLE

    # Partial failure: status OK but battery endpoint down -> still unavailable.
    aioclient_mock.clear_requests()
    aioclient_mock.get(
        f"{BASE}/imeon-status", json=load("imeon_status_night.json"), headers=JSON
    )
    aioclient_mock.get(f"{BASE}/data-lithium", status=500)
    await _tick(hass, freezer)
    assert hass.states.get(GRID).state == STATE_UNAVAILABLE

    mock_inverter(aioclient_mock, scenario="day")
    await _tick(hass, freezer)
    assert hass.states.get(GRID).state == "0.0"
    assert hass.states.get("sensor.imeon_grid_export_power").state == "900.0"


async def test_expired_session_logs_in_again(
    hass: HomeAssistant,
    aioclient_mock: AiohttpClientMocker,
    setup_integration: MockConfigEntry,
    freezer: FrozenDateTimeFactory,
) -> None:
    """The HTML login page means an expired session: log in and retry once."""
    calls: list[str] = []

    async def status_side_effect(
        method: str, url: URL, data: object
    ) -> AiohttpClientMockResponse:
        calls.append(str(url))
        if len(calls) == 1:
            return AiohttpClientMockResponse(method, url, text="<html>", headers=HTML)
        return AiohttpClientMockResponse(
            method, url, json=load("imeon_status_day.json"), headers=JSON
        )

    aioclient_mock.clear_requests()
    aioclient_mock.post(f"{BASE}/login", json={"accessGranted": True}, headers=JSON)
    aioclient_mock.get(f"{BASE}/imeon-status", side_effect=status_side_effect)
    aioclient_mock.get(
        f"{BASE}/data-lithium", json=load("data_lithium_day.json"), headers=JSON
    )
    await _tick(hass, freezer)
    assert len(calls) == 2
    assert hass.states.get("sensor.imeon_grid_export_power").state == "900.0"
    assert sum(1 for c in aioclient_mock.mock_calls if c[0] == "POST") == 1


async def test_logged_out_client_logs_in_before_reading(
    hass: HomeAssistant,
    aioclient_mock: AiohttpClientMocker,
    setup_integration: MockConfigEntry,
    freezer: FrozenDateTimeFactory,
) -> None:
    """After a session loss the next cycle starts with a login."""
    setup_integration.runtime_data.client.logged_in = False
    mock_inverter(aioclient_mock)
    await _tick(hass, freezer)
    assert aioclient_mock.mock_calls[0][0] == "POST"
    assert hass.states.get(GRID).state == "400.0"


async def test_update_auth_failure_starts_reauth(
    hass: HomeAssistant,
    aioclient_mock: AiohttpClientMocker,
    setup_integration: MockConfigEntry,
    freezer: FrozenDateTimeFactory,
) -> None:
    """Credentials changed on the inverter: Home Assistant asks for new ones."""
    setup_integration.runtime_data.client.logged_in = False
    aioclient_mock.clear_requests()
    aioclient_mock.post(f"{BASE}/login", json={"accessGranted": False})
    await _tick(hass, freezer)
    assert hass.states.get(GRID).state == STATE_UNAVAILABLE
    flows = hass.config_entries.flow.async_progress_by_handler(DOMAIN)
    assert [f["context"]["source"] for f in flows] == [SOURCE_REAUTH]
