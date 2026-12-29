"""Local, allow-listed config-entry diagnostics."""

import re
from collections import Counter

from homeassistant.core import HomeAssistant
from homeassistant.helpers import device_registry as dr

from .runtime import GiraConfigEntry, GiraData

# The server supplies these names, so anything unlike a schema name stays private.
_FUNCTION_TYPE = re.compile(r"de\.gira\.schema\.functions\.[A-Za-z0-9._-]+")


async def async_get_config_entry_diagnostics(
    hass: HomeAssistant, entry: GiraConfigEntry
) -> dict:
    """Summarize local runtime and registry data without exporting the project."""
    data: GiraData | None = getattr(entry, "runtime_data", None)
    client = data.client if data else None
    hub_id = data.hub_device_id if data else None
    hub = dr.async_get(hass).async_get(hub_id) if hub_id else None
    functions = data.ui_config.get("functions") if data else None
    counts = Counter()
    for function in functions or ():
        kind = function.get("functionType")
        public = isinstance(kind, str) and _FUNCTION_TYPE.fullmatch(kind)
        counts[kind if public else "other"] += 1
    return {
        "api_version": client.api_version if client else None,
        "last_successful_request": client.last_success.isoformat()
        if client and client.last_success
        else None,
        "server_model": hub.model if hub else None,
        "firmware_version": hub.sw_version if hub else None,
        "function_counts": dict(counts) if functions is not None else None,
    }
