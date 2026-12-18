#!/usr/bin/env python3
"""Read-only probe of an Imeon inverter, outside Home Assistant.

Logs in, then performs GET requests only, and prints the raw JSON answers
together with the values computed by the integration. Use it to check the
energy model on your installation (which field measures the grid, signs).

Credentials come from the environment, never from the command line:

    export IMEON_HOST=192.168.1.50 IMEON_USER=... IMEON_PASSWORD=...
    python tools/probe.py --samples 5 --interval 10 > capture.json

The serial number is redacted from the output. Requires only ``aiohttp``.
"""

from __future__ import annotations

import argparse
import asyncio
from dataclasses import asdict
import importlib.util
import json
import os
from pathlib import Path
import sys
from types import ModuleType
from typing import Any

import aiohttp

COMPUTED = (
    "grid_power",
    "grid_import_power",
    "grid_export_power",
    "battery_power",
    "battery_status",
    "house_power",
)
REDACTED = {"serial", "mac", "ip"}


def _load_api() -> ModuleType:
    """Load api.py by path: it does not depend on Home Assistant."""
    path = Path(__file__).parents[1] / "custom_components" / "imeon_local" / "api.py"
    spec = importlib.util.spec_from_file_location("imeon_api", path)
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def _redact(value: Any) -> Any:
    if isinstance(value, dict):
        return {
            k: "**REDACTED**" if k in REDACTED else _redact(v) for k, v in value.items()
        }
    if isinstance(value, list):
        return [_redact(v) for v in value]
    return value


async def main(samples: int, interval: float, extra: list[str]) -> int:
    """Run the probe."""
    api = _load_api()
    try:
        host = os.environ["IMEON_HOST"]
        user = os.environ["IMEON_USER"]
        password = os.environ["IMEON_PASSWORD"]
    except KeyError as err:
        print(f"Missing environment variable {err}", file=sys.stderr)
        return 2

    jar = aiohttp.CookieJar(unsafe=True)
    async with aiohttp.ClientSession(cookie_jar=jar) as session:
        client = api.ImeonClient(session, host, user, password)
        await client.login()
        info = await client.get_info()
        result: dict[str, Any] = {
            "inverter": {"model": info.model, "software": info.software},
            "samples": [],
        }
        for endpoint in extra:
            result.setdefault("extra", {})[endpoint] = _redact(
                await client._get_json(endpoint)
            )
        for index in range(samples):
            if index:
                await asyncio.sleep(interval)
            data = await client.get_data()
            result["samples"].append(
                {
                    "measured": {k: v for k, v in asdict(data).items() if k != "raw"},
                    "computed": {name: getattr(data, name) for name in COMPUTED},
                    "raw": _redact(data.raw),
                }
            )
    print(json.dumps(result, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--samples", type=int, default=3)
    parser.add_argument("--interval", type=float, default=10.0, help="seconds")
    parser.add_argument(
        "--endpoint",
        action="append",
        default=[],
        help="extra GET endpoint to dump (repeatable), e.g. --endpoint data",
    )
    args = parser.parse_args()
    sys.exit(asyncio.run(main(args.samples, args.interval, args.endpoint)))
