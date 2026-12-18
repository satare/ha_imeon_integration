"""Constants for the Imeon (local, read-only) integration."""

from datetime import timedelta
import logging

DOMAIN = "imeon_local"
LOGGER = logging.getLogger(__package__)

DEFAULT_SCAN_INTERVAL = timedelta(seconds=60)

BATTERY_STATUS_OPTIONS = ["charging", "discharging", "idle"]
GRID_STATE_OPTIONS = ["importing", "exporting", "idle"]
