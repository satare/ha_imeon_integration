"""Tests for the HTTP client and the energy model (no Home Assistant setup)."""

from __future__ import annotations

import aiohttp
import pytest
from pytest_homeassistant_custom_component.test_util.aiohttp import AiohttpClientMocker

from custom_components.imeon_local.api import (
    ImeonAuthError,
    ImeonClient,
    ImeonConnectionError,
    ImeonData,
    ImeonResponseError,
    ImeonSessionExpiredError,
    parse_data,
    parse_info,
    parse_number,
)
from homeassistant.core import HomeAssistant
from homeassistant.helpers.aiohttp_client import async_create_clientsession

from .conftest import BASE, HOST, HTML, JSON, load


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("400W", 400.0),
        ("-25W", -25.0),
        (" 41 % ", 41.0),
        ("49,42", 49.42),
        ("1.2kW", 1200.0),
        ("3kWh", 3000.0),
        (12, 12.0),
        (-1.5, -1.5),
        ("-", None),
        ("", None),
        ("N/A", None),
        (None, None),
        (True, None),
        ("abc", None),
        ("12 W extra", None),
    ],
)
def test_parse_number(raw: object, expected: float | None) -> None:
    """Missing or unreadable values become None, never 0."""
    assert parse_number(raw) == expected


def test_night_balance() -> None:
    """Night: battery discharges, grid supplies the rest of the house."""
    data = parse_data(load("imeon_status_night.json"), load("data_lithium_night.json"))
    assert data.pv_power == 0
    assert data.grid_power == 400
    assert data.grid_import_power == 400
    assert data.grid_export_power == 0
    assert data.grid_state == "importing"
    assert data.battery_power == pytest.approx(-84.0, abs=0.1)
    assert data.battery_charge_power == 0
    assert data.battery_discharge_power == pytest.approx(84.0, abs=0.1)
    assert data.battery_status == "discharging"
    # house = pv + grid - battery = 0 + 400 + 84
    assert data.house_power == pytest.approx(484.0, abs=0.1)
    assert data.battery_soc == 42  # BMS preferred over state_battery
    assert data.inverter_grid_power == -25


def test_day_balance() -> None:
    """Day: PV charges the battery and exports the surplus."""
    data = parse_data(load("imeon_status_day.json"), load("data_lithium_day.json"))
    assert data.grid_state == "exporting"
    assert data.grid_import_power == 0
    assert data.grid_export_power == 900
    assert data.battery_power == 1560
    assert data.battery_status == "charging"
    # house = 3200 - 900 - 1560
    assert data.house_power == 740
    assert data.battery_soc == 65  # BMS reports 0 -> fall back to status
    assert data.retrofit_power is None
    assert data.battery_min_cell_temperature is None


def test_missing_inputs_give_unknown_derived_values() -> None:
    """A derived value is unknown as soon as one input is unknown."""
    data = ImeonData(pv_power=100, meter_power=None, battery_voltage=50)
    assert data.grid_power is None
    assert data.grid_import_power is None
    assert data.grid_export_power is None
    assert data.grid_state is None
    assert data.battery_power is None
    assert data.battery_charge_power is None
    assert data.battery_discharge_power is None
    assert data.battery_status is None
    assert data.house_power is None


def test_idle_states() -> None:
    """Small currents and zero grid flow are reported as idle."""
    data = ImeonData(
        pv_power=0, meter_power=0, battery_voltage=50, battery_current=0.05
    )
    assert data.battery_status == "idle"
    assert data.grid_state == "idle"
    assert data.house_power == 0


def test_house_never_negative() -> None:
    """Measurement noise cannot produce a negative consumption."""
    data = ImeonData(pv_power=0, meter_power=0, battery_voltage=50, battery_current=1)
    assert data.house_power == 0


def test_parse_info() -> None:
    """Serial number is mandatory, other fields are optional."""
    info = parse_info({"serial": " ABC ", "type": None})
    assert info.serial == "ABC"
    assert info.model is None
    assert info.software is None
    with pytest.raises(ImeonResponseError):
        parse_info({"serial": ""})


async def _client(hass: HomeAssistant) -> ImeonClient:
    session = async_create_clientsession(hass)
    return ImeonClient(session, HOST, "user", "pwd")


async def test_login_ok(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> None:
    """A granted login marks the client as logged in, without leaking the password."""
    aioclient_mock.post(f"{BASE}/login", json={"accessGranted": True}, headers=JSON)
    client = await _client(hass)
    assert client.base_url == BASE
    await client.login()
    assert client.logged_in
    await client.close()
    await client.close()  # idempotent


@pytest.mark.parametrize(
    ("kwargs", "error"),
    [
        ({"json": {"accessGranted": False}}, ImeonAuthError),
        ({"json": ["unexpected"]}, ImeonAuthError),
        ({"text": "<html>"}, ImeonResponseError),
        ({"status": 500}, ImeonResponseError),
        ({"exc": aiohttp.ClientConnectionError()}, ImeonConnectionError),
        ({"exc": TimeoutError()}, ImeonConnectionError),
    ],
)
async def test_login_errors(
    hass: HomeAssistant,
    aioclient_mock: AiohttpClientMocker,
    kwargs: dict,
    error: type[Exception],
) -> None:
    """Each failure maps to a distinct error."""
    aioclient_mock.post(f"{BASE}/login", **kwargs)
    client = await _client(hass)
    with pytest.raises(error):
        await client.login()
    assert not client.logged_in


async def test_https_host_is_kept(hass: HomeAssistant) -> None:
    """An explicit scheme is respected."""
    client = ImeonClient(
        async_create_clientsession(hass), "https://imeon.lan/", "u", "p"
    )
    assert client.base_url == "https://imeon.lan"


@pytest.mark.parametrize(
    ("kwargs", "error", "logged_out"),
    [
        ({"status": 302}, ImeonSessionExpiredError, True),
        ({"status": 401}, ImeonSessionExpiredError, True),
        (
            {"text": "<html>login</html>", "headers": HTML},
            ImeonSessionExpiredError,
            True,
        ),
        ({"status": 500}, ImeonResponseError, False),
        ({"text": "{bad", "headers": JSON}, ImeonResponseError, False),
        ({"json": [1, 2], "headers": JSON}, ImeonResponseError, False),
        ({"exc": aiohttp.ClientConnectionError()}, ImeonConnectionError, False),
    ],
)
async def test_get_errors(
    hass: HomeAssistant,
    aioclient_mock: AiohttpClientMocker,
    kwargs: dict,
    error: type[Exception],
    logged_out: bool,
) -> None:
    """GET failures never return data; expired sessions reset the login."""
    aioclient_mock.get(f"{BASE}/imeon-status", **kwargs)
    client = await _client(hass)
    client.logged_in = True
    with pytest.raises(error):
        await client.get_data()
    assert client.logged_in is not logged_out


async def test_get_data_and_info(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> None:
    """A full read returns a snapshot with the raw payloads attached."""
    aioclient_mock.get(f"{BASE}/data", json=load("data.json"), headers=JSON)
    aioclient_mock.get(
        f"{BASE}/imeon-status", json=load("imeon_status_night.json"), headers=JSON
    )
    aioclient_mock.get(
        f"{BASE}/data-lithium", json=load("data_lithium_night.json"), headers=JSON
    )
    client = await _client(hass)
    info = await client.get_info()
    assert info.serial == "IM0000TEST0001"
    data = await client.get_data()
    assert data.grid_power == 400
    assert set(data.raw) == {"imeon-status", "data-lithium"}
    # Read-only: the client performed GET requests only.
    assert {call[0] for call in aioclient_mock.mock_calls} == {"GET"}


def test_malformed_status_fields() -> None:
    """Unexpected shapes give unknown values instead of crashing."""
    data = parse_data({"state_pv": "300W", "state_meter": None}, {})
    assert data.pv_power is None
    assert data.meter_power is None
    assert data.battery_soc is None
