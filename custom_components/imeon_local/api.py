"""Read-only HTTP client for the local web API of Imeon inverters.

This module has no Home Assistant dependency so it can be tested and reused
on its own (see ``tools/probe.py``).

The client is READ-ONLY by design: the only POST it performs is ``/login``,
which authenticates the session and does not change any inverter setting.
Never add a method that writes to the inverter.

Sign conventions of the values exposed by :class:`ImeonData`:

* ``grid_power``    > 0 when importing from the grid, < 0 when exporting.
* ``battery_power`` > 0 when the battery charges, < 0 when it discharges.
* ``house_power``   is derived from the energy balance
  ``house = pv + grid - battery`` using measured values only.

Which API field measures the grid exchange
------------------------------------------
``state_meter`` is the energy meter at the grid connection point and is used
as ``grid_power``. ``state_grid`` is the power on the inverter's own grid
port; it is exposed separately (``inverter_grid_power``) for diagnostics.
Evidence (2026-12-18, night): meter 400 W, battery discharging 84 W; the
balance gives a house load of 484 W, of which 400 W come from the grid.
Check this on your installation with ``tools/probe.py`` (see README).
"""

from __future__ import annotations

from dataclasses import dataclass, field
import json
import logging
import re
from typing import Any

import aiohttp

_LOGGER = logging.getLogger(__name__)

DEFAULT_REQUEST_TIMEOUT = 10  # seconds, per request

# Battery current below this threshold (in A) is reported as "idle".
BATTERY_IDLE_CURRENT = 0.1

_NUMBER_RE = re.compile(r"^\s*([-+]?\d+(?:[.,]\d+)?)\s*([a-zA-Z%°]*)\s*$")
_MULTIPLIERS = {"k": 1000.0, "M": 1_000_000.0}
_PLACEHOLDERS = {"", "-", "--", "n/a", "na", "null", "none"}


class ImeonError(Exception):
    """Base class for all errors raised by the client."""


class ImeonConnectionError(ImeonError):
    """The inverter could not be reached or did not answer in time."""


class ImeonAuthError(ImeonError):
    """The inverter rejected the credentials."""


class ImeonSessionExpiredError(ImeonError):
    """The session cookie is no longer valid; a new login is required."""


class ImeonResponseError(ImeonError):
    """The inverter answered with something that cannot be interpreted."""


def parse_number(value: Any) -> float | None:
    """Parse an API value such as ``-100W``, ``42%``, ``49.4`` or ``12,5 A``.

    Returns ``None`` (never ``0``) when the value is missing or unreadable,
    so that Home Assistant shows the sensor as *unknown* instead of a
    plausible but invented measurement.
    """
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        return float(value)
    text = str(value).strip()
    if text.lower() in _PLACEHOLDERS:
        return None
    match = _NUMBER_RE.match(text)
    if match is None:
        return None
    number = float(match.group(1).replace(",", "."))
    unit = match.group(2)
    # "1.2kW" -> 1200.0; a bare "k"/"M" prefix only scales power/energy units.
    if len(unit) > 1 and unit[0] in _MULTIPLIERS and unit[1:] in ("W", "Wh", "VA"):
        number *= _MULTIPLIERS[unit[0]]
    return number


def _message(status: dict[str, Any], key: str) -> Any:
    """Return ``status[key]["message"]`` or ``None``."""
    entry = status.get(key)
    if isinstance(entry, dict):
        return entry.get("message")
    return None


@dataclass(frozen=True, slots=True)
class InverterInfo:
    """Static identification of the inverter."""

    serial: str
    model: str | None
    software: str | None


@dataclass(frozen=True, slots=True)
class ImeonData:
    """One snapshot of the inverter measurements.

    Every field is either a value reported by the inverter or ``None``.
    Derived values are exposed as properties and are ``None`` as soon as one
    of their inputs is unknown.
    """

    pv_power: float | None = None
    meter_power: float | None = None
    inverter_grid_power: float | None = None
    retrofit_power: float | None = None
    battery_voltage: float | None = None
    battery_current: float | None = None
    battery_soc: float | None = None
    battery_temperature: float | None = None
    battery_min_cell_temperature: float | None = None
    battery_max_cell_temperature: float | None = None
    raw: dict[str, Any] = field(default_factory=dict, compare=False, repr=False)

    @property
    def grid_power(self) -> float | None:
        """Grid exchange in W (> 0 import), measured by the energy meter."""
        return self.meter_power

    @property
    def battery_power(self) -> float | None:
        """Battery power in W (V x A), > 0 when charging."""
        if self.battery_voltage is None or self.battery_current is None:
            return None
        return round(self.battery_voltage * self.battery_current, 1)

    @property
    def battery_charge_power(self) -> float | None:
        """Power flowing into the battery (W, >= 0)."""
        power = self.battery_power
        return None if power is None else max(0.0, power)

    @property
    def battery_discharge_power(self) -> float | None:
        """Power flowing out of the battery (W, >= 0)."""
        power = self.battery_power
        return None if power is None else max(0.0, -power)

    @property
    def battery_status(self) -> str | None:
        """``charging``, ``discharging`` or ``idle``."""
        if self.battery_current is None:
            return None
        if self.battery_current > BATTERY_IDLE_CURRENT:
            return "charging"
        if self.battery_current < -BATTERY_IDLE_CURRENT:
            return "discharging"
        return "idle"

    @property
    def grid_import_power(self) -> float | None:
        """Power imported from the grid (W, >= 0)."""
        return None if self.grid_power is None else max(0.0, self.grid_power)

    @property
    def grid_export_power(self) -> float | None:
        """Power exported to the grid (W, >= 0)."""
        return None if self.grid_power is None else max(0.0, -self.grid_power)

    @property
    def grid_state(self) -> str | None:
        """``importing``, ``exporting`` or ``idle``."""
        if self.grid_power is None:
            return None
        if self.grid_power > 0:
            return "importing"
        if self.grid_power < 0:
            return "exporting"
        return "idle"

    @property
    def house_power(self) -> float | None:
        """House consumption from the balance ``pv + grid - battery`` (W)."""
        pv, grid, battery = self.pv_power, self.grid_power, self.battery_power
        if pv is None or grid is None or battery is None:
            return None
        return round(max(0.0, pv + grid - battery), 1)


def parse_info(data: dict[str, Any]) -> InverterInfo:
    """Build :class:`InverterInfo` from the ``/data`` payload."""
    serial = data.get("serial")
    if not serial or not isinstance(serial, str):
        raise ImeonResponseError("The inverter did not report a serial number")
    model = data.get("type")
    software = data.get("software")
    return InverterInfo(
        serial=serial.strip(),
        model=str(model) if model else None,
        software=str(software) if software else None,
    )


def parse_data(status: dict[str, Any], battery: dict[str, Any]) -> ImeonData:
    """Build :class:`ImeonData` from ``/imeon-status`` and ``/data-lithium``."""
    status_soc = parse_number(_message(status, "state_battery"))
    bms_soc = parse_number(battery.get("bms-soc"))
    # Prefer the BMS state of charge; 0 from the BMS means "not reported".
    soc = bms_soc if bms_soc else status_soc
    return ImeonData(
        pv_power=parse_number(_message(status, "state_pv")),
        meter_power=parse_number(_message(status, "state_meter")),
        inverter_grid_power=parse_number(_message(status, "state_grid")),
        retrofit_power=parse_number(_message(status, "state_retrofit")),
        battery_voltage=parse_number(battery.get("battery-tension")),
        battery_current=parse_number(battery.get("battery-current")),
        battery_soc=soc,
        battery_temperature=parse_number(battery.get("tmp-bat")),
        battery_min_cell_temperature=parse_number(battery.get("min-tmp-bat")),
        battery_max_cell_temperature=parse_number(battery.get("max-tmp-bat")),
        raw={"imeon-status": status, "data-lithium": battery},
    )


class ImeonClient:
    """Read-only client for one Imeon inverter.

    The HTTP session is provided by the caller (Home Assistant injects its
    own). It must use a cookie jar that accepts cookies for IP addresses
    (``aiohttp.CookieJar(unsafe=True)``).
    """

    def __init__(
        self,
        session: aiohttp.ClientSession,
        host: str,
        username: str,
        password: str,
        request_timeout: float = DEFAULT_REQUEST_TIMEOUT,
    ) -> None:
        """Initialize the client."""
        if not host.startswith(("http://", "https://")):
            host = f"http://{host}"
        self._base_url = host.rstrip("/")
        self._session = session
        self._username = username
        self._password = password
        self._timeout = aiohttp.ClientTimeout(total=request_timeout)
        self.logged_in = False

    @property
    def base_url(self) -> str:
        """Return the base URL of the inverter web interface."""
        return self._base_url

    async def close(self) -> None:
        """Close the HTTP session (the client owns a dedicated session)."""
        if not self._session.closed:
            await self._session.close()

    async def login(self) -> None:
        """Authenticate; raise :class:`ImeonAuthError` if refused."""
        self.logged_in = False
        payload = {
            "do_login": "true",
            "email": self._username,
            "passwd": self._password,
        }
        try:
            async with self._session.post(
                f"{self._base_url}/login",
                data=payload,
                timeout=self._timeout,
                allow_redirects=False,
            ) as resp:
                text = await resp.text()
                status = resp.status
        except (aiohttp.ClientError, TimeoutError) as err:
            raise ImeonConnectionError(f"Cannot reach the inverter: {err}") from err

        if status != 200:
            raise ImeonResponseError(f"Login answered HTTP {status}")
        try:
            result = json.loads(text)
        except json.JSONDecodeError as err:
            raise ImeonResponseError("Login answer is not JSON") from err
        if not isinstance(result, dict) or result.get("accessGranted") is not True:
            raise ImeonAuthError("The inverter rejected the credentials")
        self.logged_in = True

    async def _get_json(self, endpoint: str) -> dict[str, Any]:
        """GET ``endpoint`` and return its JSON object."""
        try:
            async with self._session.get(
                f"{self._base_url}/{endpoint}",
                timeout=self._timeout,
                allow_redirects=False,
            ) as resp:
                if resp.status in (301, 302, 303, 307, 308, 401, 403):
                    self.logged_in = False
                    raise ImeonSessionExpiredError(
                        f"{endpoint}: HTTP {resp.status}, session expired"
                    )
                if resp.status != 200:
                    raise ImeonResponseError(f"{endpoint}: HTTP {resp.status}")
                if not (resp.content_type or "").startswith("application/json"):
                    # The web UI answers with its HTML login page when the
                    # session cookie is no longer valid.
                    self.logged_in = False
                    raise ImeonSessionExpiredError(
                        f"{endpoint}: got {resp.content_type}, session expired"
                    )
                data = await resp.json()
        except (aiohttp.ClientError, TimeoutError) as err:
            raise ImeonConnectionError(f"{endpoint}: {err}") from err
        except ValueError as err:  # invalid JSON body
            raise ImeonResponseError(f"{endpoint}: invalid JSON") from err

        if not isinstance(data, dict):
            raise ImeonResponseError(f"{endpoint}: expected a JSON object")
        return data

    async def get_info(self) -> InverterInfo:
        """Return the inverter identification."""
        return parse_info(await self._get_json("data"))

    async def get_data(self) -> ImeonData:
        """Return a fresh snapshot of the measurements.

        Any failure raises: a partial or stale snapshot is never returned.
        """
        status = await self._get_json("imeon-status")
        battery = await self._get_json("data-lithium")
        return parse_data(status, battery)
