"""Keep Home Assistant's devices and areas in line with the Gira project."""

from __future__ import annotations

import logging
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import area_registry as ar
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er

from .api import GiraApiClient, GiraApiClientError
from .const import CONF_HOST, DOMAIN, GIRA_FUNCTION_TYPE_TO_HA_PLATFORM

_LOGGER = logging.getLogger(__name__)

_AREAS_ASSIGNED = "areas_assigned"


def build_location_map(locations: list[dict[str, Any]]) -> dict[str, str]:
    """Recursively build a map of function UID to location name (suggested area).

    Only the leaf location's display name is used, which typically maps well
    to a Home Assistant Area (e.g. a room name).
    """
    location_map: dict[str, str] = {}
    for location in locations:
        name = location.get("displayName")

        for func in location.get("functions", []):
            uid: str | None = None
            if isinstance(func, str):
                uid = func
            elif isinstance(func, dict):
                uid = func.get("uid")

            if uid and name:
                location_map[uid] = name

        if sub_locations := location.get("locations"):
            location_map.update(build_location_map(sub_locations))

    return location_map


async def async_register_device(
    hass: HomeAssistant, entry: ConfigEntry, api_client: GiraApiClient
) -> str:
    """Register the main Gira One hub device and return its registry id."""
    try:
        server_details = await api_client.get_server_details()
    except GiraApiClientError as err:
        _LOGGER.warning("Could not fetch detailed server info: %s", err)
        server_details = {}

    device_registry = dr.async_get(hass)
    hub_device = device_registry.async_get_or_create(
        config_entry_id=entry.entry_id,
        identifiers={(DOMAIN, entry.unique_id or entry.data[CONF_HOST])},
        name=entry.title,
        manufacturer="Gira",
        model=server_details.get("deviceType"),
        sw_version=server_details.get("deviceVersion"),
    )
    return hub_device.id


@callback
def async_cleanup_stale_devices(
    hass: HomeAssistant, entry: ConfigEntry, ui_config: dict[str, Any]
) -> None:
    """Remove devices for Gira functions that no longer exist in the project."""
    device_registry = dr.async_get(hass)
    current_uids: set[str] = {
        function["uid"]
        for function in ui_config.get("functions", [])
        if function.get("uid")
        and function.get("functionType") in GIRA_FUNCTION_TYPE_TO_HA_PLATFORM
    }
    if not current_uids:
        # More likely lost permissions than a deliberately emptied project.
        _LOGGER.warning("Gira reported no supported functions; keeping known devices")
        return
    hub_identifier = entry.unique_id or entry.data[CONF_HOST]

    for device in dr.async_entries_for_config_entry(device_registry, entry.entry_id):
        gira_identifiers = [
            identifier for domain, identifier in device.identifiers if domain == DOMAIN
        ]
        if not gira_identifiers:
            continue
        # Keep the hub device itself
        if hub_identifier in gira_identifiers:
            continue
        if not any(identifier in current_uids for identifier in gira_identifiers):
            _LOGGER.info(
                "Removing stale Gira device %s (no longer in project config)",
                device.name,
            )
            device_registry.async_remove_device(device.id)


@callback
def async_assign_missing_areas(
    hass: HomeAssistant, entry: ConfigEntry, location_map: dict[str, str]
) -> None:
    """Give devices from earlier versions their Gira room, once per entry.

    HA applies a suggested area only to new devices. Running once keeps an area
    the user removes later from coming back.
    """
    if entry.data.get(_AREAS_ASSIGNED) or not location_map:
        return
    device_registry = dr.async_get(hass)
    entity_registry = er.async_get(hass)
    for device in dr.async_entries_for_config_entry(device_registry, entry.entry_id):
        # The user may have chosen an area on the device or on one of its entities.
        if device.area_id or any(
            entity.area_id
            for entity in er.async_entries_for_device(
                entity_registry, device.id, include_disabled_entities=True
            )
        ):
            continue
        for domain, identifier in device.identifiers:
            if domain == DOMAIN and (name := location_map.get(identifier)):
                area = ar.async_get(hass).async_get_or_create(name)
                device_registry.async_update_device(device.id, area_id=area.id)
                break
    hass.config_entries.async_update_entry(
        entry, data={**entry.data, _AREAS_ASSIGNED: True}
    )
