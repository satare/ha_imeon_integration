"""Tests for the config flow (100 % coverage target)."""

from __future__ import annotations

from unittest.mock import patch

import aiohttp
import pytest
from pytest_homeassistant_custom_component.common import MockConfigEntry
from pytest_homeassistant_custom_component.test_util.aiohttp import AiohttpClientMocker

from custom_components.imeon_local.api import ImeonError
from custom_components.imeon_local.const import DOMAIN
from homeassistant.config_entries import SOURCE_USER
from homeassistant.const import CONF_HOST, CONF_PASSWORD, CONF_USERNAME
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType

from .conftest import BASE, HOST, JSON, SERIAL, USER_INPUT, mock_inverter

pytestmark = pytest.mark.usefixtures("mock_setup_entry")


async def test_user_flow(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> None:
    """Happy path: the entry is named after the serial number."""
    mock_inverter(aioclient_mock)
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": SOURCE_USER}
    )
    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {}

    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], USER_INPUT
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["title"] == f"Imeon {SERIAL}"
    assert result["data"] == USER_INPUT
    assert result["result"].unique_id == SERIAL


@pytest.mark.parametrize(
    ("login_kwargs", "data_kwargs", "error"),
    [
        ({"json": {"accessGranted": False}}, None, "invalid_auth"),
        ({"exc": aiohttp.ClientConnectionError()}, None, "cannot_connect"),
        (
            {"json": {"accessGranted": True}},
            {"json": {"serial": ""}},
            "invalid_response",
        ),
    ],
)
async def test_user_flow_errors(
    hass: HomeAssistant,
    aioclient_mock: AiohttpClientMocker,
    login_kwargs: dict,
    data_kwargs: dict | None,
    error: str,
) -> None:
    """Errors are shown, then the user can recover."""
    aioclient_mock.post(f"{BASE}/login", **login_kwargs)
    if data_kwargs:
        aioclient_mock.get(f"{BASE}/data", headers=JSON, **data_kwargs)
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": SOURCE_USER}
    )
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], USER_INPUT
    )
    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {"base": error}

    mock_inverter(aioclient_mock)
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], USER_INPUT
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY


async def test_user_flow_unknown_error(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> None:
    """An unexpected client error is reported as unknown."""
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": SOURCE_USER}
    )
    with patch(
        "custom_components.imeon_local.api.ImeonClient.login",
        side_effect=ImeonError("boom"),
    ):
        result = await hass.config_entries.flow.async_configure(
            result["flow_id"], USER_INPUT
        )
    assert result["errors"] == {"base": "unknown"}


async def test_already_configured_serial(
    hass: HomeAssistant,
    aioclient_mock: AiohttpClientMocker,
    config_entry: MockConfigEntry,
) -> None:
    """Same inverter at a new address: abort and update the host."""
    config_entry.add_to_hass(hass)
    new_host = "192.168.1.60"
    mock_inverter(aioclient_mock)
    for path in ("login", "data"):
        method = aioclient_mock.post if path == "login" else aioclient_mock.get
        payload = {"accessGranted": True} if path == "login" else {"serial": SERIAL}
        method(f"http://{new_host}/{path}", json=payload, headers=JSON)

    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": SOURCE_USER}
    )
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {**USER_INPUT, CONF_HOST: new_host}
    )
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "already_configured"
    assert config_entry.data[CONF_HOST] == new_host


async def test_already_configured_host(
    hass: HomeAssistant, config_entry: MockConfigEntry
) -> None:
    """Same host: abort before contacting the inverter."""
    config_entry.add_to_hass(hass)
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": SOURCE_USER}
    )
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], USER_INPUT
    )
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "already_configured"


async def test_reauth(
    hass: HomeAssistant,
    aioclient_mock: AiohttpClientMocker,
    config_entry: MockConfigEntry,
) -> None:
    """New credentials are validated and stored."""
    config_entry.add_to_hass(hass)
    result = await config_entry.start_reauth_flow(hass)
    assert result["step_id"] == "reauth_confirm"
    assert result["description_placeholders"]["host"] == HOST

    aioclient_mock.post(f"{BASE}/login", json={"accessGranted": False})
    new = {CONF_USERNAME: "user@local", CONF_PASSWORD: "new-secret"}
    result = await hass.config_entries.flow.async_configure(result["flow_id"], new)
    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {"base": "invalid_auth"}

    mock_inverter(aioclient_mock)
    result = await hass.config_entries.flow.async_configure(result["flow_id"], new)
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "reauth_successful"
    assert config_entry.data[CONF_PASSWORD] == "new-secret"
    assert config_entry.data[CONF_HOST] == HOST


async def test_reauth_wrong_inverter(
    hass: HomeAssistant,
    aioclient_mock: AiohttpClientMocker,
    config_entry: MockConfigEntry,
) -> None:
    """Credentials of another inverter are refused."""
    config_entry.add_to_hass(hass)
    aioclient_mock.post(f"{BASE}/login", json={"accessGranted": True})
    aioclient_mock.get(f"{BASE}/data", json={"serial": "OTHER"}, headers=JSON)
    result = await config_entry.start_reauth_flow(hass)
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_USERNAME: "x", CONF_PASSWORD: "y"}
    )
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "wrong_inverter"
